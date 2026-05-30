from __future__ import annotations
from app.core.db import unit_of_work
from app.core.errors import (
    ForbiddenError,
    LLMUnavailableError,
    NotFoundError,
    VersionConflictError,
)
from app.core.observability import log_event
from app.llm.client import AgentReply, LLMClient, LLMMessage
from app.llm.merge_patch import merge_patch
from app.models import ChatMessage, ChatRole, Criteria, CriteriaVersionSource
from app.repository import repository as repo


async def _load_owned_config(session, *, sc_id: int, org_id: int):
    sc = await repo.get_search_configuration(session, sc_id)
    if sc is None:
        raise NotFoundError("Search configuration not found.")
    if sc.org_id != org_id:
        raise ForbiddenError(
            "Search configuration does not belong to your organization."
        )
    return sc


async def create_search_configuration(
    *, org_id: int, user_id: int, initial_criteria: dict
):
    async with unit_of_work() as uow:
        sc = await repo.create_search_configuration(
            uow.session, org_id=org_id, created_by_user_id=user_id
        )
        criteria = await repo.create_criteria(
            uow.session,
            sc_id=sc.id,
            content=initial_criteria,
            created_by_user_id=user_id,
        )
        await repo.insert_version(
            uow.session,
            criteria_id=criteria.id,
            version=1,
            content=initial_criteria,
            diff=None,
            editor_user_id=user_id,
            source=CriteriaVersionSource.initial,
            caused_by_message_id=None,
        )
        return sc


async def chat_turn(
    *,
    sc_id: int,
    org_id: int,
    user_id: int,
    content: str,
    llm: LLMClient,
    request_id: str,
) -> tuple[ChatMessage, ChatMessage | None, int | None]:
    # Transaction 1: persist the user message, then COMMIT
    # Invariant 1: after this commit the message survives any later failure
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        user_message = await repo.insert_message(
            uow.session,
            sc_id=sc_id,
            role=ChatRole.user,
            content=content,
            user_id=user_id,
        )
        criteria = await repo.get_criteria_by_sc(uow.session, sc_id)
        prev_version = criteria.version
        prev_content = criteria.content
        criteria_id = criteria.id
        history_rows = await repo.list_messages(
            uow.session, sc_id=sc_id, after_id=None, limit=200
        )
        thread_history = [
            LLMMessage(role=m.role.value, content=m.content) for m in history_rows
        ]
    user_message_id = user_message.id

    # Calling LLM
    try:
        reply: AgentReply = await llm.call(
            operation="agent.chat.respond",
            request_id=request_id,
            thread_history=thread_history,
            current_criteria=prev_content,
            latest_user_message=content,
        )
    except Exception as exc:
        log_event(
            "chat.turn",
            user_id=user_id,
            config_id=sc_id,
            patch_applied=False,
            criteria_version_after=None,
            error="llm_unavailable",
        )
        raise LLMUnavailableError(str(exc)) from exc

    # No patch: write the agent message only
    if reply.criteria_patch is None:
        async with unit_of_work() as uow:
            agent_message = await repo.insert_message(
                uow.session,
                sc_id=sc_id,
                role=ChatRole.agent,
                content=reply.reply,
                metadata={"applied_criteria_patch": False},
            )
        log_event(
            "chat.turn",
            user_id=user_id,
            config_id=sc_id,
            patch_applied=False,
            criteria_version_after=None,
        )
        return user_message, agent_message, None

    # Transaction 2: the atomic patch (5.3)
    new_content = merge_patch(prev_content, reply.criteria_patch)
    async with unit_of_work() as uow:
        # (a) optimistic concurrency on the version predicate
        new_version = await repo.bump_criteria_if_version(
            uow.session,
            criteria_id=criteria_id,
            expected_version=prev_version,
            new_content=new_content,
            updated_by_user_id=user_id,
        )
        # (b) zero rows updated => someone raced us => ROLLBACK, return 409
        if new_version is None:
            log_event(
                "chat.turn",
                user_id=user_id,
                config_id=sc_id,
                patch_applied=False,
                criteria_version_after=None,
                error="version_conflict",
            )
            raise VersionConflictError("Criteria version changed concurrently.")
        # (c) append the immutable history row
        await repo.insert_version(
            uow.session,
            criteria_id=criteria_id,
            version=new_version,
            content=new_content,
            diff=reply.criteria_patch,
            editor_user_id=user_id,
            source=CriteriaVersionSource.agent_edit,
            caused_by_message_id=user_message_id,
        )
        # (d) the agent reply, in the SAME transaction as (c)
        agent_message = await repo.insert_message(
            uow.session,
            sc_id=sc_id,
            role=ChatRole.agent,
            content=reply.reply,
            metadata={
                "applied_criteria_patch": True,
                "criteria_version_after": new_version,
            },
        )
    log_event(
        "chat.turn",
        user_id=user_id,
        config_id=sc_id,
        patch_applied=True,
        criteria_version_after=new_version,
    )
    return user_message, agent_message, new_version


async def revert(
    *, sc_id: int, org_id: int, user_id: int, target_version: int, request_id: str
):
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        criteria = await repo.get_criteria_by_sc(uow.session, sc_id)
        target = await repo.get_version(
            uow.session, criteria_id=criteria.id, version=target_version
        )
        if target is None:
            raise NotFoundError("Target version not found.")

        new_version = await repo.bump_criteria_if_version(
            uow.session,
            criteria_id=criteria.id,
            expected_version=criteria.version,
            new_content=target.content,
            updated_by_user_id=user_id,
        )
        if new_version is None:
            raise VersionConflictError("Criteria version changed concurrently.")

        await repo.insert_version(
            uow.session,
            criteria_id=criteria.id,
            version=new_version,
            content=target.content,
            diff=None,
            editor_user_id=user_id,
            source=CriteriaVersionSource.manual_revert,
            caused_by_message_id=None,
        )
        await repo.insert_message(
            uow.session,
            sc_id=sc_id,
            role=ChatRole.system,
            content=f"Reverted criteria to version {target_version}",
            metadata={"reverted_to": target_version, "new_version": new_version},
        )
        await uow.session.refresh(criteria)
    log_event(
        "criteria.revert",
        user_id=user_id,
        config_id=sc_id,
        reverted_to=target_version,
        criteria_version_after=new_version,
    )
    return criteria


async def get_criteria(*, sc_id: int, org_id: int) -> Criteria:
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        criteria = await repo.get_criteria_by_sc(uow.session, sc_id)
        if criteria is None:
            raise NotFoundError("Criteria not found.")
        return criteria


async def list_messages(*, sc_id: int, org_id: int, after_id: int | None, limit: int):
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        rows = await repo.list_messages(
            uow.session, sc_id=sc_id, after_id=after_id, limit=limit
        )
        return rows


async def list_versions(*, sc_id: int, org_id: int):
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        criteria = await repo.get_criteria_by_sc(uow.session, sc_id)
        if criteria is None:
            raise NotFoundError("Criteria not found.")
        return await repo.list_versions(uow.session, criteria_id=criteria.id)


async def get_version(*, sc_id: int, org_id: int, version: int):
    async with unit_of_work() as uow:
        await _load_owned_config(uow.session, sc_id=sc_id, org_id=org_id)
        criteria = await repo.get_criteria_by_sc(uow.session, sc_id)
        if criteria is None:
            raise NotFoundError("Criteria not found.")
        row = await repo.get_version(
            uow.session, criteria_id=criteria.id, version=version
        )
        if row is None:
            raise NotFoundError("Version not found.")
        return row
