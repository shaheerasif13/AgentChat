from __future__ import annotations
from dataclasses import dataclass
import jwt
from app.core.config import get_settings


@dataclass(frozen=True)
class CurrentUser:
    user_id: int
    org_id: int


class AuthError(Exception):
    """Raised when a token is missing/invalid; routers map this to 401."""


def decode_token(token: str) -> CurrentUser:
    settings = get_settings()
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError as exc:
        raise AuthError(str(exc)) from exc

    try:
        return CurrentUser(user_id=int(claims["user_id"]), org_id=int(claims["org_id"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthError("Token is missing required claims.") from exc


def mint_token(user_id: int, org_id: int) -> str:
    """Test/dev helper: produce a token the middleware will accept."""
    settings = get_settings()
    return jwt.encode(
        {"user_id": user_id, "org_id": org_id},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
