from __future__ import annotations
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    ChatMessage,
    ChatRole,
    Criteria,
    CriteriaVersion,
    CriteriaVersionSource,
    SearchConfiguration,
)


async def create_search_configuration(
    session: AsyncSession, *, org_id: int, created_by_user_id: int
) -> SearchConfiguration:
    sc = SearchConfiguration(org_id=org_id, created_by_user_id=created_by_user_id)
    session.add(sc)
    await session.flush()
    await session.refresh(sc)
    return sc


async def get_search_configuration(
    session: AsyncSession, sc_id: int
) -> SearchConfiguration | None:
    return await session.get(SearchConfiguration, sc_id)


async def insert_message(
    session: AsyncSession,
    *,
    sc_id: int,
    role: ChatRole,
    content: str,
    user_id: int | None = None,
    metadata: dict | None = None,
) -> ChatMessage:
    msg = ChatMessage(
        sc_id=sc_id,
        role=role,
        content=content,
        user_id=user_id,
        meta=metadata or {},
    )
    session.add(msg)
    await session.flush()
    await session.refresh(msg)
    return msg


async def list_messages(
    session: AsyncSession, *, sc_id: int, after_id: int | None, limit: int
) -> list[ChatMessage]:
    # Single cursor bounded query served by ix_chat_messages_sc_id_id
    stmt = select(ChatMessage).where(ChatMessage.sc_id == sc_id)
    if after_id is not None:
        stmt = stmt.where(ChatMessage.id > after_id)
    stmt = stmt.order_by(ChatMessage.id.asc()).limit(limit)
    return list((await session.scalars(stmt)).all())


async def get_criteria_by_sc(session: AsyncSession, sc_id: int) -> Criteria | None:
    return await session.scalar(select(Criteria).where(Criteria.sc_id == sc_id))


async def create_criteria(
    session: AsyncSession, *, sc_id: int, content: dict, created_by_user_id: int
) -> Criteria:
    criteria = Criteria(
        sc_id=sc_id, content=content, version=1, updated_by_user_id=created_by_user_id
    )
    session.add(criteria)
    await session.flush()
    await session.refresh(criteria)
    return criteria


async def bump_criteria_if_version(
    session: AsyncSession,
    *,
    criteria_id: int,
    expected_version: int,
    new_content: dict,
    updated_by_user_id: int | None,
) -> int | None:
    new_version = expected_version + 1
    stmt = (
        update(Criteria)
        .where(Criteria.id == criteria_id, Criteria.version == expected_version)
        .values(
            content=new_content,
            version=new_version,
            updated_by_user_id=updated_by_user_id,
            updated_at=func.now(),
        )
        .execution_options(synchronize_session=False)
    )
    result = await session.execute(stmt)
    if result.rowcount == 0:
        return None
    return new_version


async def insert_version(
    session: AsyncSession,
    *,
    criteria_id: int,
    version: int,
    content: dict,
    diff: dict | None,
    editor_user_id: int | None,
    source: CriteriaVersionSource,
    caused_by_message_id: int | None,
) -> CriteriaVersion:
    row = CriteriaVersion(
        criteria_id=criteria_id,
        version=version,
        content=content,
        diff=diff,
        editor_user_id=editor_user_id,
        source=source,
        caused_by_message_id=caused_by_message_id,
    )
    session.add(row)
    await session.flush()
    await session.refresh(row)
    return row


async def list_versions(
    session: AsyncSession, *, criteria_id: int
) -> list[CriteriaVersion]:
    stmt = (
        select(CriteriaVersion)
        .where(CriteriaVersion.criteria_id == criteria_id)
        .order_by(CriteriaVersion.version.desc())
    )
    return list((await session.scalars(stmt)).all())


async def get_version(
    session: AsyncSession, *, criteria_id: int, version: int
) -> CriteriaVersion | None:
    stmt = select(CriteriaVersion).where(
        CriteriaVersion.criteria_id == criteria_id,
        CriteriaVersion.version == version,
    )
    return await session.scalar(stmt)
