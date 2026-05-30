from __future__ import annotations
from typing import Annotated
from fastapi import Depends, Header
from app.core.security import AuthError, CurrentUser, decode_token


async def current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError("Missing or invalid Authorization header.")
    token = authorization.split(" ", 1)[1].strip()
    return decode_token(token)


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
