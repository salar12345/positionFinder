# Step 11 — PhD Finder (Chemical, AI and Electrical Engineering)

**Status:** ✅ Implemented (2026-12-24). Planned and built without a review stop, per the user's instruction.
**Depends on:** Steps 3 (profile/CV), 6 (TF-IDF), 7 (search orchestration pattern)

## 1. Goal
A student picks one or more fields (Chemical Engineering, AI, Electrical Engineering), a **country** and, optionally, a **province/state**. The service returns:
1. **Universities** in that area that are active in those fields, with recently funded research projects (often a sign of open PhD positions) and pre-filled links to look for openings.
2. **Professors who are likely to supervise PhD students** in those fields, ranked by how well their research matches the student's profile or CV.
3. For any professor, a **personalised email draft** built from the student's profile or CV, for the student to send themselves.

## 2. Data sources (checked live on 2026-12-24)
| Need | Source | Why |
|------|--------|-----|
| Universities, province/city, homepage | **OpenAlex** institutions (CC0 open data) | Covers the whole world, including `geo.region` (provinces, e.g. Iran: 31 regions) |
| Activity per field | OpenAlex works grouped by institution, filtered by field | One call returns the top 200 universities of a country in a field |
| Professors | OpenAlex works from the last 2 years: the **corresponding author**, or else the **last author**, affiliated with the university | In engineering the last or corresponding author is usually the group leader, the person who takes PhD students |
| "Has money for students" | OpenAlex **awards** (grants) from the last 3 years, by lead investigator's institution and field | Funded projects, e.g. MSCA Doctoral Networks, often hire PhD students |
| Professor's public email | **ORCID** public API, only if the researcher made it public | We never scrape university pages for emails |

**Job-board PhD ads are not listed.** EURAXESS, FindAPhD, jobs.ac.uk, AcademicPositions, ScholarshipDB and Nature Careers have no open feed or API, and most block automated access. Scraping them would break their terms. Instead, each university gets **pre-filled search links**: "PhD + field" on that university's own site, plus EURAXESS. We say this honestly in the UI.

Fields map to OpenAlex topics:
- Chemical Engineering = field 15
- Artificial Intelligence = subfield 1702
- Electrical & Electronic Engineering = subfield 2208

**API budget:**
- Without a key, OpenAlex allows about 1,000 calls per day shared per IP, enough for about 60 searches a day. Set `OPENALEX_API_KEY` (free at openalex.org) for more.
- We never send the user's email to OpenAlex or ORCID.
- Responses are cached for 7 days.
- Universities and professors are stored, so later searches reuse them.

## 3. Pipeline (Celery task `run_phd_search`)
1. **Universities:** for each field, group works since 2 years ago in the country by institution → candidates with a paper count per field. Load details (name, city, region, homepage) for unknown institutions, 50 per call, and store them. Keep `type=education`, matching the province if one was given (accent- and case-insensitive, region or city). Keep the top 15 by field activity.
2. **Professors:** for each field, take up to 400 recent works at those universities. On papers with at most 25 authors, take the corresponding author at the target university (or else the last author there). Group the results by author: number of PI papers, recent titles and topics.
3. **Author details:** for the top candidates, load the h-index, works count and ORCID. Drop anyone whose latest affiliation no longer includes the university, and likely students or postdocs (fewer than 20 works or h-index below 8). Universities of Applied Sciences and Fachhochschulen are left out of step 1, since they can't award doctorates on their own.
4. **Grants:** awards from the last 3 years at the chosen universities in the chosen fields. These are listed per university and **flag professors** who are lead investigators.
5. **Score** (0–100, components that can't be computed drop out, as in Step 6):
   - Research match 50: TF-IDF of the student's interests, profile and CV text vs the professor's topics and recent titles.
   - Supervision activity 30: PI papers in the last 2 years, full marks at 6.
   - Funding 20: lead investigator on a recent grant.
6. Store up to 50 professors and 15 universities, then mark the search done.

## 4. Email draft (offline template, no LLM)
- **Subject:** "Prospective PhD student: \<matched topic\> (\<start term\>)".
- **Body:**
  - Greeting with the professor's last name.
  - Who the student is (name, current title, years of experience, from the profile).
  - A specific hook: their recent paper "\<title\>" (year) and the overlap with the student's skills and interests.
  - 2–3 sentences from the student's description.
  - A clear ask (PhD openings in their group at \<university\>), CV attached, and a polite close.
- **Language:** English.
- **Editable:** in a textarea. "Open in email app" (a `mailto:` link) fills the "To" field with the professor's public ORCID email if there is one. Otherwise there are links to ORCID, OpenAlex and the university site to find the address. There's also a "Copy" button.
- **The service never sends the email itself:** sending from the student's own mailbox is what professors expect, and it avoids spam and impersonation.

## 5. Pages & API
- `/phd/`: form with field checkboxes, country (a list from OpenAlex), province (suggestions for the chosen country via HTMX), extra research interests, your name (for the email) and preferred start term. Below it, your past PhD searches.
- `/phd/<id>/`: progress (HTMX polling), then **Universities** (activity per field, funded projects, links) and **Professors** (score, matched topics, recent paper, h-index, funded badge, links, **Write email**).
- `/phd/<id>/professors/<prof_id>/email/`: the draft page.
- API:
  - `GET/POST /api/v1/phd/searches/`
  - `GET /api/v1/phd/searches/<id>/`, which includes universities and professors
  - `GET /api/v1/phd/searches/<id>/email-draft/<prof_id>/`
- Limits: 10 PhD searches per hour per user; we keep the 10 most recent per user.

## 6. Code
New app `apps/phd`:
- `fields.py`
- `openalex.py`: client with cache and key
- `orcid.py`
- `models.py`: `University`, `Professor`, `PhdSearch`, `PhdSearchUniversity`, `PhdSearchProfessor`
- `services.py`: pipeline and scoring
- `email_draft.py`, `tasks.py`, `views.py`, `api.py`, `serializers.py`, `forms.py`, `admin.py`
- templates `templates/phd/`, tests `tests/phd/` (fictional OpenAlex fixtures)
