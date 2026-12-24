"""Fictional API responses in the real JSON shapes (checked against the live APIs 2026-12-24).
Companies and jobs are made up; no third-party job text is copied into the repo."""

REMOTEOK = [
    {"last_updated": 1798100000, "legal": "API Terms of Service: Please link back ..."},
    {
        "slug": "remote-senior-python-engineer-acme-1001",
        "id": "1001",
        "epoch": 1798000000,
        "date": "2026-12-23T06:00:22+00:00",
        "company": "Acme Rockets",
        "company_logo": "https://example.com/logo.png",
        "position": "Senior Python Engineer",
        "tags": ["python", "django", "backend"],
        "description": "<p>Build <b>Django</b> APIs.</p>",
        "location": "Europe",
        "salary_min": 90000,
        "salary_max": 120000,
        "apply_url": "https://remoteok.com/remote-jobs/remote-senior-python-engineer-acme-1001",
        "url": "https://remoteok.com/remote-jobs/remote-senior-python-engineer-acme-1001",
    },
    {
        "id": "1002",
        "epoch": 1797900000,
        "date": "2026-12-22T10:00:00+00:00",
        "company": "Globex",
        "position": "Frontend Developer",
        "tags": [],
        "description": "",
        "location": "",
        "salary_min": 0,
        "salary_max": 0,
        "url": "https://remoteok.com/remote-jobs/remote-frontend-developer-globex-1002",
    },
    {"id": "1003", "position": "", "url": "https://remoteok.com/x"},  # unusable: no title
]


def himalayas_job(n: int, **overrides) -> dict:
    job = {
        "title": f"Backend Engineer {n}",
        "excerpt": "Short summary",
        "companyName": "Initech",
        "companySlug": "initech",
        "companyLogo": "https://example.com/logo.png",
        "employmentType": "Full Time",
        "minSalary": "80000",
        "maxSalary": "110000",
        "salaryPeriod": "annual",
        "seniority": ["Senior"],
        "currency": "usd",
        "locationRestrictions": ["Germany", "Netherlands"],
        "timezoneRestrictions": [1, 2],
        "categories": ["Backend-Engineer", "Software-Engineer"],
        "parentCategories": ["Developer"],
        "description": "<p>Python and Go.</p>",
        "pubDate": 1798000000,
        "expiryDate": 4102444800,  # 2100-01-01
        "applicationLink": f"https://himalayas.app/companies/initech/jobs/backend-{n}?utm_source=api",
        "guid": f"https://himalayas.app/companies/initech/jobs/backend-{n}",
    }
    job.update(overrides)
    return job


def himalayas_page(numbers, next_cursor=None) -> dict:
    return {
        "updatedAt": 1798100000,
        "offset": 0,
        "limit": 20,
        "totalCount": 123000,
        "nextCursor": next_cursor,
        "jobs": [himalayas_job(n) for n in numbers],
    }


REMOTIVE = {
    "00-warning": "...",
    "0-legal-notice": "...",
    "job-count": 2,
    "total-job-count": 2,
    "jobs": [
        {
            "id": 501,
            "url": "https://remotive.com/remote-jobs/software-development/data-engineer-501",
            "title": "Data Engineer",
            "company_name": "Umbrella",
            "category": "Software Development",
            "tags": ["python", "airflow"],
            "job_type": "contract",
            "publication_date": "2026-12-18T17:17:18",
            "candidate_required_location": "Europe",
            "salary": "$70k - $90k",
            "description": "<p>Pipelines.</p>",
        },
        {"id": 502, "url": "", "title": "No URL"},
    ],
}
