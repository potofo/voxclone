"""Tests for ownership / admin permission classes (Requirements 7.9)."""
from __future__ import annotations

import logging

import pytest
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User
from apps.common.permissions import IsOwnerOrAdmin, log_admin_access


class _FakeOwned:
    def __init__(self, owner: User) -> None:
        self.owner = owner
        self.id = "vp_fake"


@pytest.mark.django_db
class TestIsOwnerOrAdmin:
    @pytest.fixture
    def owner(self) -> User:
        return User.objects.create_user(email="owner@x.com", oid="oid-owner")

    @pytest.fixture
    def stranger(self) -> User:
        return User.objects.create_user(email="strange@x.com", oid="oid-stranger")

    @pytest.fixture
    def admin(self) -> User:
        return User.objects.create_user(
            email="admin@x.com", oid="oid-admin", roles=["admin"]
        )

    def test_owner_has_object_permission(self, owner: User) -> None:
        request = APIRequestFactory().get("/x")
        request.user = owner
        obj = _FakeOwned(owner)
        assert IsOwnerOrAdmin().has_object_permission(request, view=None, obj=obj)

    def test_stranger_has_no_object_permission(
        self, owner: User, stranger: User
    ) -> None:
        request = APIRequestFactory().get("/x")
        request.user = stranger
        obj = _FakeOwned(owner)
        assert not IsOwnerOrAdmin().has_object_permission(request, view=None, obj=obj)

    def test_admin_has_object_permission_on_other_users_resource(
        self, owner: User, admin: User, caplog
    ) -> None:
        request = APIRequestFactory().get("/x")
        request.user = admin
        request.method = "GET"
        request.path = "/voices/profiles/vp_fake"
        obj = _FakeOwned(owner)
        with caplog.at_level(logging.INFO, logger="audit"):
            assert IsOwnerOrAdmin().has_object_permission(
                request, view=None, obj=obj
            )
        # Admin override is recorded for audit (Requirements 7.9).
        admin_log_entries = [r for r in caplog.records if r.name == "audit"]
        assert len(admin_log_entries) == 1
        message = admin_log_entries[0].getMessage()
        assert "admin" in message
        assert "oid-admin" in message
        assert "vp_fake" in message


@pytest.mark.django_db
class TestLogAdminAccess:
    @pytest.fixture
    def admin(self) -> User:
        return User.objects.create_user(
            email="admin@x.com", oid="oid-admin", roles=["admin"]
        )

    def test_emits_audit_log_with_request_id(self, admin: User, caplog) -> None:
        from apps.common.request_id import bind_request_id

        with caplog.at_level(logging.INFO, logger="audit"):
            with bind_request_id("rid-admin-1"):
                log_admin_access(
                    user=admin,
                    method="DELETE",
                    path="/voices/profiles/vp_x",
                    target_id="vp_x",
                    owner_id="other-uuid",
                )

        records = [r for r in caplog.records if r.name == "audit"]
        assert records
        message = records[0].getMessage()
        assert "rid-admin-1" in message
        assert "DELETE" in message
        assert "/voices/profiles/vp_x" in message
