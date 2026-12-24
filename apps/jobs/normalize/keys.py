"""Normalized keys used for deduplication."""

import hashlib
import re

_LEGAL_SUFFIXES = re.compile(
    r"\b(?:inc|incorporated|llc|l\.l\.c|ltd|limited|gmbh|ag|sa|sas|sarl|bv|b\.v|nv|plc|"
    r"corp|corporation|co|company|pty|oy|ab|as|srl|spa|kg|group|holdings?|technologies|labs?)\b\.?",
    re.IGNORECASE,
)
_TITLE_NOISE = re.compile(
    r"\(.*?\)|\[.*?\]|\b(?:m/f/d|f/m/d|m/w/d|w/m/d|all genders|100%|fully|remote|hybrid|"
    r"full[- ]time|part[- ]time|contract|freelance|anywhere|worldwide)\b",
    re.IGNORECASE,
)
_ABBREVIATIONS = [
    (re.compile(r"\bsr\b\.?", re.I), "senior"),
    (re.compile(r"\bjr\b\.?", re.I), "junior"),
    (re.compile(r"\beng\b\.?", re.I), "engineer"),
    (re.compile(r"\bdev\b\.?", re.I), "developer"),
    (re.compile(r"\bmgr\b\.?", re.I), "manager"),
]


def _squash(text: str) -> str:
    return " ".join(re.sub(r"[^\w+#]+", " ", text.lower()).split())


def company_key(name: str) -> str:
    return _squash(_LEGAL_SUFFIXES.sub(" ", name or ""))[:200]


def title_key(title: str) -> str:
    text = _TITLE_NOISE.sub(" ", title or "")
    for pattern, replacement in _ABBREVIATIONS:
        text = pattern.sub(replacement, text)
    # "Senior Engineer - Payments" and "Senior Engineer, Payments" are the same.
    return _squash(text)


def fingerprint(company: str, title: str) -> str:
    return hashlib.sha256(f"{company_key(company)}|{title_key(title)}".encode()).hexdigest()
