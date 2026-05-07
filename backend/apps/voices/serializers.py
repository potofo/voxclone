"""DRF serializers for the voices app."""
from __future__ import annotations

from rest_framework import serializers

from apps.voices.models import VoiceProfile


class VoiceProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = VoiceProfile
        fields = (
            "id",
            "name",
            "source",
            "x_vector_only",
            "ref_text",
            "size_bytes",
            "sha256",
            "created_at",
        )
        read_only_fields = fields


class VoiceProfileWithUrlSerializer(VoiceProfileSerializer):
    sas_url = serializers.CharField(read_only=True)
    job_id = serializers.CharField(read_only=True, required=False)
    status_url = serializers.CharField(read_only=True, required=False)

    class Meta(VoiceProfileSerializer.Meta):
        fields = (
            *VoiceProfileSerializer.Meta.fields,
            "sas_url",
            "job_id",
            "status_url",
        )
        read_only_fields = fields


class CreateFromAudioRequestSerializer(serializers.Serializer):
    ref_audio = serializers.FileField()
    ref_text = serializers.CharField(required=False, allow_blank=True, default="")
    x_vector_only = serializers.BooleanField(default=False)
    name = serializers.CharField(required=False, allow_blank=True, default="")

    REF_TEXT_MAX_LENGTH = 500

    def validate_ref_text(self, value: str) -> str:
        if value and len(value) > self.REF_TEXT_MAX_LENGTH:
            raise serializers.ValidationError(
                f"ref_text exceeds {self.REF_TEXT_MAX_LENGTH} characters"
            )
        return value


class UploadPtRequestSerializer(serializers.Serializer):
    pt_file = serializers.FileField()
    name = serializers.CharField(required=False, allow_blank=True, default="")


class SynthesizeRequestSerializer(serializers.Serializer):
    profile_id = serializers.CharField()
    text = serializers.CharField(max_length=2_000)
    language = serializers.ChoiceField(
        choices=("Auto", "Japanese", "English", "Chinese", "Korean"),
        default="Auto",
    )
    async_mode = serializers.BooleanField(default=True)


class CloneRequestSerializer(serializers.Serializer):
    ref_audio = serializers.FileField()
    ref_text = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(max_length=2_000)
    language = serializers.ChoiceField(
        choices=("Auto", "Japanese", "English", "Chinese", "Korean"),
        default="Auto",
    )
    x_vector_only = serializers.BooleanField(default=False)
    async_mode = serializers.BooleanField(default=True)
