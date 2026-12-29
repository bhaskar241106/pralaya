"""Development/test user store gated by ENABLE_DEMO_USERS."""

from dataclasses import dataclass

from app.schemas.api import UserProfile
from app.schemas.enums import Department, UserRole
from app.security.passwords import hash_password, verify_password


@dataclass(frozen=True)
class StoredUser:
    user_id: str
    username: str
    full_name: str
    role: UserRole
    departments: tuple[Department, ...]
    password_hash: str

    def to_profile(self) -> UserProfile:
        return UserProfile(
            user_id=self.user_id,
            username=self.username,
            full_name=self.full_name,
            role=self.role,
            departments=list(self.departments),
        )


# Demo accounts for local foundation testing only. Disabled when ENABLE_DEMO_USERS=false.
_DEMO_USERS: dict[str, StoredUser] = {
    "collector.ntr": StoredUser(
        user_id="usr-collector-001",
        username="collector.ntr",
        full_name="NTR District Collector (Demo)",
        role=UserRole.DISTRICT_COLLECTOR,
        departments=(
            Department.REVENUE_AND_COORDINATION,
            Department.WATER_RESOURCES,
            Department.MUNICIPAL_ADMINISTRATION,
            Department.TRANSPORT_AND_ROADS,
            Department.HOME_AND_PUBLIC_SAFETY,
        ),
        password_hash=hash_password("PralayaDev!2026"),
    ),
    "water.officer": StoredUser(
        user_id="usr-water-002",
        username="water.officer",
        full_name="Irrigation Executive Engineer (Demo)",
        role=UserRole.DEPARTMENT_OFFICER,
        departments=(Department.WATER_RESOURCES,),
        password_hash=hash_password("PralayaWater!2026"),
    ),
    "field.operator": StoredUser(
        user_id="usr-field-003",
        username="field.operator",
        full_name="Mandal Field Operator (Demo)",
        role=UserRole.FIELD_OPERATOR,
        departments=(Department.REVENUE_AND_COORDINATION,),
        password_hash=hash_password("PralayaField!2026"),
    ),
    "auditor.state": StoredUser(
        user_id="usr-auditor-004",
        username="auditor.state",
        full_name="SDMA Compliance Auditor (Demo)",
        role=UserRole.AUDITOR,
        departments=(Department.REVENUE_AND_COORDINATION,),
        password_hash=hash_password("PralayaAudit!2026"),
    ),
}


def authenticate_demo_user(username: str, password: str) -> UserProfile | None:
    """Authenticate against local demo users."""
    user = _DEMO_USERS.get(username.strip().lower())
    if not user:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user.to_profile()


def get_demo_user_by_username(username: str) -> UserProfile | None:
    """Look up a demo user profile by username."""
    user = _DEMO_USERS.get(username.strip().lower())
    return user.to_profile() if user else None
