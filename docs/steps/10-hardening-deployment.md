# Step 10 — Hardening & Deployment

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4.

## 1. Rate limits
| Where | Limit | Key |
|-------|-------|-----|
| Web login (POST) | 10 / min | IP |
| Web signup (POST) | 5 / hour | IP |
| Start a search (web POST, API POST) | 20 / hour | user |
| Upload a CV (web POST, API POST) | 20 / hour | user |
| Create an alert (web POST) | 20 / hour | user |
| API token (`POST /api/v1/auth/token/`) | 10 / min | IP |
| API overall | 300 / min per user, 30 / min anonymous | user / IP |

- **Web:** a small cache-based fixed-window limiter (`apps/core/ratelimit.py`). Over the limit it shows a friendly 429 page.
- **API:** DRF throttles. Scoped limits apply only to POSTs, so polling a search's status never counts against "start a search".
- **IP:** `REMOTE_ADDR`, or the first `X-Forwarded-For` hop when `TRUST_X_FORWARDED_FOR=true` (set it only behind your own reverse proxy).

## 2. Work queues
Source fetches (up to about 2 minutes each) run on their own Celery queue, **`ingest`**, so searches and alerts (default queue `celery`) never wait behind them. Workers fetch one task at a time (`prefetch_multiplier=1`).
- **Dev:** one worker consumes both queues.
- **Prod:** a `worker` (searches, alerts, cleanup) and an `ingest` worker.

## 3. Production stack (`docker-compose.prod.yml` + `.env.prod`)
- `web`: gunicorn (3 workers, access log to stdout). It runs migrations and collectstatic on start; whitenoise serves static files.
- `worker`, `ingest`, `beat` (schedule file on a volume), `db` (pgdata volume), `redis`.
- Uploaded CVs live on a `media` volume. They are **never served publicly**: only the owner can download theirs, through a login-protected view.
- The image is built with `REQUIREMENTS=requirements/prod.txt` (no test tools).
- Put a TLS-terminating reverse proxy (nginx, Caddy, a cloud load balancer) in front of port 8000.
- Settings:
  - `prod.py` requires `DJANGO_SECRET_KEY` and enables secure cookies, an SSL redirect and the proxy SSL header.
  - The HSTS duration is set by env.
  - Persistent DB connections with health checks.
  - The admin URL is configurable (`DJANGO_ADMIN_URL`).
- `/health/` checks DB + cache, for the proxy or orchestrator.

## 4. Front-end assets
Pico.css and htmx are loaded from the CDN with **Subresource Integrity** hashes and `crossorigin`, so a tampered CDN file is refused.

## 5. CI (`.github/workflows/ci.yml`)
On every push and PR, with a PostgreSQL service:
1. `ruff check`
2. `ruff format --check`
3. `makemigrations --check`
4. `manage.py check --deploy` with prod settings
5. `pytest`

## 6. Already in place from earlier steps
- Private data is scoped by the user on every query (`for_user`); other users' objects return 404.
- Upload validation: size, page and zip-bomb limits, scanned PDFs rejected.
- A generic User-Agent with no personal data.
- Source politeness intervals and locks.
- Secrets only in `.env`, which is gitignored.
