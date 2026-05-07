"""Tests for VoiceProfile (Requirements 1.8, 5.4, 10.6)."""
from __future__ import annotations

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.common.ids import is_profile_id
from apps.voices.models import VoiceProfile


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="owner@example.com", oid="owner-oid")


@pytest.mark.django_db
class TestVoiceProfile:
    def test_default_id_is_prefixed_ulid(self, owner: User) -> None:
        profile = VoiceProfile.objects.create(
            owner=owner,
            source=VoiceProfile.Source.GENERATED,
            blob_path="profiles/x/y.pt",
            size_bytes=1024,
            sha256="0" * 64,
        )
        assert is_profile_id(profile.id)

    def test_explicit_id_is_preserved(self, owner: User) -> None:
        profile = VoiceProfile.objects.create(
            id="vp_01HZX2A4Q3RAB6CDV0MAYNB7K9",
            owner=owner,
            source=VoiceProfile.Source.UPLOADED,
            blob_path="profiles/x/y.pt",
            size_bytes=1024,
            sha256="a" * 64,
        )
        assert profile.id == "vp_01HZX2A4Q3RAB6CDV0MAYNB7K9"

    def test_is_deleted_is_false_by_default(self, owner: User) -> None:
        profile = VoiceProfile.objects.create(
            owner=owner,
            source=VoiceProfile.Source.GENERATED,
            blob_path="profiles/x/y.pt",
            size_bytes=1024,
            sha256="0" * 64,
        )
        assert profile.is_deleted is False

    def test_logical_delete_sets_deleted_at(self, owner: User) -> None:
        profile = VoiceProfile.objects.create(
            owner=owner,
            source=VoiceProfile.Source.GENERATED,
            blob_path="profiles/x/y.pt",
            size_bytes=1024,
            sha256="0" * 64,
        )
        now = timezone.now()
        profile.deleted_at = now
        profile.save()
        profile.refresh_from_db()
        assert profile.is_deleted
        assert profile.deleted_at is not None

    def test_active_profiles_query_excludes_logical_deletes(self, owner: User) -> None:
        VoiceProfile.objects.create(
            owner=owner,
            source=VoiceProfile.Source.GENERATED,
            blob_path="profiles/x/active.pt",
            size_bytes=1024,
            sha256="0" * 64,
        )
        VoiceProfile.objects.create(
            owner=owner,
            source=VoiceProfile.Source.GENERATED,
            blob_path="profiles/x/deleted.pt",
            size_bytes=1024,
            sha256="0" * 64,
            deleted_at=timezone.now(),
        )
        active = VoiceProfile.objects.filter(owner=owner, deleted_at__isnull=True)
        assert active.count() == 1
