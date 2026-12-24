import re

from apps.core.choices import Seniority

# Checked in order: the first rule that matches the title line wins.
_TITLE_RULES = [
    (Seniority.INTERN, r"\b(?:intern|internship|trainee|working student)\b"),
    (
        Seniority.PRINCIPAL,
        r"\b(?:principal|staff|distinguished|architect|head of|director|vp|cto)\b",
    ),
    # A bare "manager" is a role (Product Manager), not a level.
    (Seniority.LEAD, r"\b(?:lead|team lead|tech lead|engineering manager|people manager)\b"),
    (Seniority.SENIOR, r"\b(?:senior|sr\.?)(?=\s|$)"),
    (Seniority.JUNIOR, r"\b(?:junior|jr\.?|graduate|entry[- ]level|associate)(?=\s|$)"),
    (Seniority.MID, r"\b(?:mid[- ]level|intermediate)\b"),
]


def seniority_from_title(title_line: str) -> str | None:
    for level, pattern in _TITLE_RULES:
        if re.search(pattern, title_line, re.IGNORECASE):
            return level
    return None


def seniority_from_years(years: float | None) -> str:
    if years is None:
        return Seniority.UNKNOWN
    if years < 2:
        return Seniority.JUNIOR
    if years < 5:
        return Seniority.MID
    return Seniority.SENIOR
