"""Offline geography helpers: job location text → regions/countries, and eligibility checks."""

from __future__ import annotations

import re
from functools import cache

from .taxonomy import location_data

WORLDWIDE = "Worldwide"
# "Remote (US)", "Remote - US: Select locations", "Massachusetts - Boston" split into parts.
_SPLIT = re.compile(r"\s*(?:[,;/|+():]|\s-\s|\bor\b|\band\b|&)\s*", re.IGNORECASE)
_SAYS_WORLDWIDE = re.compile(r"\b(?:worldwide|anywhere|global|globally|international)\b", re.I)
_NOISE = re.compile(
    r"\b(?:only|remote|based|preferred|timezones?|time zones?|hours|residents?|"
    r"citizens?|within|in|from|the|candidates?|must be|located|work)\b",
    re.IGNORECASE,
)


@cache
def _countries() -> dict[str, str]:
    out: dict[str, str] = {}
    for c in location_data()["countries"]:
        for alias in [c["name"], *c.get("aliases", [])]:
            out[alias.lower()] = c["name"]
    return out


@cache
def _regions() -> dict[str, str]:
    return {
        alias.lower(): r["name"]
        for r in location_data()["regions"]
        for alias in [r["name"], *r.get("aliases", [])]
    }


@cache
def region_members() -> dict[str, frozenset[str]]:
    return {r["name"]: frozenset(r["countries"]) for r in location_data()["regions"]}


@cache
def _us_state_names() -> frozenset[str]:
    return frozenset(name.lower() for name in location_data()["us_states"].values())


@cache
def _cities() -> dict[str, str]:
    return {name.lower(): country for name, country in location_data()["cities"].items()}


@cache
def _search_regex() -> re.Pattern:
    names = sorted(set(_countries()) | set(_regions()), key=len, reverse=True)
    names = [n for n in names if len(n) > 3]  # short codes only match as whole tokens
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(n) for n in names) + r")(?!\w)", re.I)


def _lookup(token: str) -> tuple[str | None, str | None, str | None]:
    """token → (region, country, city)."""
    key = token.lower().strip(" .-")
    if key in _regions():
        return _regions()[key], None, None
    if key in _countries():
        return None, _countries()[key], None
    if key in _cities():
        return None, _cities()[key], token.strip()
    if token.strip().upper() in location_data()["us_states"] or key in _us_state_names():
        return None, "United States", None
    return None, None, None


def parse_job_location(text: str) -> tuple[list[str], str, str]:
    """'US Only' → (['United States'], 'United States', '');
    'Germany, Netherlands' → (['Germany', 'Netherlands'], '', '');
    'Europe' → (['Europe'], '', ''); '' / 'Anywhere' → (['Worldwide'], '', '').
    Returns (regions_and_countries, country, city)."""
    places: list[str] = []
    cities: list[str] = []
    for raw in _SPLIT.split(text or ""):
        token = " ".join(_NOISE.sub(" ", raw).split())
        if not token:
            continue
        region, country, city = _lookup(token)
        if not (region or country):
            # Look inside longer phrases: "Anywhere in Europe", "USA timezones".
            found = [_lookup(m.group(1)) for m in _search_regex().finditer(token)]
            for r, c, _ in found:
                if r or c:
                    places.append(r or c)
            continue
        places.append(region or country)
        if city:
            cities.append(city)

    places = list(dict.fromkeys(places))  # dedupe, keep order
    if len(places) > 1 and WORLDWIDE in places:
        places.remove(WORLDWIDE)  # "Remote - Europe": the restriction wins
    if not places:
        places = [WORLDWIDE]
    countries = [p for p in places if p not in region_members()]
    country = countries[0] if len(countries) == 1 and len(places) == 1 else ""
    city = cities[0] if len(cities) == 1 and country else ""
    return places, country, city


def country_of(location: str) -> str | None:
    """Country named in a profile location like 'Berlin, Germany' or 'Austin, TX, United States'."""
    places, country, _ = parse_job_location(location)
    if country:
        return country
    countries = [p for p in places if p not in region_members()]
    return countries[-1] if countries else None


def says_worldwide(text: str) -> bool:
    return bool(_SAYS_WORLDWIDE.search(text or ""))


def can_apply(candidate_country: str | None, job_places: list[str]) -> bool | None:
    """True/False if we can tell, None if unknown (no candidate country, or a job whose
    location we couldn't place: empty `job_places`)."""
    if WORLDWIDE in job_places:
        return True
    if not candidate_country or not job_places:
        return None
    members = region_members()
    for place in job_places:
        if place == candidate_country or candidate_country in members.get(place, ()):
            return True
    return False
