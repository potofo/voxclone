"""User model backed by Microsoft Entra ID identities (Requirements 7.x)."""
from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from apps.accounts.managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    """Application user identified primarily by their Entra ID ``oid`` claim.

    The production schema in design.md stores ``roles`` as ``TEXT[]``. We use
    Django's portable ``JSONField`` here so the same model runs on both
    PostgreSQL (JSONB) and SQLite (JSON1) without an ArrayField dependency. The
    runtime payload is identical: a flat list of role strings.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    display_name = models.CharField(max_length=128, blank=True)
    oid = models.CharField(max_length=128, unique=True)
    roles = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["oid"]

    objects = UserManager()

    class Meta:
        db_table = "users"
        indexes = [
            models.Index(fields=["oid"], name="idx_users_oid"),
            models.Index(fields=["email"], name="idx_users_email"),
        ]

    def __str__(self) -> str:
        return self.email

    @property
    def is_admin(self) -> bool:
        return "admin" in (self.roles or [])
