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


# --- Step 8 sources (fictional data, real shapes) -------------------------------------------


def jobicy_job(n: int, **overrides) -> dict:
    job = {
        "id": 5000 + n,
        "url": f"https://jobicy.com/jobs/{5000 + n}-backend-engineer",
        "jobSlug": f"{5000 + n}-backend-engineer",
        "jobTitle": f"Senior Backend Engineer {n}",
        "companySlug": "umbrella",
        "companyName": "Umbrella Labs",
        "companyLogo": "https://example.com/logo.png",
        "jobIndustry": ["Engineering"],
        "jobType": ["Full-Time"],
        "jobGeo": "Europe",
        "jobLevel": "Senior",
        "jobExcerpt": "Short",
        "jobDescription": "<p>Python and Kubernetes.</p>",
        "pubDate": "2026-12-23T09:15:36+00:00",
        "expiryDate": "2099-01-23T23:59:59+00:00",
        "salaryMin": 90000,
        "salaryMax": 110000,
        "salaryCurrency": "usd",
        "salaryPeriod": "yearly",
    }
    return {**job, **overrides}


def jobicy_page(ns, next_cursor=None) -> dict:
    return {
        "jobs": [jobicy_job(n) for n in ns],
        "nextCursor": next_cursor,
        "hasMore": bool(next_cursor),
    }


GREENHOUSE = {
    "jobs": [
        {
            "id": 111,
            "title": "Site Reliability Engineer",
            "company_name": "Hooli",
            "absolute_url": "https://job-boards.greenhouse.io/hooli/jobs/111",
            "location": {"name": "Remote, Netherlands"},
            "first_published": "2026-12-16T04:49:42-05:00",
            "updated_at": "2026-12-22T11:47:01-05:00",
            "departments": [{"id": 1, "name": "Infrastructure"}],
            "content": "&lt;p&gt;Run &lt;b&gt;Kubernetes&lt;/b&gt;.&lt;/p&gt;",
        },
        {
            "id": 112,
            "title": "Office Manager",
            "company_name": "Hooli",
            "absolute_url": "https://job-boards.greenhouse.io/hooli/jobs/112",
            "location": {"name": "San Francisco, CA"},
            "first_published": "2026-12-10T04:49:42-05:00",
            "departments": [],
            "content": "",
        },
    ],
    "meta": {"total": 2},
}

LEVER = [
    {
        "id": "aaaa-1111",
        "text": "Data Engineer",
        "categories": {
            "commitment": "Full-time",
            "location": "Berlin",
            "team": "Data",
            "allLocations": ["Berlin", "Munich"],
        },
        "workplaceType": "hybrid",
        "createdAt": 1798000000000,
        "description": "<div>Pipelines with Spark.</div>",
        "lists": [{"text": "Requirements", "content": "<li>Python</li><li>Airflow</li>"}],
        "additional": "<div>Visa support.</div>",
        "salaryRange": {
            "min": 70000,
            "max": 90000,
            "currency": "EUR",
            "interval": "per-year-salary",
        },
        "hostedUrl": "https://jobs.lever.co/pied/aaaa-1111",
        "applyUrl": "https://jobs.lever.co/pied/aaaa-1111/apply",
    }
]

ASHBY = {
    "apiVersion": "1",
    "jobs": [
        {
            "id": "bbbb-2222",
            "title": "Senior Frontend Engineer",
            "department": "Product",
            "team": "Engineering",
            "employmentType": "FullTime",
            "location": "Europe",
            "secondaryLocations": [{"location": "United Kingdom"}],
            "publishedAt": "2026-12-20T20:13:45.158+00:00",
            "isListed": True,
            "isRemote": True,
            "workplaceType": "Remote",
            "jobUrl": "https://jobs.ashbyhq.com/vandelay/bbbb-2222",
            "applyUrl": "https://jobs.ashbyhq.com/vandelay/bbbb-2222/application",
            "descriptionHtml": "<p>React and TypeScript.</p>",
            "compensation": {
                "scrapeableCompensationSalarySummary": "£92K - £126K",
                "compensationTiers": [
                    {
                        "components": [
                            {"compensationType": "EquityCashValue", "minValue": None},
                            {
                                "compensationType": "Salary",
                                "interval": "1 YEAR",
                                "currencyCode": "GBP",
                                "minValue": 92000,
                                "maxValue": 126000,
                            },
                        ]
                    }
                ],
            },
        },
        {"id": "hidden", "title": "Unlisted", "isListed": False, "jobUrl": "https://x"},
    ],
}
