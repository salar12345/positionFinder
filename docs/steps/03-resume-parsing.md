# Step 3 — Profile Input & Resume Parsing

**Status:** ✅ Design approved (revision 2: resume is optional) · ✅ Implemented · ✅ Reviewed (2026-12-24)
**Depends on:** Step 2 (done)

The user builds a **profile** (titles, skills, a free-text description, experience, location) that drives the job search. They can fill it in **two ways, both optional**:
1. **Type it in**: write titles, skills and a description directly.
2. **Upload a resume** (PDF/DOCX): we extract text and fill the profile **offline**, with rules and word lists and no paid AI.

The user can combine both: upload a CV, then fix or add things by hand, or never upload a CV at all.

## 1. Change to the Step 2 data model
Step 2 tied the profile to a resume (`Profile.resume`). Since the resume is now optional:

| Before (Step 2) | After (Step 3) |
|-----------------|----------------|
| `Profile.resume` OneToOne → Resume | **`Profile.user` OneToOne → User**: each user has one profile, with or without a resume |
| no free-text field | **`Profile.description`** text (≤ 5,000 chars): "describe your experience and the job you want" |
| deleting the resume deleted profile + searches | deleting the resume deletes **the file, its text and the parse evidence**; the profile stays (the user can edit or clear it) |

`Resume` stays one-per-user (OneToOne → User). Searches still point to the profile and keep their snapshot; the snapshot now also includes `description`. Deleting the **account** still deletes everything. This is done with a new migration (no real data exists yet).

## 2. User flow

```
/profile/
┌────────────────────────────────────────────────────────────┐
│ Your profile                                     [Save]    │
│ Job titles:  [Backend Engineer] [Python Developer] [+]     │
│ Skills:      [python] [django] [aws] [+]                   │
│   Found in your description/CV: (+ docker) (+ redis)       │
│ Description: ┌──────────────────────────────────────────┐  │
│              │ 6 years building Django APIs, looking for │  │
│              │ a remote senior backend role…             │  │
│              └──────────────────────────────────────────┘  │
│ Experience: [6.5] years   Seniority: [Senior ▾]            │
│ Location:   [Berlin, Germany]   Remote: (•) remote/hybrid  │
├────────────────────────────────────────────────────────────┤
│ Resume (optional)                                          │
│  No CV yet: [choose file] PDF/DOCX ≤ 5 MB → "Fill from CV" │
│  or: cv.pdf · parsed ✓  [Replace] [Download] [Delete]      │
└────────────────────────────────────────────────────────────┘
```

- **Manual only:** the user fills the form and saves. Done.
- **With a CV:** upload → validated → stored → Celery task `parse_resume` → the page polls every 2 s (HTMX) → the parsed values are **merged** into the profile (rules below).
- **Suggestions:** skills and titles we detect in the **description** or the **CV** that aren't in the lists yet are shown as clickable suggestions ("+ docker"). One click adds them; nothing is added behind the user's back after they've edited the profile.
- **Minimum to search** (enforced in Step 7, shown here): at least one title, one skill, or a description of 30+ characters.

### Merge rules (CV → profile)
| Field | Rule |
|-------|------|
| Titles, skills | If the profile is empty: filled from the CV. If the user has edited the profile: CV values are only **offered as suggestions**. |
| Years, seniority, location | Filled from the CV only if the field is empty. |
| Description | Never overwritten (the CV text stays in `Resume.raw_text`). |
| Remote preference | Never guessed; the user picks it. |

**"Replace my profile with CV data"** is an explicit button (with a warning) for users who want a fresh start from the CV.

**Replace CV:** uploading a new file replaces the old file and text and re-runs parsing with the merge rules above. A byte-identical file (same SHA-256) is ignored.

## 3. Upload validation (untrusted input)
| Check | Rule |
|-------|------|
| Extension | `.pdf` or `.docx` only (old `.doc` not supported) |
| Real type | Checked from the file's first bytes: PDF starts with `%PDF-`; DOCX is a ZIP containing `word/document.xml` |
| Size | ≤ 5 MB |
| DOCX zip-bomb guard | Total uncompressed size ≤ 50 MB |
| PDF | Encrypted PDFs rejected; at most 10 pages read |
| Scanned PDFs | If < ~200 characters of text are extracted: "This looks like a scanned/image PDF; please upload a text PDF or DOCX, or fill in your profile by hand" (no OCR in MVP) |
| Time | Parsing task limited to 60 s |

## 4. Text extraction
| Format | Library | Why |
|--------|---------|-----|
| PDF | `pdfminer.six` (the engine under pdfplumber) | Its layout analysis keeps the columns of two-column CVs apart; pure Python, offline |
| DOCX | `python-docx` | Reads paragraphs **and tables** (many CV templates use tables) |

After extraction: normalize Unicode, unify bullets and dashes, collapse whitespace, cap at 50,000 characters → `Resume.raw_text`.

## 5. Extraction (offline, rule-based, tech-focused)

All extractors are **pure functions** (`text → result`) in `apps/resumes/extraction/`. Skill/title detection runs on **both** the CV text and the user's description.

### 5.1 Sections (CV only)
Recognize common headings on their own line: *Summary/Profile/About*, *Experience/Work Experience/Employment/Work History*, *Education*, *Skills/Technical Skills*, *Projects*, *Certifications*, *Languages*. Text before the first heading = **header**.

### 5.2 Skills
- Curated **tech skills taxonomy** (`apps/core/skills/skills.yaml`, starter list of roughly 400 skills across languages, frameworks, databases, cloud/DevOps, data/ML, design and product tools): canonical name + aliases + category.
  ```yaml
  - name: postgresql
    aliases: [postgres, postgre, psql]
    category: database
  ```
