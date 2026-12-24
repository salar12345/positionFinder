# Step 4 — Job Source Framework & First Sources

**Status:** 🟡 Awaiting approval
**Depends on:** Step 3 (done)

This step builds a plug-in framework for job sources and connects the first sources. Jobs are fetched, mapped to our `Job` table, and stored. Cleaning, skill tagging and deduplication across sources come in Step 5, matching in Step 6, and the search UI in Step 7.

## 1. What I found when checking the MVP sources (2026-12-24)

| Source | What the API returns today | Terms that matter to us |
|--------|---------------------------|-------------------------|
| **RemoteOK** | Latest ~100 jobs in one call (no search); 66% are "US Only"; salary on 23%. | Link back to the Remote OK job URL (followed link, no `nofollow`) and name "Remote OK" as source on every screen; don't use their logo. |
| **Remotive** | **Only 12 jobs in total**, whatever parameters are sent; jobs are delayed 24 h. | Max ~4 calls/day. Also: *"Displaying our jobs in order to collect signups/email addresses to show a listing constitutes a breach of our terms."* **Our app requires an account to search, so this conflicts.** |

So the approved MVP pair would give about 110 jobs, mostly US-only, and Remotive carries a terms risk. I checked other free sources:

| Source | Volume | Terms (from their docs) |
|--------|--------|-------------------------|
| **Himalayas** | **~123,000 remote jobs**, paginated (cursor), with salary range, seniority, location restrictions, categories | Showing jobs in your own app allowed without asking. No key needed (free key optional, 60 req/min). Must show a visible link to himalayas.app + "sourced from Himalayas", use their `applicationLink` unchanged for Apply, remove expired jobs, and not pass jobs on to other boards/Google Jobs/LinkedIn. |
| **Jobicy** | Last 7 days of remote jobs (~50 per call) | Commercial use allowed explicitly; credit Jobicy; mark closed jobs unavailable. |
| Arbeitnow | 300 per page, EU-focused | "For commercial use… get in touch and propose a monthly fee." Better to leave for later. |

None of the three requires keys, and none forbids requiring a login.

