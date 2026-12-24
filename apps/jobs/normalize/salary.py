"""Parse free-text salaries like '$75k - $95k', '$14 - $20/hour', '€3.5k–5k/month'."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
_CURRENCY_CODES = {"USD", "EUR", "GBP", "CAD", "AUD", "CHF", "INR", "SEK", "NOK", "DKK", "PLN"}
_NUMBER = r"(\d+(?:[.,]\d+)*)\s*([kKmM])?"
_RANGE = re.compile(rf"{_NUMBER}\s*(?:-|–|—|to)\s*[$€£₹]?\s*{_NUMBER}")
_SINGLE = re.compile(_NUMBER)


@dataclass
class Salary:
    min: Decimal | None
    max: Decimal | None
    currency: str
    period: str  # year | month | hour | ""


def _to_number(digits: str, suffix: str | None) -> Decimal:
    # "35,3k" (decimal comma) vs "120,000" (thousands separator)
    if re.fullmatch(r"\d+,\d{1,2}", digits) and suffix:
        digits = digits.replace(",", ".")
    else:
        digits = digits.replace(",", "")
    value = Decimal(digits)
    if suffix and suffix.lower() == "k":
        value *= 1000
    elif suffix and suffix.lower() == "m":
        value *= 1_000_000
    return value


def _currency(text: str) -> str:
    for symbol, code in _CURRENCY_SYMBOLS.items():
        if symbol in text:
            return code
    for code in _CURRENCY_CODES:
        if re.search(rf"\b{code}\b", text, re.IGNORECASE):
            return code
    return ""


def _period(text: str, top: Decimal) -> str:
    t = text.lower()
    if re.search(r"/\s*h(?:ou)?r|\bhourly\b|per hour|\bph\b", t):
        return "hour"
    if re.search(r"/\s*mo(?:nth)?\b|\bmonthly\b|per month", t):
        return "month"
    if re.search(r"/\s*y(?:ea)?r\b|\bannual|\byearly\b|per year|\bpa\b", t):
        return "year"
    if top >= 1000:
        return "year"
    return "hour" if top < 500 else ""


def parse_salary(text: str) -> Salary | None:
    if not text or not re.search(r"\d", text):
        return None
    if m := _RANGE.search(text):
        low = _to_number(m.group(1), m.group(2) or m.group(4))
        high = _to_number(m.group(3), m.group(4))
    elif m := _SINGLE.search(text):
        low = high = _to_number(m.group(1), m.group(2))
    else:
        return None
    if low > high:
        low, high = high, low
    if high <= 0:
        return None
    return Salary(low, high, _currency(text), _period(text, high))
