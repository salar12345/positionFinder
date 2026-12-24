# positionFinder

Upload your resume and positionFinder searches remote job boards, international job boards and company career pages, then ranks the jobs by how well they match you.

- Plan and step-by-step progress: [`docs/PLAN.md`](docs/PLAN.md)
- Architecture: [`docs/architecture.md`](docs/architecture.md)
- Step design docs: [`docs/steps/`](docs/steps/)

**Stack:** Python 3.12 · Django 5.2 · Django REST Framework · PostgreSQL 16 (pgvector) · Celery + Redis · Django templates + HTMX + Pico.css

## Run with Docker (recommended)

```bash
cp .env.example .env
docker compose up --build
```

| Service | What it is | Host address |
|---------|-----------|--------------|
| `web` | Django dev server (runs migrations on start) | http://localhost:8000 |
| `worker` | Celery worker | — |
| `beat` | Celery scheduler | — |
| `db` | PostgreSQL 16 + pgvector | `localhost:5433` (`DB_HOST_PORT`) |
| `redis` | Broker + cache | `localhost:6380` (`REDIS_HOST_PORT`) |

Useful commands:

```bash
docker compose exec web python manage.py createsuperuser   # admin at /admin/
docker compose exec web python -m pytest                   # tests
docker compose exec web ruff check . && docker compose exec web ruff format --check .
docker compose down                                        # stop (add -v to drop the DB volume)
```

## Run without Docker

You need Python 3.11+, PostgreSQL and Redis running locally.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.txt
cp .env.example .env   # then point DATABASE_URL / REDIS_CACHE_URL / CELERY_* at localhost
python manage.py migrate
python manage.py runserver
celery -A config worker -l info      # in a second terminal
```

Tests don't need Postgres or Redis (they use SQLite and in-memory backends):

```bash
pytest
```

## URLs

| URL | Purpose |
|-----|---------|
| `/` | Home |
| `/accounts/signup/` · `/accounts/login/` | Sign up / log in (email + password) |
| `/health/` | Health check (database + cache) |
| `/admin/` | Django admin |
| `/api/v1/` | REST API root (needs auth) |
| `POST /api/v1/auth/token/` | `{email, password}` → `{token}`; send as `Authorization: Token <token>` |

## Project layout

```
config/          Django project: settings (base/dev/test/prod), urls, celery
apps/core/       base layout, home, health check
apps/accounts/   custom User (email login), auth pages, API token
apps/resumes/    resume upload & parsing        (Step 3)
apps/sources/    job source adapters            (Step 4)
apps/jobs/       Job model, normalize, dedup    (Steps 2, 5)
apps/matching/   scoring & ranking              (Step 6)
apps/searches/   search orchestration & results (Steps 2, 7)
templates/       project templates
tests/           pytest suite
requirements/    pinned pip requirements (base / dev / prod)
```

## Development

```bash
pre-commit install   # runs ruff lint + format on every commit
```
