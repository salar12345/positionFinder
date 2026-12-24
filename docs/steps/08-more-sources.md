# Step 8 — More Sources

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4.
**Depends on:** Step 4 (adapter framework), Step 5 (normalization)

## 1. New sources (all free, no key, enabled)
| Key | What | API | Volume (dev, 2026-12-24) | Terms we follow |
|-----|------|-----|---------------------------|-----------------|
| `jobicy` | Remote job board | `jobicy.com/api/jobs` (the new unified endpoint), 100 per page, `cursor` | 1,000 (cap) in 27 s | Credit Jobicy with a direct link to the source; Apply goes to the original job URL from the feed |
| `greenhouse` | Company career pages | `boards-api.greenhouse.io/v1/boards/<company>/jobs?content=true` | 3,887 from 14 companies in 71 s | Public job-board API meant for publishing a company's jobs; link and apply via the company's posting |
| `lever` | Company career pages | `api.lever.co/v0/postings/<company>?mode=json` | 1,215 from 4 companies | same |
| `ashby` | Company career pages | `api.ashbyhq.com/posting-api/job-board/<company>?includeCompensation=true` | 1,402 from 8 companies | same |

**Starter companies** (checked live; editable without code via `Source.config["companies"]` in the admin, as `"token"` or `{"token", "name"}`):
- Greenhouse: GitLab, Stripe, Cloudflare, Datadog, Airbnb, Dropbox, Figma, Coinbase, Elastic, Grafana Labs, MongoDB, Twilio, Duolingo, Canonical
- Lever: Palantir, Veeva Systems, Outreach, Sonatype
- Ashby: Notion, Linear, Ramp, OpenAI, PostHog, Supabase, Replit, Multiverse

Not added:
- **Adzuna/JSearch:** need keys, and JSearch is paid.
- **WeWorkRemotely:** RSS only, and their terms limit reuse.
- **Arbeitnow:** fee for commercial use.
- **Jobgether** (a Lever "company" that is really an aggregator).

## 2. Company boards (`adapters/company_boards.py`)
- One request per company, with a 0.5 s pause between companies. Politeness interval: 6 h.
- A company that fails (404, timeout) is logged and skipped. The source fails only if every company fails.
- **Complete listings:** each response is the company's full list of open jobs, so after a clean run, jobs we didn't see again are marked **inactive** (`IngestResult.closed`). If any company failed in that run, nothing is closed (a failed company would look like it has 0 jobs).
- Remote type:
  - Lever and Ashby send `workplaceType`.
  - For Greenhouse it's read from the location text: remote/distributed/home based/anywhere → remote; hybrid → hybrid; any other text → on-site.
- IDs are `<company>:<job id>`. Greenhouse HTML is sent escaped and is unescaped. Ashby salary comes from the first "Salary" compensation component; Lever from `salaryRange`.

## 3. Location fixes found with the new data (normalizer v2)
- On-site/hybrid jobs at an office we can't place ("Hybrid", "In-Office", "N/A") are now **unknown** (`regions = []`), not Worldwide. `can_apply` returns `None` for them, so they're kept but shown as "location not checked".
- US state names ("Massachusetts - Boston"), "Remote (US)", "Remote - US: Select locations" and "AMER" are now recognized.
- `normalize_jobs` re-applied v2 to stored jobs.

## 4. Matching at the new size
About 9,500 searchable jobs: a search ranks in about 1.7 s in the worker. Only the first 4k characters of each description are loaded for TF-IDF; `MATCH_MAX_CANDIDATES` is now 20,000.
