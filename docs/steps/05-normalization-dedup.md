# Step 5 — Job Normalization & Deduplication

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4 ("don't wait for approval, keep going until the service works").
**Depends on:** Step 4 (done)

Turns raw source data into consistent, comparable job records, so matching (Step 6) can compare a job with a profile, and so the same job posted on two sites shows up once.

## 1. Pipeline (per job, pure functions in `apps/jobs/normalize/`)
| Field | Rule |
|-------|------|
| `description` | HTML → plain text (block tags → line breaks, `<li>` → "- ", entities unescaped), capped at 30k chars |
| `title_canonical` | Known title family from `titles.yaml` (e.g. "Sr. Back-end Developer" → "Backend Engineer"); otherwise the title without seniority words |
| `seniority` | From the title (shared rules with resumes, moved to `core`); else the source's own hint (Himalayas `seniority`); else `unknown`. A bare "Manager" isn't treated as a level (Product Manager is a role). |
| `skills` | Skills taxonomy over tags (trusted), title and description; max 40 |
| `regions`, `country`, `city` | Location text → list of allowed countries/regions: "US Only" → `[United States]`, "Germany, Netherlands" → both, "Europe"/"EMEA"/"LATAM"/"APAC" → region names, empty/"Anywhere" → `[Worldwide]`. `country`/`city` are set when there is exactly one. |
| salary | If the source only gives text ("$75k - $95k", "$14 - $20/hour", "€3.5k–5k/month"): parse min/max/currency/period |
| `company_key` | Company name lowercased, punctuation and legal suffixes (Inc, LLC, GmbH, Ltd…) removed |
| `fingerprint` | SHA-256 of `company_key` + normalized title (sr→senior, "(Remote)", "m/f/d" etc. removed) |

`normalized_version` records which rules were applied; when the rules change, bumping `NORMALIZER_VERSION` makes `normalize_jobs` redo old rows.

Region membership (which countries are in "Europe", "LATAM"…) lives in `locations.yaml`, so Step 6 can answer "can a candidate in Berlin apply to this job?".

## 2. Deduplication (across sources)
- Two jobs from **different sources** are the same posting if they have the same fingerprint, **or** the same `company_key` and titles ≥ 90% similar (difflib).
- Within a group, the **canonical** job is the one with the most information (salary present, longer description), ties going to the one seen first. Others get `duplicate_of = canonical`; searches only read canonical jobs (`Job.objects.searchable()`).
- Same-source jobs are never merged (a company may post the same title for different teams or locations).
- Dedup is recomputed for all active jobs after each fetch (fast: one query, in-memory grouping); links that no longer apply are cleared.

## 3. When it runs
- Automatically at the end of every `ingest_source` (only the jobs fetched in that run are normalized, then dedup runs).
- `python manage.py normalize_jobs [--all]` to backfill or re-apply rules; `--dedup-only` to just regroup.

## 4. Decisions (defaults chosen)
- Merge only across sources; similarity threshold 0.90.
- No currency conversion yet (salaries are kept in their own currency and period).
- Unknown location on a remote job → `Worldwide`.

## 5. Tests
HTML conversion, location → regions (many real-world strings), salary text formats, seniority, canonical titles, fingerprints that match across sources, dedup grouping and canonical choice, re-running dedup clears stale links, and ingest calling the pipeline.
