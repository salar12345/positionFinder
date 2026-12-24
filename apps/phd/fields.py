"""Research fields the PhD finder supports, mapped to OpenAlex topic ids."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    level: str  # "field" or "subfield" in OpenAlex's topic hierarchy
    openalex_id: str
    keywords: str  # for pre-filled "find openings" searches

    def works_filter(self) -> str:
        return f"primary_topic.{self.level}.id:{self.openalex_id}"

    def awards_filter(self) -> str:
        return f"topics.{self.level}.id:{self.openalex_id}"


FIELDS: dict[str, Field] = {
    f.key: f
    for f in [
        Field(
            "chemical_engineering", "Chemical Engineering", "field", "15", "chemical engineering"
        ),
        Field("ai", "Artificial Intelligence", "subfield", "1702", "artificial intelligence"),
        Field(
            "electrical_engineering",
            "Electrical & Electronic Engineering",
            "subfield",
            "2208",
            "electrical engineering",
        ),
    ]
}
FIELD_CHOICES = [(f.key, f.label) for f in FIELDS.values()]
