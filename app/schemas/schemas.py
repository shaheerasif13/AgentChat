from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from app.models import ChatRole, CriteriaVersionSource


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CreateSearchConfigurationRequest(BaseModel):
    initial_criteria: dict | None = None


class ChatRequest(BaseModel):
    content: str = Field(min_length=1)


class SearchConfigurationResponse(_ORM):
    id: int
    org_id: int
    created_by_user_id: int
    created_at: datetime


class ChatMessageResponse(_ORM):
    id: int
    sc_id: int
    role: ChatRole
    content: str
    metadata: dict = Field(validation_alias="meta", serialization_alias="metadata")
    user_id: int | None
    created_at: datetime


class ChatListResponse(BaseModel):
    items: list[ChatMessageResponse]
    next_cursor: int | None


class CriteriaResponse(_ORM):
    id: int
    sc_id: int
    content: dict
    version: int
    updated_by_user_id: int | None
    updated_at: datetime


class CriteriaVersionSummary(_ORM):
    version: int
    source: CriteriaVersionSource
    editor_user_id: int | None
    caused_by_message_id: int | None
    created_at: datetime


class CriteriaVersionDetail(CriteriaVersionSummary):
    content: dict
    diff: dict | None


class ChatTurnResponse(BaseModel):
    user_message: ChatMessageResponse
    agent_message: ChatMessageResponse | None
    criteria_version_after: int | None


class ErrorResponse(BaseModel):
    detail: str
    code: str
