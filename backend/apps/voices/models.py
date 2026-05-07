"""Voice profile model (Requirements 1.x, 2.x, 5.x, 10.6)."""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.common.ids import generate_profile_id


class VoiceProfile(models.Model):
    class Source(models.TextChoices):
        GENERATED = "generated", "generated"
        UPLOADED = "uploaded", "uploaded"

    id = models.CharField(max_length=32, primary_key=True, default=generate_profile_id)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profiles",
    )
    name = models.CharField(max_length=128, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    x_vector_only = models.BooleanField(default=False)
    ref_text = models.TextField(blank=True, default="")
    blob_path = models.CharField(max_length=512)
    size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "voice_profiles"
        indexes = [
            models.Index(
                fields=["owner"],
                condition=models.Q(deleted_at__isnull=True),
                name="idx_profiles_owner_active",
            ),
            models.Index(
                fields=["deleted_at"],
                condition=models.Q(deleted_at__isnull=False),
                name="idx_profiles_deleted",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(source__in=("generated", "uploaded")),
                name="ck_voice_profiles_source",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.id} ({self.name})" if self.name else self.id

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None
