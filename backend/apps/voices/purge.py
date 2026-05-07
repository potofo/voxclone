"""Nightly purge of soft-deleted voice profiles (Requirements 5.5, 10.3, 10.4).

Profiles are logically removed by setting ``deleted_at`` (Requirements 5.4).
After a configurable grace period (30 days by default) the underlying
``profiles/<user>/<id>.pt`` blob is deleted from Azure Blob Storage and the
DB row is removed. Failures are reported back so the operator can retry.

Designed to be called from a Container Apps cron job; the management
command in :mod:`apps.voices.management.commands.purge_deleted_profiles`
wraps this function and pulls the storage client from settings.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from django.utils import timezone

from apps.common.storage import BlobNotFoundError, BlobStorageError
from apps.voices.models import VoiceProfile


class _StorageLike(Protocol):
    def delete(self, container: str, blob_path: str) -> None: ...


@dataclass(frozen=True)
class PurgeReport:
    inspected: int
    purged: int
    failed: int


PROFILES_CONTAINER = "profiles"


def purge_logically_deleted_profiles(
    *,
    storage: _StorageLike,
    grace_days: int = 30,
    dry_run: bool = False,
) -> PurgeReport:
    """Delete profile blobs whose ``deleted_at`` is older than ``grace_days``.

    ``inspected`` counts every soft-deleted profile we considered (i.e. live
    rows are excluded), while ``purged`` only reflects rows that crossed the
    grace-period cutoff and were removed successfully.
    """
    cutoff = timezone.now() - timedelta(days=grace_days)
    candidates = list(
        VoiceProfile.objects.filter(deleted_at__isnull=False).order_by("deleted_at")
    )
    inspected = len(candidates)
    if dry_run:
        return PurgeReport(inspected=inspected, purged=0, failed=0)

    purged = 0
    failed = 0
    for profile in candidates:
        if profile.deleted_at and profile.deleted_at > cutoff:
            continue  # still within the grace window
        try:
            storage.delete(PROFILES_CONTAINER, profile.blob_path)
        except BlobNotFoundError:
            # Blob already gone (e.g. lifecycle policy raced us). Treat as
            # successful so the DB row still gets cleaned up.
            pass
        except BlobStorageError:
            failed += 1
            continue
        profile.delete()
        purged += 1
    return PurgeReport(inspected=inspected, purged=purged, failed=failed)
