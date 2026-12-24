"""The contract every job source adapter implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.choices import EmploymentType, RemoteType


class SkipItem(Exception):
    """Raised by `map()` for an item that can't be used (missing id/title/url...)."""


class SourceError(Exception):
    """A whole fetch failed (network, HTTP error after retries, bad JSON)."""


@dataclass
class SourceQuery:
    """Optional hints. Sources that can't filter simply ignore them."""

    keywords: list[str] = field(default_factory=list)
    since: datetime | None = None


@dataclass
class JobData:
    """A job mapped from a source, in our field names. Saved as a `Job` row."""

    external_id: str
    title: str
    url: str  # the job's page at the source (attribution link)
    company_name: str = ""
    apply_url: str = ""
    location_raw: str = ""
    remote_type: str = RemoteType.UNKNOWN
    employment_type: str = EmploymentType.UNKNOWN
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    salary_currency: str = ""
    salary_period: str = ""
    salary_text: str = ""
    tags: list[str] = field(default_factory=list)
    description_html: str = ""
    posted_at: datetime | None = None
    expires_at: datetime | None = None
    raw: dict = field(default_factory=dict)

    def __post_init__(self):
        if not (self.external_id and self.title and self.url):
            raise SkipItem("missing external_id, title or url")
        # Keep the DB check constraint happy: drop impossible ranges instead of failing.
        if self.salary_min and self.salary_max and self.salary_min > self.salary_max:
            self.salary_min, self.salary_max = self.salary_max, self.salary_min


class JobSource(ABC):
    key: str
    name: str  # shown to users as "via <name>"
    attribution_url: str
    min_interval: timedelta = timedelta(hours=1)
    max_items: int = 1000

    def __init__(self, config: dict | None = None):
        config = config or {}
        if "min_interval_minutes" in config:
            self.min_interval = timedelta(minutes=int(config["min_interval_minutes"]))
        if "max_items" in config:
            self.max_items = int(config["max_items"])
        self.config = config

    @abstractmethod
    def fetch(self, client, query: SourceQuery) -> Iterator[dict]:
        """Yield raw job items from the source (handles pagination and `max_items`)."""

    @abstractmethod
    def map(self, item: dict) -> JobData:
        """Turn one raw item into JobData, or raise SkipItem."""


# --- Small helpers shared by adapters ---------------------------------------------------

_EMPLOYMENT = {
    "full": EmploymentType.FULL_TIME,
    "part": EmploymentType.PART_TIME,
    "contract": EmploymentType.CONTRACT,
    "freelance": EmploymentType.CONTRACT,
    "intern": EmploymentType.INTERNSHIP,
    "temp": EmploymentType.TEMPORARY,
}


def employment_type(text: str | None) -> str:
    text = (text or "").lower()
    for needle, value in _EMPLOYMENT.items():
        if needle in text:
            return value
    return EmploymentType.UNKNOWN


def to_decimal(value) -> Decimal | None:
    """'78000' / 78000 / '0' / None → Decimal or None (zero and junk become None)."""
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return number if number > 0 else None


def to_datetime(value) -> datetime | None:
    """ISO strings (naive → UTC) or unix epoch seconds → aware datetime."""
    if value in (None, ""):
        return None
    if isinstance(value, int | float) or (isinstance(value, str) and value.isdigit()):
        return datetime.fromtimestamp(int(value), tz=UTC)
    parsed = parse_datetime(str(value))
    if parsed is None:
        return None
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed, UTC)


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return []
