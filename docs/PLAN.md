# positionFinder — Plan & Structure

## Context
`positionFinder` is an empty repo (no commits). Goal: a service where a user uploads a **resume/CV**, the system extracts their profile (skills, titles, seniority, location prefs), searches **international, remote, and company-career job sources**, normalizes + deduplicates results, and returns jobs **ranked by match** to the resume.

Decisions so far:
- Input: Resume / CV (PDF, DOCX)
- Sources: international boards, remote-job boards, company career pages
- Stack: **Python + Django** (Django REST Framework for API)
- Language: **English only**

**Workflow rule (from user):** the work is split into steps. Before each step's design/implementation starts, I present that step's detailed design and **wait for user approval**. No step starts without explicit approval.

---

## Project structure (proposed)

```
positionFinder/
├── manage.py
├── pyproject.toml / requirements.txt
├── docker-compose.yml          # postgres, redis, celery worker/beat
├── .env.example
├── docs/
│   ├── architecture.md
│   └── steps/                  # one approved design doc per step
├── config/                     # Django project (settings, urls, celery)
│   ├── settings/{base,dev,prod}.py
│   ├── urls.py
│   └── celery.py
├── apps/
│   ├── accounts/               # users, auth (token/JWT)
│   ├── resumes/                # upload, text extraction, profile parsing
│   │   ├── parsers/            # pdf.py, docx.py
│   │   └── extraction/         # skills, titles, seniority, location
│   ├── sources/                # job source adapters (plugin pattern)
│   │   ├── base.py             # JobSource interface + RawJob
│   │   ├── registry.py
│   │   └── adapters/           # remoteok.py, remotive.py, wwr.py,
│   │                           # greenhouse.py, lever.py, adzuna.py, ...
│   ├── jobs/                   # normalized Job model, normalizer, dedup
│   ├── matching/               # scoring & ranking (keywords + embeddings)
│   └── searches/               # search requests, results, orchestration tasks
└── tests/                      # mirrors apps/, with fixtures of source responses
```

Core domain models (sketch): `User`, `Resume` (file, raw_text, parsed profile JSON), `Job` (title, company, location, remote, salary, skills, description, url, source, posted_at, fingerprint), `SearchRequest` (resume, filters, status), `SearchResult` (search, job, score, score breakdown).

---

## Steps (each requires approval before design → implementation)

| # | Step | Output | Approval gate |
|---|------|--------|---------------|
| 0 ✅ | **Requirements & scope** | Final list of sources (with API/ToS check), MVP features, non-goals | ✅ approve scope |
| 1 ✅ | **Architecture & project skeleton** | `docs/architecture.md`, Django project, settings split, Docker (Postgres, Redis), Celery, lint/test tooling | ✅ approve architecture doc before scaffolding |
| 2 ✅ | **Data model** | Models + migrations for Resume, Job, SearchRequest, SearchResult | ✅ approve schema/ERD |
| 3 ✅ | **Profile input & resume parsing** | Upload API, PDF/DOCX text extraction, profile extraction (skills taxonomy, titles, years of exp, location) | ✅ approve parsing approach (rule-based vs. LLM) |
| 4 ✅ | **Source adapter framework + first sources (Remote OK, Himalayas)** | `JobSource` interface, registry, rate limiting/retries, adapters for 2 public-API sources (e.g. RemoteOK, Remotive) | ✅ approve interface + source picks |
| 5 ✅ | **Normalization & deduplication** | Common Job mapping, skill tagging, fingerprint + fuzzy dedup | ✅ approve dedup rules |
| 6 ✅ | **Matching & ranking** | Hybrid score: skill overlap + title/seniority match + TF-IDF text similarity (offline); explainable score breakdown | ✅ approve scoring formula/model choice |
| 7 ✅ | **Search orchestration & API** | Celery task per search (fetch empty sources, background refresh of stale ones), async search status, results endpoint with filters/pagination | ✅ approve API contract |
| 8 ✅ | **More sources** | Jobicy + Greenhouse/Lever/Ashby company boards (starter list of 26 companies); Adzuna/JSearch need keys (later) | ✅ approve each new source |
| 9 ✅ | **Background crawling, caching, alerts** | Celery beat: fetch every 30 min (per-source intervals), daily cleanup, hourly daily/weekly email alerts | ✅ approve |
| 10 ✅ | **Hardening & deployment** | Auth, throttling, monitoring/logging, Docker prod config, CI | ✅ approve |
| 11 ✅ | **PhD finder** | Chemical/AI/Electrical Engineering: universities and likely supervisors by country + province (OpenAlex), funded projects, personalised email drafts | built without review stop |

For each step, the cycle is:
1. I write `docs/steps/NN-<name>.md` (design: goals, models/interfaces, decisions, open questions).
2. **You review & approve** (or request changes).
3. I implement + tests.
4. Demo/verify, you sign off, then the next step begins.

Note on sources: LinkedIn/Indeed/Glassdoor forbid scraping; they will be included only via official/partner APIs or aggregators (e.g. Adzuna, JSearch) — confirmed in Step 0.

---

## Verification (per step & end-to-end)
- Each step ships with pytest tests (adapters tested against recorded fixture responses, no live calls in CI).
- `docker compose up` brings up web, worker, Postgres, Redis.
- End-to-end: upload a sample CV via API → poll search status → receive ranked jobs with score breakdown from ≥2 sources, no duplicates.

## Immediate next action after this plan is approved
Start **Step 0**: write `docs/steps/00-requirements.md` with the proposed source list and MVP scope, then stop for your approval. No code.
