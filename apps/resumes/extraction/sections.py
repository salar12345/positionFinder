"""Split resume text into sections by recognizing common headings."""

import re

HEADER = "header"

_HEADINGS = {
    "summary": [
        "summary", "profile", "professional summary", "career summary", "about", "about me",
        "objective", "career objective", "personal statement", "professional profile",
    ],
    "experience": [
        "experience", "work experience", "professional experience", "employment",
        "employment history", "work history", "career history", "relevant experience",
        "professional background", "experience history",
    ],
    "education": [
        "education", "academic background", "qualifications", "education and training",
        "academic qualifications",
    ],
    "skills": [
        "skills", "technical skills", "core skills", "key skills", "core competencies",
        "competencies", "technologies", "tech stack", "skills and tools", "tools",
        "technical expertise", "expertise", "skills and technologies", "technical proficiencies",
    ],
    "projects": ["projects", "personal projects", "side projects", "key projects"],
    "certifications": ["certifications", "certificates", "licenses", "courses", "training"],
    "languages": ["languages", "spoken languages"],
    "other": [
        "interests", "hobbies", "awards", "honors", "publications", "volunteering",
        "volunteer experience", "references", "achievements",
    ],
}  # fmt: skip
_LOOKUP = {h: section for section, headings in _HEADINGS.items() for h in headings}
_DECORATION = re.compile(r"^[\W_]+|[\W_]+$")


def _heading_key(text: str) -> str:
    text = text.lower().replace("&", " and ")
    text = _DECORATION.sub("", text)
    return " ".join(text.split())


def match_heading(line: str) -> tuple[str, str] | None:
    """Return (section, inline_content) if `line` is a section heading.

    Handles "EXPERIENCE", "Work Experience:", and "Skills: Python, Django" (inline content).
    """
    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    head, sep, rest = stripped.partition(":")
    key = _heading_key(head)
    if len(key.split()) > 4:
        return None
    section = _LOOKUP.get(key)
    if section is None:
        return None
    return section, rest.strip() if sep else ""


def split_sections(text: str) -> dict[str, str]:
    """Map section name → its text. Text before the first heading is the "header"."""
    sections: dict[str, list[str]] = {HEADER: []}
    current = HEADER
    for line in text.splitlines():
        heading = match_heading(line)
        if heading:
            current, inline = heading
            sections.setdefault(current, [])
            if inline:
                sections[current].append(inline)
            continue
        sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}
