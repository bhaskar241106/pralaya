"""Role-based access control (RBAC) and department-level permission boundaries."""

from enum import StrEnum

from app.schemas.enums import Department, UserRole


class Permission(StrEnum):
    INCIDENT_CREATE = "incident:create"
    INCIDENT_READ = "incident:read"
    WORKFLOW_EXECUTE = "workflow:execute"
    VOICE_PROCESS = "voice:process"
    EVIDENCE_VERIFY = "evidence:verify"
    APPROVAL_DECIDE = "approval:decide"
    AUDIT_READ = "audit:read"
    SYSTEM_ADMIN = "system:admin"


ROLE_PERMISSIONS: dict[UserRole, set[Permission]] = {
    UserRole.SYSTEM_ADMIN: {
        Permission.INCIDENT_CREATE,
        Permission.INCIDENT_READ,
        Permission.WORKFLOW_EXECUTE,
        Permission.VOICE_PROCESS,
        Permission.EVIDENCE_VERIFY,
        Permission.APPROVAL_DECIDE,
        Permission.AUDIT_READ,
        Permission.SYSTEM_ADMIN,
    },
    UserRole.DISTRICT_COLLECTOR: {
        Permission.INCIDENT_CREATE,
        Permission.INCIDENT_READ,
        Permission.WORKFLOW_EXECUTE,
        Permission.VOICE_PROCESS,
        Permission.EVIDENCE_VERIFY,
        Permission.APPROVAL_DECIDE,
        Permission.AUDIT_READ,
    },
    UserRole.REVENUE_COORDINATOR: {
        Permission.INCIDENT_CREATE,
        Permission.INCIDENT_READ,
        Permission.WORKFLOW_EXECUTE,
        Permission.VOICE_PROCESS,
        Permission.EVIDENCE_VERIFY,
        Permission.APPROVAL_DECIDE,
        Permission.AUDIT_READ,
    },
    UserRole.DEPARTMENT_OFFICER: {
        Permission.INCIDENT_CREATE,
        Permission.INCIDENT_READ,
        Permission.WORKFLOW_EXECUTE,
        Permission.VOICE_PROCESS,
        Permission.EVIDENCE_VERIFY,
    },
    UserRole.FIELD_OPERATOR: {
        Permission.INCIDENT_CREATE,
        Permission.INCIDENT_READ,
        Permission.VOICE_PROCESS,
    },
    UserRole.AUDITOR: {
        Permission.INCIDENT_READ,
        Permission.AUDIT_READ,
    },
}


def has_permission(role: UserRole, permission: Permission) -> bool:
    """Return True if role grants the requested permission."""
    return permission in ROLE_PERMISSIONS.get(role, set())


def has_department_access(
    role: UserRole,
    user_departments: list[Department],
    target_department: Department,
) -> bool:
    """Collectors, revenue coordinators, admins, and auditors hold cross-department access."""
    if role in {
        UserRole.SYSTEM_ADMIN,
        UserRole.DISTRICT_COLLECTOR,
        UserRole.REVENUE_COORDINATOR,
        UserRole.AUDITOR,
    }:
        return True
    return target_department in user_departments
