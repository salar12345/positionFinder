"""The profile side of matching: a profile snapshot, normalized once per search."""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.core.choices import Seniority
from apps.core.skills.geo import country_of
from apps.core.skills.seniority import seniority_from_years
from apps.core.skills.taxonomy import (
    find_skills,
    find_titles,
    normalize_skill_list,
    normalize_title_list,
)


@dataclass(frozen=True)
class MatchProfile:
    titles: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    description: str = ""
    seniority: str = Seniority.UNKNOWN
    country: str | None = None
    remote_preference: str = "any"
    skill_keys: frozenset[str] = field(default=frozenset())

    @classmethod
    def from_snapshot(cls, snap: dict) -> MatchProfile:
        description = (snap.get("description") or "").strip()
        # Skills/titles the user wrote in their description count too ("I work with React...").
        skills = tuple(
            normalize_skill_list([*(snap.get("skills") or []), *find_skills(description)])
        )
        titles = normalize_title_list(snap.get("titles") or []) or find_titles(description)[:3]
        seniority = snap.get("seniority") or Seniority.UNKNOWN
        if seniority == Seniority.UNKNOWN:
            seniority = seniority_from_years(snap.get("years_experience"))
        location = (snap.get("location") or "").strip()
        return cls(
            titles=tuple(titles),
            skills=skills,
            description=description,
            seniority=seniority,
            country=country_of(location) if location else None,
            remote_preference=snap.get("remote_preference") or "any",
            skill_keys=frozenset(s.lower() for s in skills),
        )

    @property
    def text(self) -> str:
        """What the TF-IDF similarity compares with each job."""
        return "\n".join([" ".join(self.titles), " ".join(self.skills), self.description]).strip()

    @property
    def is_empty(self) -> bool:
        return not (self.titles or self.skills or self.description)
