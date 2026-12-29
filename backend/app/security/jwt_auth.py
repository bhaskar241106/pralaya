"""JWT token creation, verification, and FastAPI authentication dependencies."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.settings import Settings, get_settings
from app.schemas.api import UserProfile
from app.schemas.enums import Department, UserRole
from app.security.rbac import Permission, has_department_access, has_permission

bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(user: UserProfile, settings: Settings | None = None) -> str:
    """Mint a signed JWT access token for an authenticated user."""
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=cfg.jwt_access_token_expire_minutes)
    payload = {
        "sub": user.username,
        "uid": user.user_id,
        "full_name": user.full_name,
        "role": user.role.value,
        "departments": [d.value for d in user.departments],
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> UserProfile:
    """Validate and decode a JWT access token into a UserProfile."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.jwt_secret_key, algorithms=[cfg.jwt_algorithm])
        return UserProfile(
            user_id=str(payload["uid"]),
            username=str(payload["sub"]),
            full_name=str(payload.get("full_name", payload["sub"])),
            role=UserRole(payload["role"]),
            departments=[Department(d) for d in payload.get("departments", [])],
        )
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> UserProfile:
    """FastAPI dependency extracting and validating the current authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(credentials.credentials, settings=settings)


def require_permission(permission: Permission) -> Callable[..., UserProfile]:
    """Dependency factory enforcing RBAC permission boundaries."""

    async def dependency(user: UserProfile = Depends(get_current_user)) -> UserProfile:
        if not has_permission(user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role.value}' lacks required permission '{permission.value}'",
            )
        return user

    return dependency


def require_department(department: Department) -> Callable[..., UserProfile]:
    """Dependency factory enforcing department-level boundaries."""

    async def dependency(user: UserProfile = Depends(get_current_user)) -> UserProfile:
        if not has_department_access(user.role, user.departments, department):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access restricted for department '{department.value}'",
            )
        return user

    return dependency
