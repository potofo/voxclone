"""Custom user manager for the email + Entra ID OID identity model."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.auth.base_user import BaseUserManager

if TYPE_CHECKING:
    from apps.accounts.models import User


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def _create_user(
        self, email: str, oid: str, password: str | None, **extra: Any
    ) -> User:
        if not email:
            raise ValueError("email is required")
        if not oid:
            raise ValueError("oid is required")
        email = self.normalize_email(email)
        user = self.model(email=email, oid=oid, **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(
        self, email: str, oid: str, password: str | None = None, **extra: Any
    ) -> User:
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, oid, password, **extra)

    def create_superuser(
        self,
        email: str,
        oid: str = "local-superuser",
        password: str | None = None,
        **extra: Any,
    ) -> User:
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self._create_user(email, oid, password, **extra)
