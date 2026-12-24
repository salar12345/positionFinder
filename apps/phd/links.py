"""Pre-filled links for finding open PhD positions (we can't list job-board ads directly)."""

from urllib.parse import quote_plus, urlparse

EURAXESS_SEARCH = "https://euraxess.ec.europa.eu/jobs/search"


def opening_links(university, field_keywords: list[str]) -> list[dict]:
    topic = " OR ".join(f'"{k}"' for k in field_keywords) or "engineering"
    links = []
    domain = urlparse(university.homepage_url or "").netloc.removeprefix("www.")
    if domain:
        query = f"PhD position ({topic}) site:{domain}"
        links.append(
            {
                "label": "PhD openings on the university site",
                "url": "https://www.google.com/search?q=" + quote_plus(query),
            }
        )
    if university.homepage_url:
        links.append({"label": "University homepage", "url": university.homepage_url})
    links.append({"label": "EURAXESS job search", "url": EURAXESS_SEARCH})
    return links


def find_email_links(professor) -> list[dict]:
    links = []
    if professor.orcid:
        links.append({"label": "ORCID profile", "url": professor.orcid})
    links.append({"label": "OpenAlex profile", "url": professor.openalex_url})
    uni = professor.university
    query = f'"{professor.name}" {uni.name if uni else ""} email'
    links.append(
        {"label": "Search the web", "url": "https://www.google.com/search?q=" + quote_plus(query)}
    )
    return links
