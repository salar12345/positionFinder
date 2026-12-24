from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.choices import EmploymentType, RemoteType, Seniority
from apps.core.models import TimeStampedModel


class JobQuerySet(models.QuerySet):
    def canonical(self):
        """Exclude rows that are duplicates of a job from another source."""
        return self.filter(duplicate_of__isnull=True)

    def searchable(self):
        """What every search reads: active, canonical jobs (backed by a partial index)."""
        return self.filter(is_active=True, duplicate_of__isnull=True)


class Job(TimeStampedModel):
    """A job posting, shared by all users. One row per (source, external_id)."""

    class SalaryPeriod(models.TextChoices):
        YEAR = "year", "Per year"
        MONTH = "month", "Per month"
        HOUR = "hour", "Per hour"

    source = models.ForeignKey("sources.Source", on_delete=models.PROTECT, related_name="jobs")
    external_id = models.CharField(max_length=255)
    url = models.URLField(max_length=1000, help_text="The job's page at the source (attribution).")
    apply_url = models.URLField(max_length=1000, blank=True, help_text="Use unchanged.")

    title = models.CharField(max_length=300)
    title_canonical = models.CharField(
        max_length=100, blank=True, db_index=True, help_text="Title family, e.g. Backend Engineer."
    )
    company_name = models.CharField(max_length=300, blank=True)
    company_key = models.CharField(max_length=200, blank=True, db_index=True)
    location_raw = models.CharField(max_length=300, blank=True)
    country = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    regions = models.JSONField(
        default=list, blank=True, help_text="Where candidates may be: countries and/or regions."
    )
    remote_type = models.CharField(
        max_length=20, choices=RemoteType.choices, default=RemoteType.UNKNOWN
    )
    employment_type = models.CharField(
        max_length=20, choices=EmploymentType.choices, default=EmploymentType.UNKNOWN
    )
    seniority = models.CharField(
        max_length=20, choices=Seniority.choices, default=Seniority.UNKNOWN
    )

    salary_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_currency = models.CharField(max_length=3, blank=True)
    salary_period = models.CharField(max_length=10, choices=SalaryPeriod.choices, blank=True)
    salary_text = models.CharField(
        max_length=100,
        blank=True,
        help_text="Salary as free text, when the source gives no numbers.",
    )

    description_html = models.TextField(blank=True, help_text="As received from the source.")
    description = models.TextField(blank=True, help_text="Plain text (derived in Step 5).")
    skills = models.JSONField(default=list, blank=True)
    tags = models.JSONField(default=list, blank=True)

    posted_at = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    fingerprint = models.CharField(
        max_length=64,
        blank=True,
        db_index=True,
        help_text="Hash of normalized title + company + location, for cross-source dedup.",
    )
    duplicate_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="duplicates",
        help_text="Set when this job is the same posting as another (canonical) job.",
    )
    raw = models.JSONField(default=dict, blank=True, help_text="Original source payload.")
    normalized_version = models.PositiveSmallIntegerField(default=0)

    objects = JobQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"], name="job_unique_source_external_id"
            ),
            models.CheckConstraint(
                condition=Q(salary_min__isnull=True)
                | Q(salary_max__isnull=True)
                | Q(salary_min__lte=models.F("salary_max")),
                name="job_salary_min_lte_max",
            ),
        ]
        indexes = [
            models.Index(fields=["posted_at"], name="job_posted_at_idx"),
            models.Index(
                fields=["-posted_at"],
                name="job_searchable_idx",
                condition=Q(is_active=True, duplicate_of__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} @ {self.company_name or '?'} ({self.source.key})"
