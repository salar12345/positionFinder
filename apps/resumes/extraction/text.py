import re
import unicodedata

MAX_TEXT_CHARS = 50_000

_BULLETS = re.compile(r"^[ \t]*[•▪◦●■□►▶✓✔➢➤\-\*·]+[ \t]*", re.MULTILINE)
_DASHES = re.compile(r"[‐‑‒–—―−]")
_SPACES = re.compile(r"[ \t\f\v]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def normalize_text(raw: str) -> str:
    """Make extracted text predictable for the regex-based extractors."""
    text = unicodedata.normalize("NFKC", raw).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    text = _DASHES.sub("-", text)
    text = _BULLETS.sub("- ", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    text = _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
    return text[:MAX_TEXT_CHARS]
