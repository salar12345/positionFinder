"""Find job titles: known titles from titles.yaml, plus a pattern for unlisted ones."""

from __future__ import annotations

import re

from apps.core.skills.taxonomy import SENIORITY_WORDS, find_titles, normalize_title

from .sections import HEADER

_TITLE_PATTERN = re.compile(
    r"\b((?:[A-Z][\w+#./-]*\s+){1,3}"
    r"(?:Engineer|Developer|Architect|Scientist|Analyst|Manager|Designer|Administrator|"
    r"Consultant|Programmer|Researcher))\b"
)
MAX_TITLES = 3


def _candidate_lines(sections: dict[str, str]) -> list[str]:
    header = sections.get(HEADER, "").splitlines()[:6]
    summary = sections.get("summary", "")[:300].splitlines()
    experience = [
        line for line in sections.get("experience", "").splitlines() if len(line.split()) <= 14
    ]
    return header + summary + experience


def find_resume_titles(sections: dict[str, str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ([(canonical_title, line)] most recent first, at most 3, every_title_line).

    `every_title_line` keeps lines whose title was a duplicate, because the seniority word
    is often only on one of them ("Frontend Developer" headline vs "Junior Frontend Developer").
    """
    found: list[tuple[str, str]] = []
    title_lines: list[str] = []
    for line in _candidate_lines(sections):
        titles = find_titles(line)
        if not titles:
            m = _TITLE_PATTERN.search(line)
            if m and SENIORITY_WORDS.sub("", m.group(1)).count(" ") >= 1:
                titles = [normalize_title(m.group(1))]
        if titles:
            title_lines.append(line.strip())
        for title in titles:
            if title not in [t for t, _ in found] and len(found) < MAX_TITLES:
                found.append((title, line.strip()))
    return found, title_lines
