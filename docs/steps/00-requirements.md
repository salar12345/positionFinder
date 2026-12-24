# Step 0 — Requirements & Scope

**Status:** ✅ Approved (2026-12-24)

## 1. Problem statement
A user uploads their resume (PDF/DOCX). positionFinder extracts a candidate profile, searches several job sources, and returns a deduplicated list of open positions ranked by how well each matches the resume, with an explanation of the score.

## 2. Users & use cases
| ID | Use case |
|----|----------|
| UC1 | Upload a resume and see the extracted profile (skills, titles, years of experience, location) |
| UC2 | Correct/adjust the extracted profile (add/remove skills, set preferred location/remote) |
| UC3 | Start a job search from the profile and see ranked results |
| UC4 | Filter results (remote only, location, posted within N days, source, min score) |
| UC5 | Open the original job posting (link back to the source) |
| UC6 *(later)* | Save a search and get email alerts for new matching jobs |

## 3. Job sources (proposed)

Rule: **only official APIs, public feeds, or licensed aggregators** — no scraping of sites whose Terms of Service forbid it.

### MVP sources (Step 4)
| Source | Category | Access | Auth | Notes |
|--------|----------|--------|------|-------|
| RemoteOK | Remote board | Public JSON API | None | Must link back / credit source |
| Remotive | Remote board | Public JSON API | None | Rate-limited, so we cache and poll a few times a day |

### Later sources (Step 8)
| Source | Category | Access | Auth | Notes |
|--------|----------|--------|------|-------|
| WeWorkRemotely | Remote board | RSS feeds | None | Less structured, needs parsing |
| Arbeitnow | International board | Public JSON API | None | EU-heavy |
| Greenhouse | Company career pages | Public Job Board API (per company) | None | Needs a curated list of company board tokens |
| Lever | Company career pages | Public Postings API (per company) | None | Same: curated company list |
| Ashby | Company career pages | Public Job Board API (per company) | None | Same: curated company list |
| Adzuna | International aggregator | Official REST API | App ID + key (free tier) | Many countries |
| JSearch (RapidAPI) | Aggregator (Google for Jobs: includes LinkedIn/Indeed/Glassdoor listings) | REST API | API key (free tier, then paid) | How we cover the big boards legally |

### Excluded (direct access)
| Source | Reason |
|--------|--------|
| LinkedIn | No public job search API; scraping forbidden by ToS |
| Indeed | Public publisher API discontinued; scraping forbidden |
| Glassdoor | Public API closed |

→ These are covered indirectly through **JSearch / Adzuna** if approved.

## 4. Functional requirements (MVP)
- FR1: Upload a resume (PDF, DOCX; max 5 MB) via REST API.
- FR2: Extract text and a structured profile: skills, job titles, total years of experience, seniority, location.
- FR3: Let the user edit the extracted profile.
- FR4: Run a search across enabled sources asynchronously; report status (`pending → running → done/failed`), including per-source status.
- FR5: Normalize all jobs into one schema; remove duplicates across sources.
- FR6: Score each job against the profile (0–100) with a breakdown (skills, title, seniority, semantic similarity).
- FR7: Paginated, filterable results endpoint.
- FR8: Each result keeps the source name and original URL.

## 5. Non-functional requirements
- English only.
- A search returns its first results in < 30 s (partial results allowed while slow sources finish).
- Respect each source's rate limits; cache source responses (default TTL 6 h).
- One source failing must not fail the whole search.
- Resumes are personal data: stored privately, user can delete them (and their derived data).
- Tests use recorded fixtures — no live network calls in CI.

## 6. MVP scope vs. non-goals
**In MVP:** multi-user accounts, simple Django web UI + REST API (DRF), resume upload & parsing, 2 sources, normalization, dedup, ranking, async search.

**Not in MVP (later steps):** saved searches/alerts, more sources, periodic background crawling.

**Non-goals:** applying to jobs automatically, scraping ToS-restricted sites, non-English content, resume writing/editing advice.

## 7. Decisions (answers from review)
1. **Sources:** MVP = RemoteOK + Remotive. JSearch/Adzuna approved for later to cover LinkedIn/Indeed.
2. **Users:** multi-user with accounts.
3. **UI:** simple Django-template web UI in MVP (plus REST API).
4. **Profile extraction:** offline / rule-based (no paid LLM calls).
5. **Company career pages:** I will build a starter list of companies (Greenhouse/Lever/Ashby) in Step 8.
