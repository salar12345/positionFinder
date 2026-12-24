# Step 7 — Search Orchestration, API & Results UI

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4.
**Depends on:** Steps 3–6

The user clicks **Find jobs**. A background task makes sure each source has data, ranks the catalogue against the profile (Step 6), and stores the results. The page shows progress and then the ranked jobs.

## 1. Flow
1. `start_search(user, filters)` checks that the profile has at least one title, one skill, or a 30+ character description. It saves a `SearchRequest` with a **profile snapshot** (so old results stay explainable after profile edits) and one `SourceRun` per selected enabled source, then queues `run_search` after commit.
   - If the user already has a search pending or running from the last 5 minutes, that search is returned instead of creating a new one (no double clicks or floods).
   - Only the user's **20 most recent searches** are kept; older ones are deleted.
2. `run_search(search_id)` (Celery) handles each source run:
   - **The source has no jobs yet** (fresh install): fetch now, synchronously, so the search has data. `from_cache=False`, with fetched and new counts.
   - **The data is stale** (last success older than `SEARCH_STALE_AFTER_HOURS`, default 12): queue a background `fetch_source`. The search doesn't wait and uses what's stored (`from_cache=True`). Step 9's schedule keeps the catalogue fresh, so this is only a fallback. Politeness intervals and locks still apply.
   - **Fresh:** `from_cache=True`.
   - Failures are recorded on the run (`failed`, with the error) and never stop the search.
3. Rank with `rank_jobs(snapshot, filters)` and bulk-insert `SearchResult` rows (rank, score, breakdown, matched and missing skills). Final status: `done`; `partial` if some source failed; `failed` if an error stopped the search.
4. The page polls a small status fragment every 2 s via HTMX and reloads when the search finishes. A search still unfinished after 5 minutes shows "taking longer than expected" with a retry button.

## 2. Filters (`SearchRequest.filters`)
`remote_only` (bool), `posted_within_days` (1/7/30, or empty for any), `sources` (keys; empty means all enabled), `min_score` (default 20). Each search keeps at most 200 results.

Results can also be narrowed when viewing them (no new search): text in the title or company, a minimum score, and remote type.

## 3. Web pages (`/searches/`)
| URL | What |
|-----|------|
| `GET /searches/` | Your searches (status, result count, when) + new-search form with filters |
| `POST /searches/` | Start a search, then redirect to it. A "Find jobs" button on the profile page posts here too. |
| `GET /searches/<id>/` | Progress per source, then ranked results, 20 per page |
| `GET /searches/<id>/status/` | HTMX polling fragment |
| `POST /searches/<id>/delete/` | Delete a search |

Each result card shows:
- title, company, location, remote type, salary text, and when it was posted;
- a score badge with a short breakdown (skills x/y, title, text, seniority);
- matched skills, and "skills to add" (missing);
- **"via \<Source\>"**, linking to `Job.url` (attribution), and an **Apply** button using `apply_url`, or else `url`, unchanged.

No logos, and no JobPosting structured data (source terms, see architecture §8).

## 4. REST API (`/api/v1/`)
| Method & path | Body / query | Response |
|---------------|--------------|----------|
| `GET searches/` | page | Your searches (paginated) |
| `POST searches/` | `{remote_only, posted_within_days, sources, min_score}` | `201` and the search (`200` and the existing one if one is already running); `400` if the profile is too empty |
| `GET searches/<id>/` | | status, timestamps, filters, per-source runs, result count |
| `DELETE searches/<id>/` | | `204` |
| `GET searches/<id>/results/` | `page`, `min_score`, `q`, `remote_type` | Paginated results: score, breakdown, matched/missing skills, job (title, company, location, remote type, salary, posted_at, source name, url, apply_url) |

Other users' searches return `404`.

## 5. Code
- `apps/searches/services.py`: `start_search`, `execute_search`, `profile_ready`, `filter_results`
- `apps/searches/tasks.py`: `run_search`
- `apps/searches/forms.py`, `views.py`, `urls.py`, `api.py`, `serializers.py`
- `templates/searches/`: `list.html`, `detail.html`, `_status.html`, `_result.html`
