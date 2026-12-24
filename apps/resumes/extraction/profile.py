"""Run all extractors and return profile fields plus the evidence behind them."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from apps.core.choices import Seniority
from apps.core.skills.taxonomy import find_skills, find_titles

from .experience import find_periods, years_from_periods, years_from_phrases
from .location import find_location
from .sections import HEADER, split_sections
from .seniority import seniority_from_title, seniority_from_years
from .titles import find_resume_titles

MAX_SKILLS = 40


@dataclass
class Extraction:
    titles: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    years_experience: float | None = None
    seniority: str = Seniority.UNKNOWN
    location: str = ""
    evidence: dict = field(default_factory=dict)


def extract_from_resume(text: str, today: date | None = None) -> Extraction:
    sections = split_sections(text)

    # Skills: the Skills section is trusted (ambiguous names like "Go" allowed) and ranked first.
    skills_section = sections.get("skills", "")
    rest = "\n".join(body for name, body in sections.items() if name != "skills")
    trusted = find_skills(skills_section, trusted=True)
    skills = (trusted + [s for s in find_skills(rest) if s not in trusted])[:MAX_SKILLS]

    titles_found, title_lines = find_resume_titles(sections)
    titles = [t for t, _ in titles_found]

    if "experience" in sections:
        experience_text = sections["experience"]
    else:
        experience_text = "\n".join(b for n, b in sections.items() if n != "education")
    periods = find_periods(experience_text, today)
    years = years_from_periods(periods)
    years_source = "date_ranges" if years is not None else None
    if years is None:
        years = years_from_phrases(text)
        years_source = "phrase" if years is not None else None

    # Most recent title line that carries a seniority word wins.
    title_level = next((lvl for line in title_lines if (lvl := seniority_from_title(line))), None)
    seniority = title_level or seniority_from_years(years)

    header = sections.get(HEADER) or "\n".join(text.splitlines()[:12])
    location_hit = find_location(header)

    return Extraction(
        titles=titles,
        skills=skills,
        years_experience=years,
        seniority=seniority,
        location=location_hit[0] if location_hit else "",
        evidence={
            "sections": sorted(name for name, body in sections.items() if body),
            "skills": {"from_skills_section": trusted, "total": len(skills)},
            "titles": [{"title": t, "line": line} for t, line in titles_found],
            "years_experience": {
                "value": years,
                "source": years_source,
                "ranges": [p.text for p in periods],
            },
            "seniority": {
                "value": seniority,
                "source": "title" if title_level else ("years" if years is not None else None),
            },
            "location": {"value": location_hit[0], "line": location_hit[1]}
            if location_hit
            else None,
        },
    )


def extract_from_description(text: str) -> Extraction:
    """What we can tell from the user's free-text description (used for suggestions)."""
    years = years_from_phrases(text)
    return Extraction(
        titles=find_titles(text),
        skills=find_skills(text),
        years_experience=years,
        seniority=seniority_from_years(years) if years is not None else Seniority.UNKNOWN,
    )
