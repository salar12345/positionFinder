# Step 2 — Data Model

**Status:** ✅ Design approved · ✅ Implemented · ✅ Reviewed (2026-12-24)
**Depends on:** Step 1 (done)

> **Revised in Step 3:** the resume became optional. `Profile` now belongs to the user (`Profile.user`), gains a `description` field, and deleting a resume no longer deletes the profile or searches. See [Step 3 §1](03-resume-parsing.md).

This step defines the database tables for the whole MVP. It adds models, migrations, admin pages and tests only, with no parsing, fetching or matching logic (those are Steps 3–7).

## 1. Key ideas
- **Jobs are shared, user data is private.** A job fetched once from RemoteOK is stored once and reused for every user's search. Resumes, profiles, searches and results always belong to one user and are only queried through that user.
- **Resume ≠ Profile.** The `Resume` is the uploaded file and its extracted text. The `Profile` is the structured, **user-editable** search input (skills, titles, seniority…) parsed from it. The user can fix the profile without touching the file.
- **Searches keep a snapshot.** A search stores a copy of the profile and filters as they were when it ran, so old results still make sense after the profile is edited.
- **Duplicates are linked, not deleted.** Each source keeps its own job row; when the same job appears on two sites, the extra row points to the canonical one (`duplicate_of`). Results only show canonical jobs, but we never lose source data.
- **Deleting a resume deletes everything derived from it**: profile, searches, results and the stored file (privacy requirement from Step 0).

## 2. ERD

```mermaid
erDiagram
    User ||--o| Resume : uploads
    Resume ||--|| Profile : "parsed into"
    User ||--o{ SearchRequest : runs
    Profile ||--o{ SearchRequest : "used by"
    SearchRequest ||--o{ SourceRun : "one per source"
    SearchRequest ||--o{ SearchResult : produces
    Source ||--o{ SourceRun : ""
    Source ||--o{ Job : provides
    Job ||--o{ SearchResult : "matched in"
    Job |o--o{ Job : "duplicate_of"
```

## 3. Models

Common fields on every model: `id` (bigint), `created_at`, `updated_at` (from an abstract `TimeStampedModel` in `core`).

Shared choices live in `apps/core/choices.py`:
- `Seniority`: `intern, junior, mid, senior, lead, principal, unknown`
- `RemoteType`: `remote, hybrid, onsite, unknown`
- `EmploymentType`: `full_time, part_time, contract, internship, temporary, unknown`

### 3.1 `resumes.Resume`
| Field | Type | Notes |
|-------|------|-------|
| user | **OneToOne** → User, CASCADE | owner; each user has at most one resume |
| file | FileField | stored at `resumes/<user_id>/<uuid>.<ext>`, never publicly served |
| original_filename | char(255) | shown in UI |
| content_type | char(100) | `application/pdf` or DOCX type |
| size_bytes | int | ≤ 5 MB (validated in Step 3) |
| sha256 | char(64) | detect re-upload of the identical file (skip re-parsing) |
| raw_text | text | extracted text (Step 3) |
| status | choice | `uploaded → parsing → parsed / failed` |
| error | text, blank | parse error message |

**One resume per user.** Uploading a new resume **replaces** the old one: the old file, profile, searches and results are deleted, then the new resume is parsed. When a Resume is deleted, its file is deleted from storage too.

### 3.2 `resumes.Profile` (one per resume)
| Field | Type | Notes |
|-------|------|-------|
| resume | OneToOne → Resume, CASCADE | |
| titles | JSON list[str] | e.g. `["Backend Engineer", "Python Developer"]` |
| skills | JSON list[str] | normalized skill names, e.g. `["python", "django", "postgresql"]` |
| years_experience | decimal(4,1), null | |
| seniority | choice `Seniority` | |
| location | char(255), blank | e.g. "Berlin, Germany" |
| remote_preference | choice | `remote_only, remote_or_hybrid, any` (default `any`) |
| extracted | JSON | the raw parser output, kept for comparison/debugging |
| is_edited | bool | true once the user changes anything |

### 3.3 `sources.Source`
One row per job source. The adapter code lives in `apps/sources/adapters/`; this table holds the runtime settings so you can switch sources on/off from the admin.

| Field | Type | Notes |
|-------|------|-------|
| key | slug, unique | matches the adapter, e.g. `remoteok` |
| name | char(100) | "RemoteOK" |
| kind | choice | `remote_board, job_board, aggregator, company_board` |
| enabled | bool | |
| config | JSON | per-source settings (e.g. company board tokens in Step 8) |
| last_success_at | datetime, null | |
| last_error | text, blank | |

A data migration creates the two MVP sources (RemoteOK, Remotive), enabled.

