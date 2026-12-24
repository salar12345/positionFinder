"""Company career pages hosted on Greenhouse, Lever and Ashby (public job-board APIs).

These APIs exist so companies can publish their openings on other sites. One request per
company returns all of its open jobs. Which companies are read comes from
`Source.config["companies"]` (editable in the admin), falling back to a starter list.
Each item is `"token"` or `{"token": ..., "name": ...}`.

Because each response is the company's complete list, jobs that disappear from it are
closed; ingest marks them inactive (unless some company failed in that run).
"""

from __future__ import annotations

import html
import logging
import time
from datetime import timedelta

from apps.core.choices import RemoteType

from ..base import JobData, JobSource, SourceError, employment_type, to_datetime, to_decimal
from ..registry import register

logger = logging.getLogger(__name__)


class CompanyBoardSource(JobSource):
    min_interval = timedelta(hours=6)
    max_items = 15000
    company_delay = 0.5  # seconds between companies
    complete_listing = True
    starter_companies: list = []

    def companies(self) -> list[dict]:
        out = []
        for entry in self.config.get("companies") or self.starter_companies:
            if isinstance(entry, str):
                entry = {"token": entry}
            if entry.get("token"):
                out.append({"token": entry["token"], "name": entry.get("name", "")})
        return out

    def board_url(self, token: str) -> str:
        raise NotImplementedError

    def jobs_in(self, data) -> list[dict]:
        raise NotImplementedError

    def fetch(self, client, query):
        self.fetch_errors: list[str] = []
        companies = self.companies()
        yielded = 0
        for i, company in enumerate(companies):
            if i and self.company_delay:
                time.sleep(self.company_delay)
            try:
                data = client.get_json(self.board_url(company["token"]))
            except SourceError as exc:
                logger.warning("%s board %s failed: %s", self.key, company["token"], exc)
                self.fetch_errors.append(f"{company['token']}: {exc}")
                continue
            for item in self.jobs_in(data):
                if yielded >= self.max_items:
                    return
                if isinstance(item, dict):
                    yield {**item, "_company": company}
                    yielded += 1
        if companies and len(self.fetch_errors) == len(companies):
            raise SourceError("every company board failed: " + "; ".join(self.fetch_errors[:3]))


_REMOTE_WORDS = ("remote", "distributed", "home based", "home-based", "anywhere", "worldwide")


def remote_type_from_text(text: str) -> str:
    lowered = (text or "").lower()
    if any(word in lowered for word in _REMOTE_WORDS):
        return RemoteType.REMOTE
    if "hybrid" in lowered:
        return RemoteType.HYBRID
    return RemoteType.ONSITE if lowered.strip() else RemoteType.UNKNOWN


_WORKPLACE = {
    "remote": RemoteType.REMOTE,
    "hybrid": RemoteType.HYBRID,
    "onsite": RemoteType.ONSITE,
    "on-site": RemoteType.ONSITE,
}


# --- Greenhouse -----------------------------------------------------------------------------


@register
class Greenhouse(CompanyBoardSource):
    key = "greenhouse"
    name = "Greenhouse"
    attribution_url = "https://www.greenhouse.com"
    starter_companies = [
        "gitlab", "stripe", "cloudflare", "datadog", "airbnb", "dropbox", "figma", "coinbase",
        "elastic", "grafanalabs", "mongodb", "twilio", "duolingo", "canonical",
    ]  # fmt: skip

    def board_url(self, token):
        return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"

    def jobs_in(self, data):
        return (data.get("jobs") or []) if isinstance(data, dict) else []

    def map(self, item):
        company = item["_company"]
        location = ((item.get("location") or {}).get("name") or "").strip()
        return JobData(
            external_id=f"{company['token']}:{item.get('id') or ''}",
            title=(item.get("title") or "").strip(),
            url=item.get("absolute_url") or "",
            apply_url=item.get("absolute_url") or "",
            company_name=(item.get("company_name") or company["name"] or company["token"]).strip(),
            location_raw=location,
            remote_type=remote_type_from_text(location),
            tags=[d.get("name", "") for d in item.get("departments") or [] if d.get("name")],
            description_html=html.unescape(item.get("content") or ""),  # sent HTML-escaped
            posted_at=to_datetime(item.get("first_published") or item.get("updated_at")),
            raw={k: v for k, v in item.items() if k != "content"},
        )


# --- Lever ----------------------------------------------------------------------------------


