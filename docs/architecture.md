# positionFinder — Architecture

Approved in [Step 1](steps/01-architecture.md). Update this file when the architecture changes.

## 1. Tech stack

| Concern | Choice | Why |
|---------|--------|-----|
| Language | Python 3.12 (Docker image) | Stable, good library support |
| Web framework | Django 5.2 (LTS) | Approved; LTS gives long support |
| REST API | Django REST Framework | Standard for Django APIs |
| Web UI | Django templates + **HTMX** + **Pico.css** | Simple server-rendered pages; HTMX makes live search status work without a JS framework |
| Database | PostgreSQL 16 (`pgvector` image; Step 6 chose pure-Python TF-IDF, so vectors stay reserved for later) | Robust, full-text search, vector similarity offline |
| Background jobs | Celery + Redis | Parallel source fetching, async search, scheduled crawling (Step 9) |
| Cache | Redis (Django cache) | Cache source responses |
| Config | `django-environ` + `.env` | 12-factor settings |
| Package manager | `pip` + `requirements/` files (pinned versions) | User preference; simple |
| Code quality | `ruff` (lint + format), `pre-commit` | One fast tool |
| Tests | `pytest` + `pytest-django` + `factory_boy` | Plain-function tests, fixtures |
| Runtime | Docker Compose for dev | One command brings up everything |

Everything runs **offline/locally**: no paid external services are needed to run the app (only the job-source APIs themselves).

## 2. High-level architecture

```
 Browser (Django templates + HTMX)        API clients
          │                                    │
          ▼                                    ▼
 ┌─────────────────────────────────────────────────────┐
 │                Django (web container)                │
 │  accounts │ resumes │ searches │ jobs │ matching     │
 │  web views (HTML)          DRF views (/api/v1/)      │
 └───────┬──────────────────────────┬──────────────────┘
         │ ORM                      │ enqueue tasks
         ▼                          ▼
   ┌───────────┐             ┌────────────┐
   │ PostgreSQL│◀────────────│   Redis    │ broker + cache
   └───────────┘   ORM       └─────┬──────┘
         ▲                         │
         │                  ┌──────▼───────┐       ┌───────────────┐
         └──────────────────│ Celery worker│──────▶│ Job source APIs│
                            │ Celery beat  │ HTTP  │ RemoteOK, ...  │
                            └──────────────┘       └───────────────┘
```

### Search flow (target, built in Steps 3–7)
1. User uploads a resume → stored, text extracted, profile parsed (worker task).
2. User reviews/edits the profile and clicks **Search** → `SearchRequest(status=pending)` is created.
3. An orchestrator task fans out one task per enabled source (Celery `group`).
4. Each source task fetches (with cache + rate limit) → normalizes → upserts `Job` rows (dedup by fingerprint).
5. When the source tasks finish (`chord` callback), the matching task scores the jobs and writes `SearchResult` rows.
6. The page polls the status via HTMX every 2 s and shows results as they arrive.

## 3. Django apps & responsibilities

| App | Responsibility | Built in step |
|-----|----------------|---------------|
| `accounts` | Custom `User` model (email login), signup/login/logout, API tokens | 1 (model + auth pages) |
| `core` | Base templates, health check, shared utils/mixins | 1 |
| `resumes` | Upload, text extraction, profile parsing | 3 |
| `sources` | `JobSource` interface, registry, adapters, HTTP client w/ rate limit | 4 |
| `jobs` | `Job` model, normalizer, dedup | 2, 5 |
| `matching` | Scoring & ranking | 6 |
| `searches` | `SearchRequest`/`SearchResult`, orchestration tasks, results UI/API | 2, 7 |
| `phd` | PhD finder: universities, group leaders and grants from OpenAlex, ranking, email drafts | 11 |

**Dependency rule:** `sources` doesn't know about users or searches; `matching` is pure functions (profile + job → score). Only `searches` wires everything together. This keeps the pieces testable on their own.

**Custom User model from day one.** Django makes it hard to swap the user model later, so `accounts.User` is created in this step even though it's small.

## 4. Repository layout

