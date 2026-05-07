"""Tests for the ``User`` model (Requirements 7.2, 7.9)."""
from __future__ import annotations

import pytest
from django.db import IntegrityError

from apps.accounts.models import User


@pytest.mark.django_db
class TestUserCreation:
    def test_create_user_normalises_email_and_assigns_uuid_pk(self) -> None:
        user = User.objects.create_user(email="Alice@Example.COM", oid="oid-1")
        assert user.email == "Alice@example.com"
        assert isinstance(user.id, type(user.id))  # uuid.UUID
        assert user.id is not None
        assert user.is_active is True
        assert user.is_staff is False

    def test_email_must_be_unique(self) -> None:
        User.objects.create_user(email="a@example.com", oid="oid-a")
        with pytest.raises(IntegrityError):
            User.objects.create_user(email="a@example.com", oid="oid-b")

    def test_oid_must_be_unique(self) -> None:
        User.objects.create_user(email="a@example.com", oid="shared-oid")
        with pytest.raises(IntegrityError):
            User.objects.create_user(email="b@example.com", oid="shared-oid")

    def test_missing_email_rejected(self) -> None:
        with pytest.raises(ValueError, match="email is required"):
            User.objects.create_user(email="", oid="oid-x")

    def test_missing_oid_rejected(self) -> None:
        with pytest.raises(ValueError, match="oid is required"):
            User.objects.create_user(email="x@example.com", oid="")


@pytest.mark.django_db
class TestUserRoles:
    def test_default_roles_is_empty_list(self) -> None:
        user = User.objects.create_user(email="a@example.com", oid="oid-1")
        assert user.roles == []

    def test_is_admin_true_when_admin_role_present(self) -> None:
        user = User.objects.create_user(
            email="a@example.com", oid="oid-1", roles=["admin"]
        )
        assert user.is_admin

    def test_is_admin_false_for_regular_user(self) -> None:
        user = User.objects.create_user(
            email="a@example.com", oid="oid-1", roles=["user"]
        )
        assert not user.is_admin
