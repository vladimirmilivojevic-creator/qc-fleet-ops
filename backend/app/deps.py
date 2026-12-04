"""FastAPI dependencies: database session, current user, role checks (RBAC) and the simulated clock."""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock, notify
from app.config import settings
from app.db import get_db
from app.models import User
from app.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

DB = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(db: DB, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    try:
        user = await db.get(User, int(decode_access_token(token)["sub"]))
    except jwt.PyJWTError:
        user = None
    if user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: str):
    """Dependency factory: allow only users with one of the given roles."""

    async def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role is not allowed to do this")
        return user

    return checker


Operator = Annotated[User, Depends(require_roles("admin", "operator"))]
Admin = Annotated[User, Depends(require_roles("admin"))]


async def advance_clock(db: DB) -> None:
    """Runs before every fleet endpoint: simulate up to now, then deliver queued Slack/Discord messages."""
    if settings.sim_auto_advance:
        await clock.advance_fleet(db)
        await notify.deliver_queued(db)
