from __future__ import annotations
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class LLMMessage:
    role: str
    content: str


@dataclass
class AgentReply:
    reply: str
    criteria_patch: dict | None = None
    tokens: int = 0


@runtime_checkable
class LLMClient(Protocol):
    async def call(
        self,
        *,
        operation: str,
        request_id: str,
        thread_history: list[LLMMessage],
        current_criteria: dict,
        latest_user_message: str,
        model: str | None = None,
    ) -> AgentReply: ...


@dataclass
class ScriptedLLMClient:
    script: list[AgentReply | Exception] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)

    async def call(
        self,
        *,
        operation: str,
        request_id: str,
        thread_history: list[LLMMessage],
        current_criteria: dict,
        latest_user_message: str,
        model: str | None = None,
    ) -> AgentReply:
        self.calls.append(
            {
                "operation": operation,
                "request_id": request_id,
                "latest_user_message": latest_user_message,
                "current_criteria": current_criteria,
            }
        )
        if not self.script:
            raise AssertionError("Scripted LLM client ran out of scripted replies.")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
