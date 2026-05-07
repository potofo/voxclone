"""Tests for the nightly purge command (Requirements 5.5, 10.3)."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.voices.models import VoiceProfile
from apps.voices.purge import (
    PurgeReport,
    purge_logically_deleted_profiles,
)


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user(email="o@x.com", oid="oid-o")


def _make_profile(owner: User, *, deleted_days_ago: int | None) -> VoiceProfile:
    deleted_at = (
        timezone.now() - timedelta(days=deleted_days_ago)
        if deleted_days_ago is not None
        else None
    )
    return VoiceProfile.objects.create(
        owner=owner,
        source=VoiceProfile.Source.GENERATED,
        blob_path=f"profiles/{owner.id}/{deleted_days_ago or 'live'}.pt",
        size_bytes=1024,
        sha256="0" * 64,
        deleted_at=deleted_at,
    )


@pytest.mark.django_db
class TestPurgeLogicallyDeletedProfiles:
    def test_only_profiles_older_than_grace_period_are_purged(
        self, owner: User
    ) -> None:
        live = _make_profile(owner, deleted_days_ago=None)
        recently_deleted = _make_profile(owner, deleted_days_ago=10)
        ready_for_purge = _make_profile(owner, deleted_days_ago=31)
        storage = MagicMock()

        report = purge_logically_deleted_profiles(
            storage=storage,
            grace_days=30,
        )
        assert report == PurgeReport(
            inspected=2,  # live profiles excluded
            purged=1,
            failed=0,
        )
        # Storage delete called only for the eligible profile.
        storage.delete.assert_called_once_with(
            "profiles", ready_for_purge.blob_path
        )
        # Database row removed.
        assert not VoiceProfile.objects.filter(pk=ready_for_purge.pk).exists()
        # Other rows untouched.
        assert VoiceProfile.objects.filter(pk=live.pk).exists()
        assert VoiceProfile.objects.filter(pk=recently_deleted.pk).exists()

    def test_dry_run_inspects_without_deleting(self, owner: User) -> None:
        ready = _make_profile(owner, deleted_days_ago=45)
        storage = MagicMock()

        report = purge_logically_deleted_profiles(
            storage=storage, grace_days=30, dry_run=True
        )
        assert report == PurgeReport(inspected=1, purged=0, failed=0)
        storage.delete.assert_not_called()
        # Row preserved for the operator to review.
        assert VoiceProfile.objects.filter(pk=ready.pk).exists()

    def test_blob_not_found_is_treated_as_already_purged(self, owner: User) -> None:
        from apps.common.storage import BlobNotFoundError

        ready = _make_profile(owner, deleted_days_ago=40)
        storage = MagicMock()
        storage.delete.side_effect = BlobNotFoundError("gone")

        report = purge_logically_deleted_profiles(
            storage=storage, grace_days=30
        )
        assert report.purged == 1
        assert report.failed == 0
        # Database row still removed; blob was already missing.
        assert not VoiceProfile.objects.filter(pk=ready.pk).exists()

    def test_storage_failure_keeps_row_for_retry(self, owner: User) -> None:
        from apps.common.storage import BlobStorageError

        ready = _make_profile(owner, deleted_days_ago=40)
        storage = MagicMock()
        storage.delete.side_effect = BlobStorageError("network down")

        report = purge_logically_deleted_profiles(
            storage=storage, grace_days=30
        )
        assert report.failed == 1
        assert report.purged == 0
        # Row preserved so the next run can retry.
        assert VoiceProfile.objects.filter(pk=ready.pk).exists()
