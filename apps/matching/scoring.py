"""Pure scoring functions: one profile + one job → score and explanation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from apps.core.choices import RemoteType, Seniority
from apps.core.skills.geo import can_apply
from apps.core.skills.taxonomy import SENIORITY_WORDS

from .profile import MatchProfile

WEIGHTS = {"skills": 40, "title": 25, "text": 25, "seniority": 10}
TEXT_FULL_MARKS = 0.30  # a cosine this high already means a strong text match
MAX_MISSING = 10
UNPLACED_FACTOR = 0.9  # job location unknown but the candidate's is known: a little less sure
SKILLS_EXPECTED = 8  # job ads list many skills; covering 8 of them counts as full coverage

_LEVELS = [
    Seniority.INTERN,
    Seniority.JUNIOR,
    Seniority.MID,
    Seniority.SENIOR,
    Seniority.LEAD,
    Seniority.PRINCIPAL,
]
_LEVEL_SCORES = {0: 1.0, 1: 0.6, 2: 0.2}
_TITLE_FILLER = frozenset(
    "senior sr junior jr lead principal staff head chief mid level intermediate associate "
    "graduate entry trainee intern remote hybrid full time part contract i ii iii iv of and the "
    "a an for in at with to".split()
)
_WORD = re.compile(r"[a-z0-9+#.]+")


@dataclass
class Match:
    job: object
    score: float
    breakdown: dict = field(default_factory=dict)
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)


# --- components (each returns None when it can't be computed) ---------------------------


def skill_score(profile: MatchProfile, job_skills: list[str]) -> tuple[float | None, list, list]:
    """→ (score, matched, missing). Matched/missing keep the job's spelling and order."""
    if not job_skills or not profile.skills:
        return None, [], list(job_skills[:MAX_MISSING])
    matched = [s for s in job_skills if s.lower() in profile.skill_keys]
    missing = [s for s in job_skills if s.lower() not in profile.skill_keys][:MAX_MISSING]
    coverage = len(matched) / min(len(job_skills), SKILLS_EXPECTED)
    score = 0.6 * min(1.0, coverage) + 0.4 * min(1.0, len(matched) / 3)
    return score, matched, missing


def _title_words(title: str) -> set[str]:
    bare = SENIORITY_WORDS.sub("", title.lower())
    return {w.strip(".") for w in _WORD.findall(bare)} - _TITLE_FILLER - {""}


def title_score(
    profile: MatchProfile, job_title: str, job_canonical: str
) -> tuple[float | None, str]:
    """→ (score, best matching profile title)."""
    if not profile.titles:
        return None, ""
    canon = (job_canonical or "").lower()
    for t in profile.titles:
        if canon and t.lower() == canon:
            return 1.0, t
    job_words = _title_words(job_title) | _title_words(job_canonical or "")
    best, best_title = 0.0, ""
    for t in profile.titles:
        words = _title_words(t)
        if words and job_words:
            overlap = len(words & job_words) / len(words | job_words)
            if overlap > best:
                best, best_title = overlap, t
    return best, best_title


def seniority_score(profile_level: str, job_level: str) -> float:
    if profile_level not in _LEVELS or job_level not in _LEVELS:
        return 0.5
    gap = abs(_LEVELS.index(profile_level) - _LEVELS.index(job_level))
    return _LEVEL_SCORES.get(gap, 0.0)


def text_score(cosine: float | None) -> float | None:
    if cosine is None:
        return None
    return min(1.0, max(0.0, cosine) / TEXT_FULL_MARKS)


# --- filters ------------------------------------------------------------------------------


def eligibility(profile: MatchProfile, job) -> bool | None:
    return can_apply(profile.country, list(job.regions or []))


def remote_ok(profile: MatchProfile, job) -> bool:
    pref = profile.remote_preference
    if pref == "remote_only":
        return job.remote_type not in (RemoteType.HYBRID, RemoteType.ONSITE)
    if pref == "remote_or_hybrid":
        return job.remote_type != RemoteType.ONSITE
    return True


# --- total --------------------------------------------------------------------------------


def score_job(profile: MatchProfile, job, cosine: float | None) -> Match:
    """Combine the components. Components that can't be computed drop out of the average."""
    skills, matched, missing = skill_score(profile, list(job.skills or []))
    title, best_title = title_score(profile, job.title, job.title_canonical)
    text = text_score(cosine)
    seniority = seniority_score(profile.seniority, job.seniority)

    parts = {"skills": skills, "title": title, "text": text, "seniority": seniority}
    if skills is None and title is None and text is None:
        parts["seniority"] = None  # seniority alone says nothing about fit
    available = {k: v for k, v in parts.items() if v is not None}
    weight_sum = sum(WEIGHTS[k] for k in available)
    total = (
        100 * sum(WEIGHTS[k] * v for k, v in available.items()) / weight_sum if weight_sum else 0
    )
    eligible = eligibility(profile, job)
    unplaced = eligible is None and bool(profile.country) and not job.regions
    if unplaced:
        total *= UNPLACED_FACTOR

    def part(key, **extra):
        value = parts[key]
        return {
            "score": None if value is None else round(value, 3),
            "weight": WEIGHTS[key],
            **extra,
        }

    breakdown = {
        "total": round(total, 1),
        "skills": part("skills", matched=len(matched), job_skills=len(job.skills or [])),
        "title": part("title", best=best_title),
        "text": part("text", cosine=None if cosine is None else round(cosine, 3)),
        "seniority": part("seniority", job=job.seniority, profile=profile.seniority),
        "location": {
            "eligible": eligible,
            "job_places": list(job.regions or []),
            "profile_country": profile.country,
            "unplaced_factor": UNPLACED_FACTOR if unplaced else None,
        },
    }
    return Match(job, round(total, 1), breakdown, matched, missing)
