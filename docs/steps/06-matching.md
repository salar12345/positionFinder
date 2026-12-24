# Step 6 — Matching & Ranking

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4.
**Depends on:** Step 3 (profile), Step 5 (normalized jobs)

Scores every searchable job against a profile (titles, skills, description, seniority, location) and returns a ranked, explainable list. `apps/matching` is pure Python: profile snapshot + jobs in, matches out. It doesn't write to the database. Step 7 stores results as `SearchResult` rows.

## 1. Choices
| Question | Decision | Why |
|----------|----------|-----|
| Semantic similarity | **TF-IDF cosine in pure Python**, IDF computed over the candidate jobs | Offline, no new dependency. Local embedding models (sentence-transformers) need PyTorch (~2 GB image, slow CPU inference) for a small gain on short tech profiles. pgvector stays reserved. |
| Where scoring runs | Candidates from the DB (hard filters), scoring in Python | About 2k–5k jobs per search score in well under a second. Only the first 4k characters of each description are loaded. If the catalogue grows past `MATCH_MAX_CANDIDATES` (20,000, newest first), add Postgres full-text pre-filtering. |
| Location | **Hard filter**, not a score | A job you can't legally take shouldn't rank at all. "Unknown" (no profile country) keeps the job and flags it. |

## 2. Score (0–100)
Skills and titles written in the profile description count as profile skills/titles too (a typed-only profile like "I build React apps" still gets skill matching); description titles are used only when no titles were entered.

`total = 100 × Σ(weightᵢ × scoreᵢ) / Σ(weightᵢ of components that can be computed)`

| Component | Weight | Score 0–1 |
|-----------|--------|-----------|
| **Skills** | 40 | matched = profile skills ∩ job skills (case-insensitive canonical names). `0.6 × min(1, matched / min(|job skills|, 8)) + 0.4 × min(1, matched/3)` (job ads list many skills, so 8 covered counts as full coverage). Skipped if the job or the profile has no skills. |
| **Title** | 25 | 1.0 if the job's canonical title is one of the profile's canonical titles; otherwise the best word overlap (Jaccard, seniority and filler words removed) between the job title and each profile title. Skipped if the profile has no titles. |
| **Text** | 25 | TF-IDF cosine between the profile text (titles + skills + description) and the job text (title ×3, skills ×2, description up to 4k chars), scaled: `min(1, cos / 0.30)`. Skipped if the profile text is empty. |
| **Seniority** | 10 | Levels intern < junior < mid < senior < lead < principal. Same level 1.0, one apart 0.6, two apart 0.2, more 0. Unknown on either side 0.5. The profile level falls back to years of experience. |

If the profile has a country but the job's location couldn't be placed (an office job saying only "Hybrid"; Step 8), the total is multiplied by 0.9: still shown, just ranked a little lower than jobs we know you can take.

Skipped components drop out of the denominator, so a profile with only a description still scores on a full 0–100 scale. If nothing can be computed (empty profile), there are no results; Step 7 enforces a minimum input.

Ties are broken by `posted_at` (newer first). If a company posted the same title twice on one board (same fingerprint; Step 5 keeps same-source jobs apart), only the best-ranked copy is returned.

## 3. Hard filters (applied before scoring)
- `Job.objects.searchable()` (active and canonical).
- **Eligibility:** profile country (from `Profile.location`, via `geo.country_of`) vs the job's `regions` (`geo.can_apply`). False means excluded. No profile country means kept, with `eligible: null`.
- **Remote preference:** `remote_only` drops `hybrid`/`onsite`; `remote_or_hybrid` drops `onsite`. Unknown remote type is kept.
- Search filters (`SearchRequest.filters`): `posted_within_days`, `sources` (keys), `remote_only`, `min_score` (default 20), `limit` (default 200).

## 4. Output
`Match(job, score, breakdown, matched_skills, missing_skills)`. The breakdown is JSON, stored as is in `SearchResult.score_breakdown`:
```json
{"total": 72.4,
 "skills":   {"score": 0.8, "weight": 40, "matched": 4, "job_skills": 6},
 "title":    {"score": 1.0, "weight": 25, "best": "Backend Engineer"},
 "text":     {"score": 0.55, "weight": 25, "cosine": 0.165},
 "seniority":{"score": 0.6, "weight": 10, "job": "senior", "profile": "mid"},
 "location": {"eligible": true, "job_places": ["Europe"], "profile_country": "Germany"}}
```
`missing_skills` lists the job's skills the profile lacks (at most 10), as hints of what to learn or add.

## 5. Code
- `apps/matching/profile.py`: `MatchProfile.from_snapshot(dict)`, normalized once per search.
- `apps/matching/text.py`: tokenizer and `TfidfScorer(docs).similarity(query)`.
- `apps/matching/scoring.py`: pure component functions and `score_job()`.
- `apps/matching/ranking.py`: `candidate_jobs(profile, filters)` and `rank_jobs(snapshot, filters) → list[Match]`.
- `python manage.py match_profile <email> [--limit N]`: prints the top matches (dev check).

## 6. Not now
Related-skill credit (Django implies Python), learned weights, embeddings, salary preference. These can be added behind the same `score_job()` interface.
