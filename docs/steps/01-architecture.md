# Step 1 — Architecture & Project Skeleton

**Status:** ✅ Design approved · ✅ Implemented · ✅ Reviewed (2026-12-24)
**Depends on:** Step 0 (approved)

This step defines the architecture and the empty-but-running project skeleton. No business logic (resumes, sources, matching) is built here.

## 1. Tech stack

| Concern | Choice | Why |
|---------|--------|-----|
| Language | Python 3.12 | Stable, good library support |
| Web framework | Django 5.2 (LTS) | Approved; LTS gives long support |
| REST API | Django REST Framework | Standard for Django APIs |
| Web UI | Django templates + **HTMX** + **Pico.css** | Simple server-rendered pages; HTMX makes live search status work without a JS framework |
| Database | PostgreSQL 16 (+ `pgvector` extension, reserved for Step 6) | Robust, full-text search, vector similarity offline |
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

## 7. What gets implemented in Step 1 (after approval)
1. `requirements/` (pinned, installed with pip), `pyproject.toml` for ruff/pytest config, pre-commit.
2. Django project `config/` with split settings, Celery app.
3. Docker Compose: `web`, `worker`, `beat`, `db` (postgres 16 + pgvector), `redis`.
4. `accounts` app: custom `User` (email as username), signup/login/logout pages, admin.
5. `core` app: base template (Pico.css + HTMX), home page, `/health/`.
6. Empty app shells for `resumes`, `sources`, `jobs`, `matching`, `searches`.
7. DRF setup + token endpoint.
8. pytest setup + tests for health check, signup/login, user isolation basics.
9. `README.md` with run instructions; `docs/architecture.md`.

### Acceptance criteria
- `docker compose up` → app at `http://localhost:8000`, `/health/` returns OK for DB and Redis.
- A user can sign up, log in, log out; admin works.
- A Celery test task runs via the worker.
- `pytest` and `ruff check` pass.

## 8. Decisions (answers from review)
1. **Docker:** Docker Compose is the main dev setup.
2. **UI:** HTMX + Pico.css.
3. **Package manager:** plain `pip` with pinned `requirements/*.txt`.
4. **Login:** email + password only (no social login).

---
**Approve this step** (or tell me what to change). After approval I'll build the skeleton described in section 7, then stop for your review before Step 2.
