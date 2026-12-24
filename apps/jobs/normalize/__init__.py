"""Normalize a Job in place: plain-text description, canonical title, seniority, skills,
location regions, parsed salary text, and dedup keys. Bump NORMALIZER_VERSION when the
rules change so `normalize_jobs` re-processes older rows."""

from __future__ import annotations

from apps.core.choices import RemoteType, Seniority
from apps.core.skills.geo import WORLDWIDE, parse_job_location, says_worldwide
from apps.core.skills.seniority import seniority_from_title
from apps.core.skills.taxonomy import SENIORITY_WORDS, find_skills, find_titles, normalize_title

from .html import html_to_text
from .keys import company_key, fingerprint
from .salary import parse_salary

NORMALIZER_VERSION = 2  # 2: office jobs with unknown places, US states, '(US)'
MAX_SKILLS = 40

NORMALIZED_FIELDS = [
    "description", "title_canonical", "seniority", "skills", "regions", "country", "city",
    "salary_min", "salary_max", "salary_currency", "salary_period", "company_key",
    "fingerprint", "normalized_version",
]  # fmt: skip

# Source hints (Himalayas `seniority`) → our levels.
_SOURCE_SENIORITY = {
    "entry": Seniority.JUNIOR,
    "junior": Seniority.JUNIOR,
    "intern": Seniority.INTERN,
    "mid": Seniority.MID,
    "senior": Seniority.SENIOR,
    "lead": Seniority.LEAD,
    "manager": Seniority.LEAD,
    "director": Seniority.PRINCIPAL,
    "executive": Seniority.PRINCIPAL,
    "principal": Seniority.PRINCIPAL,
    "staff": Seniority.PRINCIPAL,
}


def canonical_title(title: str) -> str:
    known = find_titles(title)
    if known:
        return known[0]
    return normalize_title(SENIORITY_WORDS.sub("", title).strip(" -,|"))[:100]


def job_seniority(title: str, raw: dict) -> str:
    level = seniority_from_title(title)
    if level:
        return level
    hints = raw.get("seniority") if isinstance(raw, dict) else None
    for hint in hints if isinstance(hints, list) else [hints] if hints else []:
        for needle, value in _SOURCE_SENIORITY.items():
            if needle in str(hint).lower():
                return value
    return Seniority.UNKNOWN


def job_skills(title: str, tags: list[str], description: str) -> list[str]:
    tag_text = "\n".join(str(t).replace("-", " ") for t in tags or [])
    trusted = find_skills(tag_text, trusted=True)
    rest = [s for s in find_skills(f"{title}\n{description}") if s not in trusted]
    return (trusted + rest)[:MAX_SKILLS]


def normalize_job(job) -> None:
    """Fill the derived fields of a Job instance (doesn't save)."""
    job.description = html_to_text(job.description_html) or job.description
    job.title_canonical = canonical_title(job.title)
    job.seniority = job_seniority(job.title, job.raw)
    job.skills = job_skills(job.title, job.tags, job.description)

    places, country, city = parse_job_location(job.location_raw)
    if (
        places == [WORLDWIDE]
        and job.remote_type in (RemoteType.HYBRID, RemoteType.ONSITE)
        and not says_worldwide(job.location_raw)
    ):
        places = []  # an office we can't place ("Hybrid", "In-Office"): unknown, not worldwide
    job.regions, job.country, job.city = places, country[:100], city[:100]

    if job.salary_min is None and job.salary_max is None and job.salary_text:
        salary = parse_salary(job.salary_text)
        if salary:
            job.salary_min, job.salary_max = salary.min, salary.max
            job.salary_currency, job.salary_period = salary.currency, salary.period

    job.company_key = company_key(job.company_name)
    job.fingerprint = fingerprint(job.company_name, job.title)
    job.normalized_version = NORMALIZER_VERSION
