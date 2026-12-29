"""Authentication endpoints for authorised PRALAYA-X operators."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.database.session import get_db_session
from app.schemas.api import LoginRequest, TokenResponse, UserProfile
from app.security.jwt_auth import create_access_token, get_current_user
from app.security.users import authenticate_demo_user
from app.services.audit_service import AuditService

router = APIRouter(prefix="/auth", tags=["authentication"])
audit_service = AuditService()


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate an authorised user and issue a signed JWT."""
    if not settings.enable_demo_users:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Demo authentication disabled; configure external IdP/OIDC integration.",
        )

    user = authenticate_demo_user(payload.username, payload.password)
    if not user:
        await audit_service.log_event(
            session,
            actor_id=payload.username,
            action="auth.login_failed",
            resource_type="session",
            resource_id="jwt",
        )
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_access_token(user, settings=settings)
    await audit_service.log_event(
        session,
        actor_id=user.username,
        action="auth.login_succeeded",
        resource_type="session",
        resource_id=user.user_id,
        metadata={"role": user.role.value},
    )
    await session.commit()

    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.jwt_access_token_expire_minutes,
        user=user,
    )


@router.get("/me", response_model=UserProfile)
async def current_profile(user: UserProfile = Depends(get_current_user)) -> UserProfile:
    """Return authenticated user identity and department permissions."""
    return user
