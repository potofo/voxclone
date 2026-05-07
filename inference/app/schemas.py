"""Wire schemas exchanged with the Backend API and Service Bus (Requirements 1.6, 3.7, 4.2)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

JobType = Literal["create_profile", "synthesize", "clone"]
JobStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
LanguageCode = Literal["Auto", "Japanese", "English", "Chinese", "Korean"]


class JobMessage(BaseModel):
    """Service Bus job envelope sent by Backend API → Inference Worker."""

    job_id: str
    job_type: JobType
    owner_id: str
    request_id: str

    # create_profile / clone share these
    ref_audio_blob_path: str | None = None
    ref_text: str | None = None
    x_vector_only: bool = False

    # synthesize / clone share these
    text: str | None = None
    language: LanguageCode = "Auto"

    # synthesize only
    profile_blob_path: str | None = None

    # Output destination (always required - even create_profile saves the .pt)
    output_blob_path: str

    @model_validator(mode="after")
    def _validate_required_fields_per_job_type(self) -> JobMessage:
        if self.job_type == "create_profile":
            if not self.ref_audio_blob_path:
                raise ValueError("create_profile requires ref_audio_blob_path")
        elif self.job_type == "synthesize":
            if not self.profile_blob_path or not self.text:
                raise ValueError("synthesize requires profile_blob_path and text")
        elif self.job_type == "clone":
            if not self.ref_audio_blob_path or not self.text:
                raise ValueError("clone requires ref_audio_blob_path and text")
        return self


class StatusUpdate(BaseModel):
    """Callback payload Inference → Backend API."""

    job_id: str
    status: JobStatus
    progress: float | None = Field(default=None, ge=0.0, le=1.0)
    error_code: str | None = None
    error_detail: str | None = None
    output_blob_path: str | None = None
    request_id: str | None = None
