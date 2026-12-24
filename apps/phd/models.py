"""PhD finder: cached universities/professors (shared, public research data) and per-user
searches (private)."""

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel, UserOwnedQuerySet


class University(TimeStampedModel):
    """An institution from OpenAlex (shared by all users)."""

    openalex_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=300)
    country_code = models.CharField(max_length=2, db_index=True)
    region = models.CharField(max_length=150, blank=True, help_text="Province / state")
    city = models.CharField(max_length=150, blank=True)
    homepage_url = models.URLField(max_length=500, blank=True)
    ror = models.URLField(max_length=200, blank=True)
    kind = models.CharField(max_length=30, blank=True, help_text="OpenAlex type, e.g. education")

    class Meta:
        verbose_name_plural = "universities"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def openalex_url(self) -> str:
        return f"https://openalex.org/{self.openalex_id}"


class Professor(TimeStampedModel):
    """A research group leader from OpenAlex (shared by all users)."""

    openalex_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    orcid = models.URLField(max_length=100, blank=True)
    university = models.ForeignKey(
        University, on_delete=models.SET_NULL, null=True, blank=True, related_name="professors"
    )
    works_count = models.PositiveIntegerField(default=0)
    cited_by_count = models.PositiveIntegerField(default=0)
    h_index = models.PositiveIntegerField(default=0)
    topics = models.JSONField(default=list, blank=True, help_text="Research topic names")

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def openalex_url(self) -> str:
        return f"https://openalex.org/{self.openalex_id}"

    @property
    def last_name(self) -> str:
        parts = self.name.replace(",", " ").split()
        return parts[-1] if parts else self.name


class PhdSearchQuerySet(UserOwnedQuerySet):
    user_path = "user"


class PhdSearch(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="phd_searches"
    )
    fields = models.JSONField(default=list, help_text="Keys from apps.phd.fields.FIELDS")
    country_code = models.CharField(max_length=2)
    country_name = models.CharField(max_length=100, blank=True)
    region = models.CharField(max_length=150, blank=True, help_text="Province / state (optional)")
    interests = models.TextField(blank=True, max_length=2000, help_text="Extra research interests")
    student_name = models.CharField(max_length=100, blank=True)
    start_term = models.CharField(max_length=50, blank=True, help_text="e.g. Fall 2027")
    profile_snapshot = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = PhdSearchQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "PhD search"
        verbose_name_plural = "PhD searches"

    def __str__(self) -> str:
        return f"PhD search #{self.pk} ({self.country_code} {self.region})"


class PhdSearchUniversity(models.Model):
    search = models.ForeignKey(PhdSearch, on_delete=models.CASCADE, related_name="universities")
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name="+")
    rank = models.PositiveIntegerField()
    field_works = models.JSONField(default=dict, help_text="{field key: recent papers}")
    funded_projects = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["search", "rank"]
        constraints = [
            models.UniqueConstraint(fields=["search", "university"], name="phd_uni_once")
        ]

    def __str__(self) -> str:
        return f"#{self.rank} {self.university_id} in PhD search {self.search_id}"


class PhdSearchProfessor(models.Model):
    search = models.ForeignKey(PhdSearch, on_delete=models.CASCADE, related_name="professors")
    professor = models.ForeignKey(Professor, on_delete=models.CASCADE, related_name="+")
    rank = models.PositiveIntegerField()
    score = models.FloatField()
    score_breakdown = models.JSONField(default=dict)
    fields = models.JSONField(default=list)
    pi_papers = models.PositiveIntegerField(default=0)
    recent_works = models.JSONField(default=list, help_text="[{title, year, doi}]")
    matched_terms = models.JSONField(default=list, blank=True)
    grants = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["search", "rank"]
        constraints = [
            models.UniqueConstraint(fields=["search", "professor"], name="phd_prof_once"),
            models.CheckConstraint(
                condition=models.Q(score__gte=0, score__lte=100), name="phd_prof_score_0_100"
            ),
        ]

    def __str__(self) -> str:
        return f"#{self.rank} {self.professor_id} ({self.score:.0f}) in PhD search {self.search_id}"
