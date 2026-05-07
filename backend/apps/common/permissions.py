"""Authorisation primitives shared across apps (Requirements 7.9)."""
from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from rest_framework import permissions

from apps.common.request_id import current_request_id

_audit_logger = logging.getLogger(getattr(settings, "AUDIT_LOGGER_NAME", "audit"))


def _is_admin(user: Any) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    return "admin" in (getattr(user, "roles", None) or [])


def log_admin_access(
    *,
    user: Any,
    method: str,
    path: str,
    target_id: str | None = None,
    owner_id: str | None = None,
) -> None:
    """Write a structured audit record for an admin override (Requirements 7.9)."""
    request_id = current_request_id() or ""
    parts = [
        "role=admin",
        f"actor_oid={getattr(user, 'oid', '?')}",
        f"actor_id={getattr(user, 'id', '?')}",
        f"method={method}",
        f"path={path}",
        f"target_id={target_id or ''}",
        f"target_owner_id={owner_id or ''}",
        f"request_id={request_id}",
    ]
    _audit_logger.info(" ".join(parts))


class IsOwnerOrAdmin(permissions.BasePermission):
    """Allow access when the user owns the resource or carries the ``admin`` role.

    Admin overrides are written to the audit logger (Requirements 7.9).
    """

    def has_permission(self, request, view) -> bool:  # type: ignore[override]
        return bool(getattr(request.user, "is_authenticated", False))

    def has_object_permission(self, request, view, obj) -> bool:  # type: ignore[override]
        owner = getattr(obj, "owner", None)
        owner_id = getattr(owner, "id", None) if owner is not None else None
        user = request.user
        if owner_id is not None and user.id == owner_id:
            return True
        if _is_admin(user):
            log_admin_access(
                user=user,
                method=getattr(request, "method", "?"),
                path=getattr(request, "path", "?"),
                target_id=getattr(obj, "id", None),
                owner_id=str(owner_id) if owner_id is not None else None,
            )
            return True
        return False
