# Step 9 — Scheduled Ingestion, Cleanup & Email Alerts

**Status:** ✅ Implemented (2026-12-24). Built without a review stop, per the user's instruction after Step 4.
**Depends on:** Steps 4–8

## 1. Schedule (Celery beat, `CELERY_BEAT_SCHEDULE`)
| Task | When | What |
|------|------|------|
| `sources.fetch_all_sources` | every 30 min | Queues a fetch per enabled source. Each source's own politeness interval decides whether it really fetches: Remote OK 1 h, Himalayas/Jobicy 2 h, company boards 6 h. Searches therefore almost always use fresh data. |
| `jobs.cleanup_jobs` | daily 03:30 | Expired jobs (`expires_at` passed) → inactive. Jobs not seen for `JOB_INACTIVE_AFTER_DAYS` (30) → inactive. Jobs not seen for `JOB_DELETE_AFTER_DAYS` (90) → deleted (with their old search results). Then re-run dedup so canonical links stay valid. |
| `searches.send_due_alerts` | hourly, at :15 | Queues `send_alert` for every active alert that is due |

## 2. Email alerts
"Email me new matches" on a results page saves that search's filters as an **Alert** (daily or weekly). An alert:
- Uses the user's **current** profile, so profile edits improve future alerts.
- Only looks at jobs **first seen since the alert last ran** (since creation, the first time), ranks them with Step 6 using the alert's filters and minimum score, and emails the top 10. If there's nothing new above the threshold, nothing is sent.
- Is due when `last_run_at` is more than 23 h old (daily) or more than 7 days old (weekly); the hour of slack keeps it from drifting. `send_alert` locks the row (`select_for_update(skip_locked)`), so an alert can't be sent twice.
- Limits: at most 5 alerts per user. An empty profile means the alert run is skipped.

The email (plain text + HTML) lists title, company, location, score and matched skills; a "via \<Source\>" link to the job page; and an Apply link (unchanged). It has links to manage alerts and to **unsubscribe with one click**: a signed link that works without logging in and shows a confirm button (POST), which pauses the alert.

Email delivery:
- **Dev:** the console backend, so emails show up in the worker log.
- **Prod:** SMTP from env (`EMAIL_URL`, e.g. `smtp+tls://user:pass@host:587`).
- `DEFAULT_FROM_EMAIL` and `SITE_URL` (for links in emails) are set by env.

## 3. Pages & API
- Results page: "Email me new matches like this" plus a frequency choice.
- `/searches/`: "Email alerts" list with pause/resume and delete.
- `/searches/alerts/unsubscribe/<token>/`: confirm page that needs no login.
- `GET/POST /api/v1/alerts/`, `GET/PATCH/PUT/DELETE /api/v1/alerts/<id>/`. Fields: `name`, `filters` (same as searches), `frequency`, `is_active`, and the read-only `last_run_at`, `last_sent_at`, `last_sent_count`.

## 4. Code
- `apps/jobs/tasks.py`: `cleanup_jobs`
- `apps/searches/models.py`: `Alert` (migration 0002)
- `apps/searches/alerts.py`: `due_alerts`, `run_alert`, `unsubscribe_token`
- `apps/searches/tasks.py`: `send_due_alerts`, `send_alert`
- `templates/searches/email/alert.txt|.html`, `templates/searches/unsubscribe.html`