@register
class Lever(CompanyBoardSource):
    key = "lever"
    name = "Lever"
    attribution_url = "https://www.lever.co"
    starter_companies = [
        {"token": "palantir", "name": "Palantir"},
        {"token": "veeva", "name": "Veeva Systems"},
        {"token": "outreach", "name": "Outreach"},
        {"token": "sonatype", "name": "Sonatype"},
    ]

    def board_url(self, token):
        return f"https://api.lever.co/v0/postings/{token}?mode=json"

    def jobs_in(self, data):
        return data if isinstance(data, list) else []

    def map(self, item):
        company = item["_company"]
        cats = item.get("categories") or {}
        locations = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        workplace = str(item.get("workplaceType") or "").lower()
        salary = item.get("salaryRange") or {}
        smin, smax = to_decimal(salary.get("min")), to_decimal(salary.get("max"))
        description = "\n".join(
            [item.get("description") or ""]
            + [
                f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>"
                for x in item.get("lists") or []
            ]
            + [item.get("additional") or ""]
        )
        return JobData(
            external_id=f"{company['token']}:{item.get('id') or ''}",
            title=(item.get("text") or "").strip(),
            url=item.get("hostedUrl") or "",
            apply_url=item.get("applyUrl") or item.get("hostedUrl") or "",
            company_name=company["name"] or company["token"].title(),
            location_raw=", ".join(locations)[:300],
            remote_type=_WORKPLACE.get(workplace) or remote_type_from_text(" ".join(locations)),
            employment_type=employment_type(cats.get("commitment")),
            salary_min=smin,
            salary_max=smax,
            salary_currency=(salary.get("currency") or "")[:3] if (smin or smax) else "",
            salary_period=_lever_period(salary.get("interval")) if (smin or smax) else "",
            tags=[t for t in (cats.get("team"), cats.get("department")) if t],
            description_html=description,
            posted_at=to_datetime(int(item["createdAt"]) // 1000)
            if item.get("createdAt")
            else None,
            raw={
                k: v
                for k, v in item.items()
                if not k.startswith(("description", "additional", "lists", "opening"))
            },
        )


def _lever_period(interval) -> str:
    interval = str(interval or "").lower()
    for needle, period in (("year", "year"), ("month", "month"), ("hour", "hour")):
        if needle in interval:
            return period
    return ""


# --- Ashby ----------------------------------------------------------------------------------


@register
class Ashby(CompanyBoardSource):
    key = "ashby"
    name = "Ashby"
    attribution_url = "https://www.ashbyhq.com"
    starter_companies = [
        {"token": "notion", "name": "Notion"},
        {"token": "linear", "name": "Linear"},
        {"token": "ramp", "name": "Ramp"},
        {"token": "openai", "name": "OpenAI"},
        {"token": "posthog", "name": "PostHog"},
        {"token": "supabase", "name": "Supabase"},
        {"token": "replit", "name": "Replit"},
        {"token": "multiverse", "name": "Multiverse"},
    ]

    def board_url(self, token):
        return f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true"

    def jobs_in(self, data):
        jobs = (data.get("jobs") or []) if isinstance(data, dict) else []
        return [j for j in jobs if j.get("isListed", True)]

    def map(self, item):
        company = item["_company"]
        locations = [item.get("location") or ""] + [
            s.get("location", "") for s in item.get("secondaryLocations") or []
        ]
        locations = [loc for loc in locations if loc]
        workplace = str(item.get("workplaceType") or "").lower()
        remote = _WORKPLACE.get(workplace) or (
            RemoteType.REMOTE
            if item.get("isRemote")
            else remote_type_from_text(" ".join(locations))
        )
        smin, smax, currency, period = _ashby_salary(item.get("compensation") or {})
        comp = item.get("compensation") or {}
        return JobData(
            external_id=f"{company['token']}:{item.get('id') or ''}",
            title=(item.get("title") or "").strip(),
            url=item.get("jobUrl") or "",
            apply_url=item.get("applyUrl") or item.get("jobUrl") or "",
            company_name=company["name"] or company["token"].title(),
            location_raw=", ".join(locations)[:300],
            remote_type=remote,
            employment_type=employment_type(_split_camel(item.get("employmentType"))),
            salary_min=smin,
            salary_max=smax,
            salary_currency=currency,
            salary_period=period,
            salary_text=(comp.get("scrapeableCompensationSalarySummary") or "")[:200],
            tags=[t for t in (item.get("department"), item.get("team")) if t],
            description_html=item.get("descriptionHtml") or "",
            posted_at=to_datetime(item.get("publishedAt")),
            raw={k: v for k, v in item.items() if not k.startswith("description")},
        )


def _split_camel(value) -> str:
    """'FullTime' → 'Full Time', 'PartTime' → 'Part Time'."""
    return "".join(f" {c}" if c.isupper() else c for c in str(value or "")).strip()


def _ashby_salary(comp: dict):
    """First 'Salary' component of the first tier → (min, max, currency, period)."""
    for tier in comp.get("compensationTiers") or []:
        for part in tier.get("components") or []:
            if part.get("compensationType") != "Salary":
                continue
            smin, smax = to_decimal(part.get("minValue")), to_decimal(part.get("maxValue"))
            if not (smin or smax):
                continue
            interval = str(part.get("interval") or "").upper()
            period = (
                "year"
                if "YEAR" in interval
                else "month"
                if "MONTH" in interval
                else ("hour" if "HOUR" in interval else "")
            )
            return smin, smax, (part.get("currencyCode") or "")[:3], period
    return None, None, "", ""
