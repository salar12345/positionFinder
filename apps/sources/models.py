from django.db import models

from apps.core.models import TimeStampedModel


class Source(TimeStampedModel):
    """A job source. Adapter code lives in apps/sources/adapters/<key>.py (Step 4);
    this row holds runtime settings so sources can be switched on/off from the admin."""

    class Kind(models.TextChoices):
        REMOTE_BOARD = "remote_board", "Remote job board"
        JOB_BOARD = "job_board", "Job board"
        AGGREGATOR = "aggregator", "Aggregator"
        COMPANY_BOARD = "company_board", "Company career pages"

    key = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    enabled = models.BooleanField(default=True)
    config = models.JSONField(default=dict, blank=True)
    last_fetch_at = models.DateTimeField(
        null=True, blank=True, help_text="Last fetch attempt (used for the politeness interval)."
    )
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