### 3.4 `jobs.Job` (shared)
| Field | Type | Notes |
|-------|------|-------|
| source | FK → Source, PROTECT | |
| external_id | char(255) | the job's id at the source |
| url | URL(1000) | link to the original posting |
| title | char(300) | |
| company_name | char(300) | |
| location_raw | char(300) | as given by the source |
| country / city | char(100), blank | parsed when possible |
| remote_type | choice `RemoteType` | |
| employment_type | choice `EmploymentType` | |
| seniority | choice `Seniority` | derived from title/description (Step 5) |
| salary_min / salary_max | decimal(12,2), null | |
| salary_currency | char(3), blank | ISO code |
| salary_period | choice, blank | `year, month, hour` |
| description | text | plain text (HTML stripped in Step 5) |
| skills | JSON list[str] | normalized skills found in the posting (Step 5) |
| tags | JSON list[str] | tags as given by the source |
| posted_at | datetime, null | |
| first_seen_at / last_seen_at | datetime | when we first/last fetched it |
| is_active | bool | set to false after **30 days** without being seen; inactive jobs are deleted after **90 days** (cleanup task in Step 9) |
| fingerprint | char(64), indexed | hash of normalized title + company + location, used for cross-source dedup (Step 5) |
| duplicate_of | FK → self, null, SET_NULL | points to the canonical job |
| raw | JSON | original source payload, for debugging/re-normalizing |

Constraints & indexes: unique `(source, external_id)`; index on `fingerprint`; index on `posted_at`; partial index on "active and canonical" jobs (`is_active AND duplicate_of IS NULL`), which is what every search reads.

(The `embedding` vector column for semantic matching is added in Step 6, when we choose the model and its vector size.)

### 3.5 `searches.SearchRequest`
| Field | Type | Notes |
|-------|------|-------|
| user | FK → User, CASCADE | owner |
| profile | FK → Profile, CASCADE | deleting/replacing the resume deletes its searches |
| profile_snapshot | JSON | copy of the profile at search time |
| filters | JSON | `{remote_only, location, posted_within_days, sources, min_score}` |
| status | choice | `pending → running → done / partial / failed` |
| started_at / finished_at | datetime, null | |
| error | text, blank | |

`partial` = some sources failed but others returned results.

### 3.6 `searches.SourceRun` (per-source progress of one search)
| Field | Type | Notes |
|-------|------|-------|
| search | FK → SearchRequest, CASCADE | |
| source | FK → Source, PROTECT | |
| status | choice | `pending, running, done, failed, skipped` |
| from_cache | bool | results came from the cache |
| jobs_fetched / jobs_new | int | counts |
| error | text, blank | |
| started_at / finished_at | datetime, null | |

Constraint: unique `(search, source)`. This drives the live per-source status in the UI.

### 3.7 `searches.SearchResult`
| Field | Type | Notes |
|-------|------|-------|
| search | FK → SearchRequest, CASCADE | |
| job | FK → Job, CASCADE | always a canonical job |
| score | float | 0–100 |
| score_breakdown | JSON | e.g. `{"skills": 38.5, "title": 20, "seniority": 10, "semantic": 15.2}` |
| matched_skills / missing_skills | JSON list[str] | explains the score to the user |
| rank | int | 1 = best |

Constraint: unique `(search, job)`; index `(search, -score)`.

## 4. Privacy & multi-user rules
- Every user-owned model gets a `for_user(user)` queryset method; views (Steps 3+) must use it.
- Cascade chain: `User → Resume → Profile → SearchRequest → SourceRun / SearchResult`.
- Deleting a Resume also removes the stored file (on transaction commit).
- `Job` and `Source` have no user link and contain no personal data.

## 5. Testing change: run tests on PostgreSQL
Until now tests ran on SQLite. From this step on, tests run on **PostgreSQL** (the `db` container), because we rely on Postgres features: partial indexes now, and `pgvector` plus full-text search later. SQLite would hide real differences. Tests would run with `docker compose exec web pytest` and use a throwaway test database.

## 6. What gets implemented in Step 2 (after approval)
1. `core`: `TimeStampedModel`, shared choices.
2. Models + migrations for `Resume`, `Profile`, `Source`, `Job`, `SearchRequest`, `SourceRun`, `SearchResult`.
3. Data migration seeding RemoteOK and Remotive sources.
4. `for_user()` querysets; file cleanup when a resume is deleted; retention settings `JOB_INACTIVE_AFTER_DAYS=30`, `JOB_DELETE_AFTER_DAYS=90`.
5. Admin pages for every model (list filters, search, read-only raw JSON).
6. Test settings switched to PostgreSQL; factories for every model.
7. Tests: unique constraints, cascade deletes, file cleanup, `for_user` isolation, dedup link behavior.
8. ERD added to `docs/architecture.md`.

### Acceptance criteria
- `migrate` runs cleanly on a fresh database; the two sources exist.
- All models are visible and editable in `/admin/`.
- Deleting a user or a resume removes all their derived data and the file.
- A user cannot have two resumes.
- User A can never see User B's resumes/searches via `for_user`.
- `pytest` (on Postgres) and `ruff` pass.

## 7. Decisions (answers from review)
1. **Tests:** run on PostgreSQL.
2. **Resumes:** one resume per user; a new upload replaces the old one and its derived data.
3. **Duplicates:** keep linked rows via `duplicate_of`.
4. **Old jobs:** inactive after 30 days unseen, deleted after 90 days inactive.

---
**Approve this step** (or tell me what to change). After approval I'll implement section 6 and stop for your review before Step 3.
