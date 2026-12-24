"""Find the candidate's location in the resume header with simple rules and offline lists."""

from __future__ import annotations

import re
from functools import cache

from apps.core.skills.taxonomy import location_data

_NOISE = re.compile(
    r"(?:https?://|www\.)\S+|\S+@\S+\.\S+|\+?\d[\d ()./-]{6,}\d",  # urls, emails, phone numbers
    re.IGNORECASE,
)
_LABEL = re.compile(r"\b(?:location|address|based in|lives in)\s*[:\-]?\s*(?P<value>.+)", re.I)
_CITY_STATE = re.compile(
    r"\b(?P<city>[A-Z][a-zA-Z.'-]+(?:\s[A-Z][a-zA-Z.'-]+){0,2}),\s*(?P<st>[A-Z]{2})\b"
)


@cache
def _city_regex() -> re.Pattern:
    names = sorted(location_data()["cities"], key=len, reverse=True)
    return re.compile(r"(?<![\w])(" + "|".join(re.escape(n) for n in names) + r")(?![\w])")


@cache
def _country_aliases() -> dict[str, str]:
    out = {}
    for c in location_data()["countries"]:
        for alias in [c["name"], *c.get("aliases", [])]:
            out[alias.lower()] = c["name"]
    return out


@cache
def _country_regex() -> re.Pattern:
    # Short aliases (US, UK, UAE) must be uppercase in the text; full names any case.
    aliases = sorted(_country_aliases(), key=len, reverse=True)
    long_ = [re.escape(a) for a in aliases if len(a) > 3]
    short = [re.escape(a.upper()) for a in aliases if len(a) <= 3]
    return re.compile(
        r"(?<![\w])(?:(?i:" + "|".join(long_) + r")|" + "|".join(short) + r")(?![\w])"
    )


def _country_in(text: str) -> str | None:
    m = _country_regex().search(text)
    return _country_aliases()[m.group(0).lower()] if m else None


def find_location(header: str) -> tuple[str, str] | None:
    """Return (location, evidence_line) or None. Looks at the first lines only."""
    lines = [_NOISE.sub(" ", line) for line in header.splitlines()[:12]]
    labelled = [m.group("value") for line in lines if (m := _LABEL.search(line))]
    states = location_data()["us_states"]

    candidates = [(line, True) for line in labelled] + [
        (line, i > 0) for i, line in enumerate(lines)
    ]
    for line, trusted in candidates:
        city = _city_regex().search(line)
        # The first line is usually the person's name ("Austin Lee"): only accept a city
        # there when it is clearly a place ("Austin, TX", "Berlin, Germany").
        if city and (trusted or line[city.end() :].lstrip().startswith(",")):
            country = _country_in(line) or location_data()["cities"][city.group(1)]
            return f"{city.group(1)}, {country}", line.strip()
        cs = _CITY_STATE.search(line)
        if cs and cs.group("st") in states:
            return f"{cs.group('city')}, {cs.group('st')}, United States", line.strip()
    for line in labelled + lines:
        country = _country_in(line)
        if country:
            return country, line.strip()
    return None
