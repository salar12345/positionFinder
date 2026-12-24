# positionFinder

Describe what you do (type your skills, titles and a description, and/or upload your CV) and positionFinder searches remote job boards, international job boards and company career pages, then ranks the jobs by how well they match you.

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
| `worker` | Celery worker (auto-restarts on code changes via `watchfiles`) | — |
| `beat` | Celery scheduler | — |
| `db` | PostgreSQL 16 + pgvector | `localhost:5433` (`DB_HOST_PORT`) |
| `redis` | Broker + cache | `localhost:6380` (`REDIS_HOST_PORT`) |

Useful commands:

```bash
docker compose exec web python manage.py createsuperuser   # admin at /admin/
docker compose exec web python manage.py fetch_jobs        # fetch jobs from enabled sources (first run: ~5 min)
docker compose exec web python manage.py fetch_jobs --source himalayas --dry-run --max-items 20
docker compose exec web python manage.py normalize_jobs    # re-apply normalization rules (+ dedup)
docker compose exec web python manage.py match_profile you@example.com   # top matches for a profile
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

Tests run on **PostgreSQL** (pytest-django creates a throwaway `test_<db>` database); cache, Celery and file storage are in-memory, so Redis isn't needed for tests:

```bash
pytest     # needs DATABASE_URL pointing at a Postgres server
```

## URLs

| URL | Purpose |
|-----|---------|
| `/` | Home |
| `/accounts/signup/` · `/accounts/login/` | Sign up / log in (email + password) |
| `/profile/` | Your profile (type it in and/or upload a CV) |
| `/searches/` | Find jobs: start a search, see ranked results with score breakdown |
| `/phd/` | Find a PhD: universities and professors by field, country and province, plus email drafts |
| `/health/` | Health check (database + cache) |
| `/admin/` | Django admin |
| `/api/v1/` | REST API root (needs auth) |
| `POST /api/v1/auth/token/` | `{email, password}` → `{token}`; send as `Authorization: Token <token>` |
| `GET/PUT/PATCH /api/v1/profile/` | Your profile (works without a CV) |
| `GET/POST/DELETE /api/v1/resume/` | Optional CV: status, upload/replace (multipart `file`, `202`), delete |
| `GET/POST /api/v1/searches/` | List / start a search (`{remote_only, posted_within_days, sources, min_score}`) |
| `GET/DELETE /api/v1/searches/<id>/` | Status with per-source progress / delete |
| `GET /api/v1/searches/<id>/results/` | Ranked results (`?page=&q=&min_score=&remote_type=`) |
| `GET/POST /api/v1/phd/searches/`, `GET /api/v1/phd/searches/<id>/` | PhD searches with universities and ranked professors |
| `GET /api/v1/phd/searches/<id>/email-draft/<professor_id>/` | Personalised email draft (you send it yourself) |
| `GET/POST /api/v1/alerts/`, `GET/PATCH/DELETE /api/v1/alerts/<id>/` | Email alerts: saved filters, daily or weekly |

## Project layout

```
config/          Django project: settings (base/dev/test/prod), urls, celery
apps/core/       base layout, home, health check, shared skills/titles/locations (core/skills/)
apps/accounts/   custom User (email login), auth pages, API token
apps/resumes/    profile, optional CV upload & offline parsing (Step 3)
apps/sources/    job source framework + adapters: Remote OK, Himalayas, Jobicy, Greenhouse/Lever/Ashby company boards (Steps 4, 8)
apps/jobs/       Job model, normalization (text, regions, salary, skills) + cross-source dedup (Steps 2, 5)
apps/matching/   scoring & ranking: skills, title, TF-IDF text, seniority + location filter (Step 6)
apps/phd/        PhD finder: universities + likely supervisors (OpenAlex), grants, email drafts (Step 11)
apps/searches/   search orchestration & results (Steps 2, 7)
templates/       project templates
tests/           pytest suite
requirements/    pinned pip requirements (base / dev / prod)
```

## Development

```bash
pre-commit install   # runs ruff lint + format on every commit
```

## Background jobs

`beat` runs these on a schedule (see `CELERY_BEAT_SCHEDULE`):
- every 30 min: fetch from all enabled sources (each source's own interval decides if it really fetches)
- daily 03:30: retire expired and long-unseen jobs, delete jobs unseen for 90 days
- hourly: send due email alerts (in dev the emails show up in `docker compose logs worker`)

## Production

```bash
cp .env.prod.example .env.prod        # fill in secrets, hosts, SMTP; never commit it
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod exec web python manage.py createsuperuser
docker compose -f docker-compose.prod.yml --env-file .env.prod exec web python manage.py fetch_jobs   # first fill
```

- Runs gunicorn (`web`), a `worker` for searches/alerts, an `ingest` worker for source fetches, `beat`, PostgreSQL and Redis.
- Put a TLS-terminating reverse proxy in front of port 8000 and keep `TRUST_X_FORWARDED_FOR=true` only in that setup.
- Uploaded CVs sit on the `media` volume and are never served publicly.
- Health check: `GET /health/`.
- Rate limits, queues and CI are described in [docs/steps/10-hardening-deployment.md](docs/steps/10-hardening-deployment.md).

## PhD finder

`/phd/` covers Chemical Engineering, AI and Electrical Engineering. It uses [OpenAlex](https://openalex.org) open research data.
- **Professors:** active group leaders (corresponding or last authors of recent papers) at universities in the chosen country and province, ranked against your profile, CV and interests.
- **Universities:** shown with their recently funded projects.
- **Email drafts:** each professor gets a draft for you to edit and send from your own mailbox. The service never emails professors itself.
- **No job-board ads:** PhD ads from job boards aren't listed, because EURAXESS, FindAPhD and similar sites don't allow automated access. Each university gets pre-filled search links instead.
- **API budget:** without a key, OpenAlex allows about 60 PhD searches a day per IP. For more, get a free key at https://openalex.org/settings/api and set `OPENALEX_API_KEY` in `.env`.
