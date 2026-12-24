"""Offline, template-based email drafts to a professor, built from the student's profile.

The service never sends these: the student copies the draft or opens it in their own email app.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from apps.matching.text import tokenize

from .fields import FIELDS

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _first_sentences(text: str, count: int = 2, limit: int = 450) -> str:
    sentences = [s.strip() for s in _SENTENCE.split((text or "").strip()) if s.strip()]
    out = " ".join(sentences[:count])
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "…"


def _interests_sentence(text: str) -> str:
    """A typed list ("CO2 capture, catalysis") becomes a sentence; prose is kept as is."""
    text = (text or "").strip()
    if not text:
        return ""
    if re.search(r"[.!?]\s", text + " ") and len(text.split()) > 12:
        return _first_sentences(text)
    items = [i.strip(" .") for i in re.split(r"[,;\n]+", text) if i.strip(" .")]
    return f"My research interests include {_join(items[:5])}." if items else ""


def _relevant_skills(skills: list[str], research_text: str, limit: int = 4) -> list[str]:
    research = set(tokenize(research_text))
    relevant = [s for s in skills if set(tokenize(s)) & research]
    return (relevant or skills)[:limit]


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def build_draft(search, row, to_email: str = "", sender_email: str = "") -> dict:
    prof = row.professor
    snap = search.profile_snapshot or {}
    name = search.student_name or "[Your name]"
    university = prof.university.name if prof.university else "your university"
    field_label = FIELDS[row.fields[0]].label if row.fields and row.fields[0] in FIELDS else ""
    topic = (row.matched_terms or prof.topics or [field_label or "your research"])[0]
    term = search.start_term or "the next intake"
    paper = (row.recent_works or [None])[0]
    research_text = " ".join([*prof.topics, *(w["title"] for w in row.recent_works)])
    skills = _relevant_skills(list(snap.get("skills") or []), research_text)

    who = f"My name is {name}"
    titles = snap.get("titles") or []
    if titles:
        article = "an" if titles[0][:1].lower() in "aeiou" else "a"
        who += f", and I am {article} {titles[0]}"
        years = snap.get("years_experience")
        if years:
            who += f" with {years:g} years of experience"
    who += "."

    hook = f"I have been following your work on {topic}"
    if paper and paper.get("title"):
        year = f" ({paper['year']})" if paper.get("year") else ""
        hook += f', and I read your recent paper "{paper["title"]}"{year} with great interest'
    hook += "."
    if skills:
        hook += (
            f" My background in {_join(skills)} relates closely to this research, "
            "and I would be glad to contribute to it."
        )

    paragraphs = [
        f"Dear Professor {prof.last_name},",
        f"{who} I am writing to ask whether you expect to have an opening for a PhD student "
        f"in your group at {university}, starting {term}.",
        hook,
    ]
    about = " ".join(
        p
        for p in (
            _first_sentences(snap.get("description", "")),
            _interests_sentence(search.interests),
        )
        if p
    )
    if about:
        paragraphs.append(about)
    paragraphs += [
        "I have attached my CV. I would be grateful for the chance to discuss possible PhD "
        "projects, or to hear whether you know of related openings.",
        "Thank you for your time and consideration.",
        "Kind regards,\n" + name + (f"\n{sender_email}" if sender_email else ""),
    ]
    subject = f"Prospective PhD student - {topic} ({term})"
    body = "\n\n".join(paragraphs)
    mailto = f"mailto:{quote(to_email)}?subject={quote(subject)}&body={quote(body)}"
    return {"to": to_email, "subject": subject, "body": body, "mailto": mailto}
