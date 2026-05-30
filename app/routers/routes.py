from __future__ import annotations
from fastapi import APIRouter, Query, Request, Response, status
from app.core.config import get_settings
from app.llm.client import LLMClient
from app.routers.deps import CurrentUserDep
from app.schemas.schemas import (
    ChatListResponse,
    ChatRequest,
    ChatTurnResponse,
    CreateSearchConfigurationRequest,
    CriteriaResponse,
    CriteriaVersionDetail,
    CriteriaVersionSummary,
    SearchConfigurationResponse,
)
from app.services import services

router = APIRouter()


def _llm(request: Request) -> LLMClient:
    return request.app.state.llm


@router.post(
    "/search-configurations",
    response_model=SearchConfigurationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_search_configuration(
    body: CreateSearchConfigurationRequest, user: CurrentUserDep
):
    settings = get_settings()
    initial = (
        body.initial_criteria
        if body.initial_criteria is not None
        else dict(settings.initial_criteria)
    )
    sc = await services.create_search_configuration(
        org_id=user.org_id, user_id=user.user_id, initial_criteria=initial
    )
    return sc


@router.post("/search-configurations/{sc_id}/chat", response_model=ChatTurnResponse)
async def chat(sc_id: int, body: ChatRequest, user: CurrentUserDep, request: Request):
    user_message, agent_message, version_after = await services.chat_turn(
        sc_id=sc_id,
        org_id=user.org_id,
        user_id=user.user_id,
        content=body.content,
        llm=_llm(request),
        request_id=request.state.request_id,
    )
    return ChatTurnResponse(
        user_message=user_message,
        agent_message=agent_message,
        criteria_version_after=version_after,
    )


@router.get("/search-configurations/{sc_id}/chat", response_model=ChatListResponse)
async def list_chat(
    sc_id: int,
    user: CurrentUserDep,
    cursor: int | None = Query(default=None, description="Id of last message seen."),
    limit: int | None = Query(default=None, ge=1),
):
    settings = get_settings()
    page = min(limit or settings.chat_page_size, settings.chat_page_size_max)
    rows = await services.list_messages(
        sc_id=sc_id, org_id=user.org_id, after_id=cursor, limit=page + 1
    )
    has_more = len(rows) > page
    rows = rows[:page]
    next_cursor = rows[-1].id if has_more and rows else None
    return ChatListResponse(items=rows, next_cursor=next_cursor)


@router.get("/search-configurations/{sc_id}/criteria", response_model=CriteriaResponse)
async def get_criteria(sc_id: int, user: CurrentUserDep, response: Response):
    criteria = await services.get_criteria(sc_id=sc_id, org_id=user.org_id)
    response.headers["ETag"] = f'"{criteria.version}"'
    return criteria


@router.get(
    "/search-configurations/{sc_id}/criteria/versions",
    response_model=list[CriteriaVersionSummary],
)
async def list_versions(sc_id: int, user: CurrentUserDep):
    return await services.list_versions(sc_id=sc_id, org_id=user.org_id)


@router.get(
    "/search-configurations/{sc_id}/criteria/versions/{version}",
    response_model=CriteriaVersionDetail,
)
async def get_version(sc_id: int, version: int, user: CurrentUserDep):
    return await services.get_version(sc_id=sc_id, org_id=user.org_id, version=version)


@router.post(
    "/search-configurations/{sc_id}/criteria/revert/{version}",
    response_model=CriteriaResponse,
)
async def revert(sc_id: int, version: int, user: CurrentUserDep, request: Request):
    criteria = await services.revert(
        sc_id=sc_id,
        org_id=user.org_id,
        user_id=user.user_id,
        target_version=version,
        request_id=request.state.request_id,
    )
    return criteria