### Recommendation
- **MVP sources: RemoteOK + Himalayas** (Himalayas replaces Remotive).
- **Remotive:** build the adapter (it's small) but keep it **disabled** in the `Source` table until/unless we're comfortable with its terms. You can switch it on in the admin.
- **Jobicy:** add in Step 8 with the other extra sources.

## 2. Key design choice: ingest feeds, match locally
None of these APIs can search by "skills from a CV" well (RemoteOK has no search at all). So instead of calling each site for every user search, we:
1. **Fetch** each source's recent jobs on a schedule or on demand (respecting its rate limits) and store them in `Job`.
2. **Search** (Step 7) reads our own database and ranks jobs locally (Step 6).
3. If a source's data is older than its freshness window when a search starts, the search triggers a refresh in the background.

This is faster for users, kinder to the sources (one fetch serves every user), and the only way to rank across sources consistently.

## 3. Architecture

```
          ┌──────────────── apps/sources ─────────────────┐
 Celery   │  registry ── key → adapter class               │
 task /   │     │                                          │
 command ─┼─▶ ingest_source("himalayas")                   │
          │     │ 1. rate-limit check (min interval, lock)  │
          │     │ 2. adapter.fetch(query) ──▶ HttpClient ───┼──▶ source API
          │     │       (pagination, caps)   retries,      │
          │     │                            timeouts, UA   │
          │     │ 3. adapter.map(raw) → JobData  (per item) │
          │     │ 4. upsert Job (source, external_id)       │
          │     │ 5. Source.last_success_at / last_error    │
          └─────┴──────────────────────────────────────────┘
```

### 3.1 Adapter interface
```python
class JobSource(ABC):
    key: str  # "remoteok"; matches Source.key
    name: str  # "Remote OK" (shown as attribution)
    attribution_url: str  # e.g. "https://remoteok.com"
    min_interval: timedelta  # politeness: don't fetch more often than this
    max_items: int  # safety cap per fetch

    def fetch(self, client: HttpClient, query: SourceQuery) -> Iterator[dict]: ...
    def map(self, item: dict) -> JobData: ...  # raises SkipItem for unusable items
```
- `SourceQuery`: optional hints (keywords, categories, since) for sources that support them; others ignore it.
- `JobData`: a plain dataclass with the `Job` fields (title, company, url, apply_url, location_raw, remote_type, employment_type, salary_min/max/currency/period when given as numbers, salary_text when given as text, tags, description_html, posted_at, expires_at, raw).
- **Registry**: adapters register with a decorator; `get_adapter(key)`. A check warns if a `Source` row has no adapter or vice versa.

### 3.2 HTTP client (shared)
- `requests.Session` with timeouts (10 s connect / 30 s read), automatic retries with backoff on network errors, 429 and 5xx, honoring `Retry-After`.
- Generic `User-Agent: positionFinder/0.1 (+contact URL from settings)`. No personal data is sent.
- Response size cap (20 MB) and JSON-only parsing.

### 3.3 Politeness & caching
| Source | Min interval between fetches | Per-fetch cap |
|--------|------------------------------|---------------|
| RemoteOK | 1 hour | 1 call (~100 jobs) |
| Himalayas | 2 hours (their browse cache is 2 h) | first **2,000 newest jobs** (pages of 20 → 100 calls, paced ≤ 1 req/s) |
| Remotive (disabled) | 6 hours (≤ 4/day per their notice) | 1 call |

- A Redis lock prevents two fetches of the same source running at once.
- `Source.last_fetch_at` (new field) is checked against `min_interval`; `--force` bypasses it for admins.
- Intervals and caps live in `Source.config` so they can be changed from the admin.

### 3.4 Storing jobs (upsert)
- Match on `(source, external_id)`: new → create (`first_seen_at`); existing → update changed fields and `last_seen_at`; reactivate if it was inactive.
- Bad items are skipped and counted (one broken job never fails a whole fetch). A whole-source failure sets `Source.last_error` and never affects other sources.
- Result: `IngestResult(fetched, created, updated, skipped, duration)` → logged, and later used by `SourceRun` (Step 7).
- **Expiry:** Himalayas gives `expiryDate`; we store `expires_at` and treat expired jobs as inactive. (Full cleanup task in Step 9.)

### 3.5 Field mapping (summary)
| Our field | RemoteOK | Himalayas | Remotive |
|-----------|----------|-----------|----------|
| external_id | `id` | `guid` | `id` |
| title | `position` | `title` | `title` |
| company_name | `company` | `companyName` | `company_name` |
| url (attribution link) | `url` | job page URL | `url` |
| apply_url | `apply_url` | `applicationLink` (unchanged) | `url` |
| location_raw | `location` | `locationRestrictions` | `candidate_required_location` |
| remote_type | remote | remote | remote |
| employment_type | – | `employmentType` | `job_type` |
| salary | `salary_min/max` if > 0 (USD/year) | `minSalary/maxSalary/currency` | text in `salary` → Step 5 parses |
| seniority hint | – | `seniority` (kept in raw for Step 5) | – |
| tags | `tags` | `categories` | `tags` |
| description | HTML → kept for Step 5 | HTML | HTML |
| posted_at | `date` | `pubDate` | `publication_date` (UTC) |

Small schema additions on `Job`: `apply_url`, `expires_at`, `salary_text`, `description_html` (raw; Step 5 turns it into plain `description`). On `Source`: `last_fetch_at`.

## 4. Attribution (required by the sources' terms)
- Every job keeps its source and the source's job URL. Wherever jobs are shown (Step 7), the UI displays **"via Remote OK / Himalayas"** linking to that URL (normal followed link), and Apply buttons use the source's apply link unchanged.
- No source logos are used.
- We never resubmit jobs to other boards, Google Jobs or LinkedIn (no `JobPosting` structured data on our pages).
- These rules are written into `docs/architecture.md` so later steps keep them.

## 5. How to run it
- Management command: `python manage.py fetch_jobs [--source himalayas] [--force] [--dry-run]` (`--dry-run` fetches and maps but doesn't save: handy to inspect live data).
- Celery task `fetch_source(key)` (used by searches in Step 7 and by the scheduler in Step 9).
- Admin: "Fetch now" action on Sources; jobs visible under Jobs.

## 6. Code layout
```
apps/sources/
  base.py          # JobSource, SourceQuery, JobData, SkipItem
  registry.py
  http.py          # HttpClient (session, retries, timeouts, size cap)
  ingest.py        # ingest_source(): lock, interval, fetch, map, upsert, bookkeeping
  tasks.py         # fetch_source
  adapters/remoteok.py  himalayas.py  remotive.py
  management/commands/fetch_jobs.py
```
New dependencies: `requests` (+ `responses` in dev to fake HTTP in tests).

## 7. Testing
- Each adapter is tested against **fictional fixture responses** that copy the real JSON shape (no live calls in tests, no copied third-party job text in the repo).
- Mapping edge cases: missing fields, zero salaries, odd dates, RemoteOK's legal-notice first element, Himalayas pagination and cap.
- HTTP client: retries on 429/5xx, gives up after N tries, timeouts, size cap.
- Ingest: create vs update vs reactivate, skipped bad items, interval respected / `--force`, lock prevents parallel runs, one failing source doesn't affect another.
- A manual **live check** (`fetch_jobs --dry-run`) against the real APIs, reported in the review.

### Acceptance criteria
- `fetch_jobs` stores RemoteOK and Himalayas jobs; running it again updates instead of duplicating.
- Rate-limit intervals are respected; a failing source is recorded and doesn't break others.
- Disabled sources (Remotive) are skipped.
- All tests pass without network access.

## 8. Open questions for you
1. **Sources:** OK to use **RemoteOK + Himalayas** for the MVP, and keep the Remotive adapter **disabled** because of its signup clause and 12-job feed? (Alternative: drop Remotive entirely.)
2. **Himalayas volume:** fetch the newest **2,000** jobs per run (about 100 calls, a couple of minutes), or a different number?
3. **Contact URL in the User-Agent:** polite API clients include a URL where the source can reach the operator. Do you have a project/company URL to use? If not, I'll leave it generic and you can set `SOURCES_CONTACT_URL` later.

## 9. Implementation notes
- **First real run:** Himalayas 2,000 jobs in 123 s (100 pages at 1 req/s), Remote OK 100 jobs in 1.5 s → 2,100 jobs, 727 with salary. A second run is skipped by the interval; a forced re-run updates instead of duplicating.
- **Relevance:** only ~27% of fetched jobs look like tech roles (Himalayas' newest-first feed covers every field). Matching (Step 6) will rank the rest low; Step 8 can additionally fetch tech categories/search from Himalayas to get more relevant jobs per request.
- **Description:** stored as received in `description_html`; plain-text `description` is derived in Step 5.
- `--dry-run` also works for disabled sources (handy to inspect Remotive) without saving anything.

---
**Approve this step** (or tell me what to change). After approval I'll implement it and stop for your review before Step 5.
