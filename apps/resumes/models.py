import uuid
from pathlib import PurePath

from django.conf import settings
from django.db import models

from apps.core.choices import Seniority
from apps.core.models import TimeStampedModel, UserOwnedQuerySet


def resume_upload_to(instance: "Resume", filename: str) -> str:
    """Store as resumes/<user_id>/<uuid>.<ext> so the original filename never hits disk."""
    ext = PurePath(filename).suffix.lower()
    return f"resumes/{instance.user_id}/{uuid.uuid4().hex}{ext}"


class ResumeQuerySet(UserOwnedQuerySet):
    user_path = "user"


class Resume(TimeStampedModel):
    """The uploaded CV file and its extracted text. Optional; each user has at most one."""

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        PARSING = "parsing", "Parsing"
        PARSED = "parsed", "Parsed"
        FAILED = "failed", "Failed"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="resume"
    )
    file = models.FileField(upload_to=resume_upload_to)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, help_text="Detects re-upload of the identical file.")
    raw_text = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UPLOADED)
    error = models.TextField(blank=True)

    objects = ResumeQuerySet.as_manager()

    def __str__(self) -> str:
        return f"{self.original_filename} ({self.user})"


class ProfileQuerySet(UserOwnedQuerySet):
    user_path = "user"


class Profile(TimeStampedModel):
    """The user's search input: typed in by hand and/or filled from their (optional) resume."""

    class RemotePreference(models.TextChoices):
        REMOTE_ONLY = "remote_only", "Remote only"
        REMOTE_OR_HYBRID = "remote_or_hybrid", "Remote or hybrid"
        ANY = "any", "Any"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    titles = models.JSONField(default=list, blank=True)
    skills = models.JSONField(default=list, blank=True)
    description = models.TextField(
        max_length=5000,
        blank=True,
        help_text="Free text: the user's experience and the job they are looking for.",
    )
    years_experience = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    seniority = models.CharField(
        max_length=20, choices=Seniority.choices, default=Seniority.UNKNOWN
    )
    location = models.CharField(max_length=255, blank=True)
    remote_preference = models.CharField(
        max_length=20, choices=RemotePreference.choices, default=RemotePreference.ANY
    )
    extracted = models.JSONField(
        default=dict, blank=True, help_text="Resume parser output + evidence, for debugging."
    )
    is_edited = models.BooleanField(default=False)

    objects = ProfileQuerySet.as_manager()

    def __str__(self) -> str:
        return f"Profile of {self.user}"

    def snapshot(self) -> dict:
        """JSON copy stored on each SearchRequest, so old results stay explainable."""
        return {
            "titles": list(self.titles),
            "skills": list(self.skills),
            "description": self.description,
            "years_experience": (
                float(self.years_experience) if self.years_experience is not None else None
            ),
            "seniority": self.seniority,
            "location": self.location,
            "remote_preference": self.remote_preference,
        }
