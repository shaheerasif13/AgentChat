from __future__ import annotations
import logging
from contextvars import ContextVar

_request_id: ContextVar[str] = ContextVar("request_id", default="-")

logger = logging.getLogger("agent_chat")


def set_request_id(value: str) -> None:
    _request_id.set(value)


def get_request_id() -> str:
    return _request_id.get()


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger("agent_chat")
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(logging.INFO)


def log_event(event: str, **fields: object) -> None:
    """One structured line: ``event k1=v1 k2=v2 … request_id=…``."""
    parts = [event] + [f"{k}={v}" for k, v in fields.items()]
    parts.append(f"request_id={get_request_id()}")
    logger.info(" ".join(parts))
