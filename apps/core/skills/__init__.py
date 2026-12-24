"""Shared skills/titles/locations vocabulary (resume parsing now, job tagging in Step 5)."""

from .taxonomy import (
    find_skills,
    find_titles,
    normalize_skill,
    normalize_skill_list,
    normalize_title,
    normalize_title_list,
)

__all__ = [
    "find_skills",
    "find_titles",
    "normalize_skill",
    "normalize_skill_list",
    "normalize_title",
    "normalize_title_list",
]
