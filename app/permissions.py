"""Documented role-to-permission mapping for server-side authorization."""

from __future__ import annotations

ROLES = frozenset({"INSPECTOR", "PRODUCTION_LEAD", "QUALITY_HEAD"})

PERMISSION_ROLES: dict[str, frozenset[str]] = {
    "view_all": ROLES,
    "create_lot": frozenset({"INSPECTOR", "PRODUCTION_LEAD"}),
    "record_reading": frozenset({"INSPECTOR", "QUALITY_HEAD"}),
    "record_final_inspection": frozenset({"INSPECTOR", "QUALITY_HEAD"}),
    "split_lot": frozenset({"INSPECTOR", "PRODUCTION_LEAD"}),
    "pack_good_sub_lot": frozenset({"PRODUCTION_LEAD", "QUALITY_HEAD"}),
    "place_manual_hold": frozenset({"QUALITY_HEAD"}),
    "place_manual_quarantine": frozenset({"QUALITY_HEAD"}),
    "release_on_hold": frozenset({"QUALITY_HEAD"}),
    "record_containment_sort": frozenset({"INSPECTOR", "QUALITY_HEAD"}),
    "approve_containment_sort": frozenset({"QUALITY_HEAD"}),
    "void_reading": frozenset({"INSPECTOR", "QUALITY_HEAD"}),
    "record_external_release": frozenset({"PRODUCTION_LEAD"}),
    "manage_api_clients": frozenset({"QUALITY_HEAD"}),
    # Dispatch check is reserved for the read-only API-key scanner client.
    "dispatch_check": frozenset(),
}

PERMISSIONS_BY_ROLE: dict[str, frozenset[str]] = {
    role: frozenset(
        permission
        for permission, allowed_roles in PERMISSION_ROLES.items()
        if role in allowed_roles
    )
    for role in ROLES
}


def permissions_for_role(role: str) -> list[str]:
    """Return sorted permission names granted to a documented role."""
    return sorted(PERMISSIONS_BY_ROLE.get(role, frozenset()))


def role_has_permission(role: str, permission: str) -> bool:
    """Check whether a role is allowed to perform a documented operation."""
    return role in PERMISSION_ROLES.get(permission, frozenset())


def can_void_reading(
    *,
    actor_user_id: int,
    actor_role: str,
    reading_inspector_user_id: int,
) -> bool:
    """Void rule: Quality Head voids any reading; Inspector only her own."""
    if actor_role == "QUALITY_HEAD":
        return True
    if actor_role == "INSPECTOR":
        return actor_user_id == reading_inspector_user_id
    return False
