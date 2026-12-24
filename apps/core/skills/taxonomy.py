"""Load the YAML vocabularies and find skills / job titles in free text.

Everything here is offline and deterministic. Matchers are compiled once and cached.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

DATA_DIR = Path(__file__).resolve().parent

# Characters that may not touch an alias, so "c" doesn't match inside "c++" or "abc".
_BEFORE = r"(?<![\w+#.])"
_AFTER = r"(?![\w+#]|\.\w)"

_URL_OR_EMAIL = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+\.\S+", re.IGNORECASE)


@dataclass(frozen=True)
class PhraseMatch:
    name: str  # canonical name
    text: str  # text as written in the document
    start: int
    end: int
    ambiguous: bool


class PhraseMatcher:
    """Finds whole-word, case-insensitive occurrences of many aliases with one regex.

    Longer aliases are tried first, so "react native" wins over "react".
    """

    def __init__(self, entries: Iterable[tuple[str, str, bool]]):
        # entries: (alias, canonical_name, ambiguous)
        self._lookup: dict[str, tuple[str, bool]] = {}
        for alias, name, ambiguous in entries:
            key = alias.lower().strip()
            if key and key not in self._lookup:
                self._lookup[key] = (name, ambiguous)
        aliases = sorted(self._lookup, key=len, reverse=True)
        alternation = "|".join(_alias_pattern(a) for a in aliases)
        self._regex = re.compile(rf"{_BEFORE}(?:{alternation}){_AFTER}", re.IGNORECASE)

    def finditer(self, text: str) -> Iterable[PhraseMatch]:
        for m in self._regex.finditer(text):
            name, ambiguous = self._lookup[_squash(m.group(0).lower())]
            yield PhraseMatch(name, m.group(0), m.start(), m.end(), ambiguous)

    def lookup(self, text: str) -> str | None:
        """Exact alias → canonical name (used to normalize what users type)."""
        hit = self._lookup.get(_squash(text.lower().strip()))
        return hit[0] if hit else None


def _alias_pattern(alias: str) -> str:
    # Allow any whitespace run where the alias has a space ("machine   learning").
    return r"\s+".join(re.escape(part) for part in alias.split())


def _squash(text: str) -> str:
    return " ".join(text.split())


def _load_yaml(name: str):
    with open(DATA_DIR / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# --- Skills ---------------------------------------------------------------------------


@cache
def skill_entries() -> list[dict]:
    return _load_yaml("skills.yaml")


@cache
def skill_matcher() -> PhraseMatcher:
    entries = []
    for e in skill_entries():
        ambiguous = {a.lower() for a in e.get("ambiguous_aliases", [])}
        for alias in [e["name"], *e.get("aliases", [])]:
            entries.append((alias, e["name"], alias.lower() in ambiguous))
        for alias in ambiguous:
            entries.append((alias, e["name"], True))
    return PhraseMatcher(entries)


@cache
def skill_categories() -> dict[str, str]:
    return {e["name"]: e.get("category", "other") for e in skill_entries()}


def find_skills(text: str, *, trusted: bool = False) -> list[str]:
    """Return canonical skills found in `text`, most mentioned first.

    Ambiguous aliases ("Go", "R", "Swift"...) only count when `trusted` (e.g. a resume's
    Skills section) or when another, unambiguous skill appears on the same line. Outside
    trusted text they must also not be written all-lowercase ("let's go" is not Go).
    """
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    position = 0
    for line in _URL_OR_EMAIL.sub(" ", text).splitlines():
        matches = list(skill_matcher().finditer(line))
        solid = {m.name for m in matches if not m.ambiguous}
        for m in matches:
            if m.ambiguous and not _ambiguous_ok(m, line, solid, trusted):
                continue
            counts[m.name] = counts.get(m.name, 0) + 1
            first_seen.setdefault(m.name, position + m.start)
        position += len(line) + 1
    return sorted(counts, key=lambda n: (-counts[n], first_seen[n]))


def _ambiguous_ok(m: PhraseMatch, line: str, solid: set[str], trusted: bool) -> bool:
    if line[m.end : m.end + 1] == "-":  # "C-level", "Go-to-market"
        return False
    if trusted:
        return True
    if m.text.islower():
        return False
    return bool(solid - {m.name})


def normalize_skill(text: str) -> str:
    """Map what a user typed to the canonical skill name, or a cleaned lowercase string."""
    cleaned = _squash(text).strip(" ,;.").lower()
    return skill_matcher().lookup(cleaned) or cleaned


def normalize_skill_list(values: Iterable[str], limit: int = 100) -> list[str]:
    return _dedupe((normalize_skill(v) for v in values), limit, max_len=60)


# --- Titles ---------------------------------------------------------------------------

SENIORITY_WORDS = re.compile(
    r"^(?:(?:senior|sr\.?|junior|jr\.?|lead|principal|staff|head|chief|mid[- ]level|"
    r"intermediate|associate|graduate|entry[- ]level|trainee|intern)\s+)+",
    re.IGNORECASE,
)


@cache
def title_entries() -> list[dict]:
    return _load_yaml("titles.yaml")


@cache
def title_matcher() -> PhraseMatcher:
    entries = []
    for e in title_entries():
        for alias in [e["name"], *e.get("aliases", [])]:
            entries.append((alias, e["name"], False))
    return PhraseMatcher(entries)


def find_titles(text: str) -> list[str]:
    """Known job titles in `text`, in order of first appearance."""
    seen: list[str] = []
    for m in title_matcher().finditer(text):
        if m.name not in seen:
            seen.append(m.name)
    return seen


def normalize_title(text: str) -> str:
    cleaned = _squash(text).strip(" ,;.")
    bare = SENIORITY_WORDS.sub("", cleaned)
    return title_matcher().lookup(bare) or cleaned


def normalize_title_list(values: Iterable[str], limit: int = 10) -> list[str]:
    return _dedupe((normalize_title(v) for v in values), limit, max_len=100)


def _dedupe(values: Iterable[str], limit: int, max_len: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for v in values:
        v = v[:max_len]
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
        if len(out) >= limit:
            break
    return out


# --- Locations ------------------------------------------------------------------------


@cache
def location_data() -> dict:
    return _load_yaml("locations.yaml")