- Whole-word, case-insensitive matching that handles `C++`, `C#`, `.NET`, `Node.js`, `CI/CD`. Ambiguous English words (`Go`, `R`, `Swift`, `Rust`, `Spring`) only count in a Skills section or next to other tech terms.
- Shared with Step 5 (job tagging), so resume skills and job skills use the same names.

### 5.3 Job titles
Tech **titles list** (`apps/core/skills/titles.yaml`) with aliases ("Back-end Developer" → "Backend Engineer"), plus a pattern `<words> + (Engineer|Developer|Architect|Scientist|Analyst|Manager|Designer|Administrator|Consultant)`. Most recent first; top 3.

### 5.4 Years of experience (CV only, or "X years" in the description)
Date ranges in the Experience section (`Jan 2019 – Present`, `2018 - 2021`, `03/2017 – 05/2020`). Overlapping periods are merged, not double-counted. Fallback: "6+ years of experience". Education dates are ignored.

### 5.5 Seniority
From the most recent title (intern/junior/senior/lead/principal-staff-architect); otherwise from years (< 2 junior, 2–5 mid, 5+ senior); otherwise `unknown`.

### 5.6 Location (simple rules)
`City, Country` / `City, ST` patterns in the CV header, checked against a bundled list of countries and major cities. Left empty if unsure.

### 5.7 Evidence
`Profile.extracted` records what was found and where (line, section), shown read-only in the admin for debugging.

## 6. Interfaces

### Web pages (login required, always `request.user`)
| URL | Purpose |
|-----|---------|
| `GET /profile/` | Profile form + resume panel |
| `POST /profile/` | Save profile |
| `GET /profile/suggestions/` | HTMX fragment: skills/titles found in description/CV |
| `POST /profile/resume/` | Upload / replace CV |
| `GET /profile/resume/status/` | HTMX polling fragment while parsing |
| `POST /profile/resume/apply/` | "Replace my profile with CV data" |
| `GET /profile/resume/download/` | Download own CV (never a public URL) |
| `POST /profile/resume/delete/` | Delete CV, its text and parse evidence (profile stays) |

### REST API (`/api/v1/`)
| Method & URL | Purpose |
|--------------|---------|
| `GET /profile/` · `PUT/PATCH /profile/` | Read / write the profile (works with no CV) |
| `GET /resume/` | CV metadata + parse status |
| `POST /resume/` (multipart `file`) | Upload/replace → `202 Accepted` |
| `DELETE /resume/` | Delete CV → `204` |

## 7. Code layout
```
apps/core/skills/            # shared with Step 5
  skills.yaml  titles.yaml  locations.yaml  taxonomy.py
apps/resumes/
  validators.py  parsers/{pdf,docx}.py
  extraction/{text,sections,skills,titles,experience,seniority,location,profile}.py
  services.py                # upload/replace/delete + merge rules (transactions)
  tasks.py                   # parse_resume
  forms.py  views.py  urls.py  api.py  serializers.py
templates/resumes/           # profile page + HTMX fragments
```
New dependencies: `pdfminer.six`, `python-docx`, `PyYAML` (+ `reportlab` in dev, to build sample PDFs in tests).

## 8. Testing
- Unit tests for each extractor (date formats, overlapping jobs, `C++`/`Go` cases, headings).
- About 6 fictional sample resumes (PDF + DOCX, one- and two-column, junior to lead) with expected profiles; a test reports skills precision/recall.
- Manual-only profile: create/edit via web and API with no CV; suggestions from description.
- Merge rules: empty profile is filled; an edited profile only gets suggestions; "replace with CV data" overwrites.
- Upload: disguised file types, oversize, scanned PDF, replace, identical re-upload, delete keeps profile.
- Isolation: user A can't see or download user B's profile or CV.

### Acceptance criteria
- A user can create a full profile **without** a CV.
- Uploading a text PDF/DOCX fills the profile within a few seconds; the page updates without reload.
- On the sample set: skills recall ≥ 80%, years within ±1, seniority correct on most samples.
- Bad files get a clear message; the worker never crashes.
- All views and API endpoints are user-scoped.

## 9. Decisions (answers from review)
1. **Domain:** tech jobs first (software, data, DevOps, design, product).
2. **Location:** simple rules + bundled country/city list (no spaCy).
3. **Scanned PDFs:** rejected with a clear message in MVP.
4. **Download:** users can download their own CV.
5. **Resume is optional:** the user can type titles, skills and a description; a CV is just a faster way to fill the profile.

## 10. Implementation notes
- **PDF library:** `pdfminer.six` directly (the engine under pdfplumber) because its layout analysis keeps two-column CVs in reading order.
- **Taxonomy size:** 323 skills, 43 title families, 74 countries + ~200 cities (`apps/core/skills/*.yaml`). Extend these files to improve matching; no code changes needed.
- **Sample set results:** 6 fictional resumes, skills recall 100% / precision 100%, years, seniority, titles and location all correct. These samples were written alongside the rules, so expect lower numbers on real CVs; add real-world (anonymized) cases to `tests/resumes/samples.py` when they fail.
- **Stuck parses:** if a parse hasn't finished after 2 minutes, polling stops and the user is asked to upload again; an identical re-upload is retried unless the earlier copy was parsed successfully.
- **Dev worker auto-reload:** the Celery worker in `docker-compose.yml` runs under `watchfiles`, so new/changed tasks are picked up without a manual restart.

---
**Approve this step** (or tell me what to change). After approval I'll implement it and stop for your review before Step 4.
