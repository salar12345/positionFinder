"""Total years of experience from date ranges (overlaps merged) or "N years" phrases."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_MONTH_WORD = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DATE = rf"(?:{_MONTH_WORD}\.?,?\s+(?:19|20)\d{{2}}|\d{{1,2}}[/.](?:19|20)\d{{2}}|(?:19|20)\d{{2}})"
_OPEN_END = r"(?:present|current|currently|now|today|ongoing|to date|date)"
RANGE_RE = re.compile(
    rf"(?P<start>{_DATE})\s*(?:-|to|until|till)\s*(?P<end>{_DATE}|{_OPEN_END})\b",
    re.IGNORECASE,
)
YEARS_PHRASE_RE = re.compile(
    r"(?:over|more than|almost|nearly)?\s*(?P<n>\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\b"
    r"(?:\s+of)?(?:\s+[\w-]+){0,3}?\s+experience",
    re.IGNORECASE,
)

MAX_YEARS = 50


@dataclass(frozen=True)
class Period:
    start: int  # month index: year * 12 + (month - 1), inclusive
    end: int  # exclusive
    text: str


def _parse_point(text: str) -> tuple[int, int | None]:
    """'Mar 2019' → (2019, 3); '03/2019' → (2019, 3); '2019' → (2019, None)."""
    text = text.strip().lower()
    year = int(re.search(r"(19|20)\d{2}", text).group(0))
    word = re.match(r"[a-z]{3}", text)
    if word and word.group(0) in _MONTHS:
        return year, _MONTHS[word.group(0)]
    numeric = re.match(r"(\d{1,2})[/.]", text)
    if numeric and 1 <= int(numeric.group(1)) <= 12:
        return year, int(numeric.group(1))
    return year, None


def find_periods(text: str, today: date | None = None) -> list[Period]:
    today = today or date.today()
    now = today.year * 12 + today.month  # exclusive end for "present"
    periods = []
    for m in RANGE_RE.finditer(text):
        sy, sm = _parse_point(m.group("start"))
        start = sy * 12 + (sm or 1) - 1
        end_text = m.group("end")
        if re.match(_OPEN_END, end_text, re.IGNORECASE):
            end = now
        else:
            ey, em = _parse_point(end_text)
            if em is not None:
                end = ey * 12 + em  # inclusive month → exclusive index
            elif ey == sy:
                end = ey * 12 + 12  # "2020 - 2020": count the whole year
            else:
                end = ey * 12  # "2018 - 2021": three years
        end = min(end, now)
        if start >= end or start >= now or (end - start) > MAX_YEARS * 12:
            continue
        periods.append(Period(start, end, m.group(0)))
    return periods


def merge_periods(periods: list[Period]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for p in sorted(periods, key=lambda p: p.start):
        if merged and p.start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], p.end)
        else:
            merged.append([p.start, p.end])
    return [tuple(m) for m in merged]


def years_from_periods(periods: list[Period]) -> float | None:
    if not periods:
        return None
    months = sum(end - start for start, end in merge_periods(periods))
    return round(months / 12, 1)


def years_from_phrases(text: str) -> float | None:
    values = [float(m.group("n")) for m in YEARS_PHRASE_RE.finditer(text)]
    values = [v for v in values if 0 < v <= MAX_YEARS]
    return max(values) if values else None
