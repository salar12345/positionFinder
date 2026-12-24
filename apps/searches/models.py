from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel, UserOwnedQuerySet


class SearchRequestQuerySet(UserOwnedQuerySet):
    user_path = "user"


class SearchRequest(TimeStampedModel):
    """One run of a job search for a user's profile."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        PARTIAL = "partial", "Partial (some sources failed)"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="searches"
    )
    profile = models.ForeignKey(
        "resumes.Profile", on_delete=models.CASCADE, related_name="searches"
    )
    profile_snapshot = models.JSONField(
        default=dict, help_text="Copy of the profile at search time."
    )
    filters = models.JSONField(
        default=dict,
        blank=True,
        help_text="{remote_only, location, posted_within_days, sources, min_score}",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    objects = SearchRequestQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"], name="search_user_created_idx")]

    def __str__(self) -> str:
        return f"Search #{self.pk} by {self.user} ({self.status})"


class SourceRunQuerySet(UserOwnedQuerySet):
    user_path = "search__user"


class SourceRun(TimeStampedModel):
    """Progress of one source within one search (drives the live per-source status)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    search = models.ForeignKey(SearchRequest, on_delete=models.CASCADE, related_name="source_runs")
    source = models.ForeignKey("sources.Source", on_delete=models.PROTECT, related_name="runs")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    from_cache = models.BooleanField(default=False)
    jobs_fetched = models.PositiveIntegerField(default=0)
    jobs_new = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = SourceRunQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["search", "source"], name="sourcerun_unique_per_search")
        ]

    def __str__(self) -> str:
        return f"{self.source.key} for search #{self.search_id} ({self.status})"


class SearchResultQuerySet(UserOwnedQuerySet):
    user_path = "search__user"


class SearchResult(TimeStampedModel):
    """A scored job within a search. Always points to a canonical job."""

    search = models.ForeignKey(SearchRequest, on_delete=models.CASCADE, related_name="results")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="search_results")
    score = models.FloatField(help_text="0–100")
    score_breakdown = models.JSONField(default=dict, blank=True)
    matched_skills = models.JSONField(default=list, blank=True)
    missing_skills = models.JSONField(default=list, blank=True)
    rank = models.PositiveIntegerField()

    objects = SearchResultQuerySet.as_manager()

    class Meta:
        ordering = ["search", "rank"]
        constraints = [
            models.UniqueConstraint(fields=["search", "job"], name="result_unique_job_per_search"),
            models.CheckConstraint(
                condition=models.Q(score__gte=0, score__lte=100), name="result_score_0_100"
            ),
        ]
        indexes = [models.Index(fields=["search", "-score"], name="result_search_score_idx")]

    def __str__(self) -> str:
        return f"#{self.rank} {self.job.title} ({self.score:.0f})"


class AlertQuerySet(UserOwnedQuerySet):
    user_path = "user"


class Alert(TimeStampedModel):
    """A saved search that emails new matching jobs (Step 9)."""

    class Frequency(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alerts"
    )
    name = models.CharField(max_length=100, blank=True)
    filters = models.JSONField(default=dict, blank=True, help_text="Same as SearchRequest.filters")
    frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.DAILY)
    is_active = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(
        null=True, blank=True, help_text="Jobs first seen after this are new for the next run."
    )
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_sent_count = models.PositiveIntegerField(default=0)

    objects = AlertQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_frequency_display()} alert for {self.user}"
