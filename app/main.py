from __future__ import annotations
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.core.errors import (
    ForbiddenError,
    LLMUnavailableError,
    NotFoundError,
    VersionConflictError,
)
from app.core.observability import configure_logging, set_request_id
from app.core.security import AuthError
from app.llm.client import LLMClient, ScriptedLLMClient
from app.routers.routes import router


def _error(status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"detail": detail, "code": code}
    )


def create_app(llm: LLMClient | None = None) -> FastAPI:
    configure_logging()
    app = FastAPI(title="Persistent Agent Chat with Criteria Versioning")

    # Real client in production and scripted client in tests
    if llm is None:
        llm = ScriptedLLMClient()
    app.state.llm = llm

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = rid
        set_request_id(rid)
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    # Exception handlers for custom errors
    app.add_exception_handler(AuthError, lambda r, e: _error(401, "auth_error", str(e)))
    app.add_exception_handler(
        ForbiddenError, lambda r, e: _error(403, "forbidden", str(e))
    )
    app.add_exception_handler(
        NotFoundError, lambda r, e: _error(404, "not_found", str(e))
    )
    app.add_exception_handler(
        VersionConflictError, lambda r, e: _error(409, "version_conflict", str(e))
    )
    app.add_exception_handler(
        LLMUnavailableError, lambda r, e: _error(502, "llm_unavailable", str(e))
    )

    app.include_router(router)

    return app


app = create_app()
