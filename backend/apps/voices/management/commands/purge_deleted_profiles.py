"""Django management command for nightly profile purge (Requirements 5.5, 10.3)."""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.common.storage import BlobStorageClient
from apps.voices.purge import purge_logically_deleted_profiles


class Command(BaseCommand):
    help = (
        "Permanently delete voice-profile blobs whose deleted_at is older "
        "than the configured grace period."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--grace-days",
            type=int,
            default=30,
            help="Number of days to wait after logical deletion (default: 30).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Inspect and report only, without deleting blobs or rows.",
        )

    def handle(self, *args, **options) -> None:
        logger = logging.getLogger(__name__)
        storage = BlobStorageClient.from_settings(settings)

        report = purge_logically_deleted_profiles(
            storage=storage,
            grace_days=options["grace_days"],
            dry_run=options["dry_run"],
        )
        message = (
            f"profile purge complete (dry_run={options['dry_run']}): "
            f"inspected={report.inspected} purged={report.purged} "
            f"failed={report.failed}"
        )
        logger.info(message)
        self.stdout.write(message)