```
positionFinder/
├── requirements/
│   ├── base.txt              # runtime deps (pinned)
│   ├── dev.txt               # -r base.txt + pytest, ruff, pre-commit
│   └── prod.txt              # -r base.txt + gunicorn
├── pyproject.toml            # tool config only (ruff, pytest)
├── manage.py
├── Dockerfile
├── docker-compose.yml        # web, worker, beat, db (postgres+pgvector), redis
├── .env.example
├── .pre-commit-config.yaml
├── README.md                 # how to run
├── docs/
│   ├── PLAN.md
│   ├── architecture.md       # generated from this doc once approved
│   └── steps/
├── config/
│   ├── settings/
│   │   ├── base.py
│   │   ├── dev.py
│   │   ├── test.py
│   │   └── prod.py
│   ├── urls.py
│   ├── celery.py
│   ├── asgi.py / wsgi.py
├── apps/
│   ├── core/                 # templates/base.html, health view
│   ├── accounts/
│   ├── resumes/              # (empty app shells created now, filled later)
│   ├── sources/
│   ├── jobs/
│   ├── matching/
│   └── searches/
├── templates/                # project-level templates (base layout, nav)
├── static/
└── tests/
    ├── conftest.py
    └── ...                   # mirrors apps/
```

## 5. URLs (skeleton)

| URL | Purpose |
|-----|---------|
| `/` | Home: login prompt or dashboard placeholder |
| `/accounts/signup/`, `/accounts/login/`, `/accounts/logout/` | Auth pages |
| `/api/v1/` | DRF root (browsable API) |
| `/api/v1/auth/token/` | Get API token |
| `/health/` | Health check (DB + Redis) |
| `/admin/` | Django admin |

## 6. Cross-cutting decisions
- **Settings:** `DJANGO_SETTINGS_MODULE` selects `dev`/`test`/`prod`; secrets only from env.
- **Auth:** session auth for the web UI, token auth (DRF `TokenAuthentication`) for the API. Every query is scoped to `request.user` (multi-user isolation).
- **File storage:** resumes in `MEDIA_ROOT/resumes/<user_id>/` (local disk now, S3-compatible later via `django-storages`). Not publicly served.
- **Logging:** structured console logging; each Celery task logs `search_id` / `source`.
- **Time:** `USE_TZ=True`, UTC stored.
- **API versioning:** URL prefix `/api/v1/`.

## 7. Data model (ERD)

```mermaid
erDiagram
    User ||--o| Resume : "uploads (optional)"
    User ||--|| Profile : has
    Resume ||..|| Profile : "fills (merge rules)"
    User ||--o{ SearchRequest : runs
    Profile ||--o{ SearchRequest : "used by"
    SearchRequest ||--o{ SourceRun : "one per source"
    SearchRequest ||--o{ SearchResult : produces
    Source ||--o{ SourceRun : ""
    Source ||--o{ Job : provides
    Job ||--o{ SearchResult : "matched in"
    Job |o--o{ Job : "duplicate_of"
```

Details of every table: [Step 2 — Data model](steps/02-data-model.md). Key rules: jobs are shared; resumes/profiles/searches are private and read via `for_user()`; one profile and at most one (optional) resume per user; the resume only helps fill the profile (Step 3); duplicates link to a canonical job via `duplicate_of`.

## 8. Job sources & attribution rules
Jobs are **ingested** from each source on a schedule/on demand (respecting per-source intervals) and matched locally; user searches never call source APIs directly. Adapters live in `apps/sources/adapters/` behind the `JobSource` interface ([Step 4](steps/04-sources.md)).

Rules every screen that shows jobs must follow (source terms):
- Show **"via <source name>"** linking to the job's source URL (`Job.url`), as a normal followed link.
- Apply buttons use `Job.apply_url` **unchanged**.
- Don't use source logos; don't resubmit jobs to other boards, Google Jobs or LinkedIn (no `JobPosting` structured data).
- Treat expired jobs (`expires_at` in the past) as inactive.
- Remotive stays disabled while our app requires sign-up to see jobs.
- Enabled sources ([Step 8](steps/08-more-sources.md)): Remote OK, Himalayas, Jobicy (feeds) and Greenhouse, Lever, Ashby (company career pages; jobs missing from a company's complete list are marked inactive).
