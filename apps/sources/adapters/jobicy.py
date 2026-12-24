"""Jobicy — https://jobicy.com/api/jobs (docs: https://jobi.cy/apidocs)

Newest-first feed of remote jobs, up to 100 per page, paginated with `cursor`. No key.
Terms (from the API's own notice): credit Jobicy with a direct link to the source, and
make every Apply button go to the original job URL from the feed. No logos used.
"""

import time
from datetime import timedelta

from apps.core.choices import RemoteType

from ..base import JobData, JobSource, as_list, employment_type, to_datetime, to_decimal
from ..registry import register

API_URL = "https://jobicy.com/api/jobs"
PAGE_SIZE = 100
_PERIODS = {"yearly": "year", "annual": "year", "monthly": "month", "hourly": "hour"}


@register
class Jobicy(JobSource):
    key = "jobicy"
    name = "Jobicy"
    attribution_url = "https://jobicy.com"
    min_interval = timedelta(hours=2)
    max_items = 1000
    page_delay = 1.0

    def fetch(self, client, query):
        cursor, yielded = None, 0
        while yielded < self.max_items:
            params = {"count": PAGE_SIZE}
            if cursor:
                params["cursor"] = cursor
            data = client.get_json(API_URL, params=params)
            jobs = (data.get("jobs") or []) if isinstance(data, dict) else []
            for item in jobs:
                if yielded >= self.max_items:
                    return
                yield item
                yielded += 1
            cursor = data.get("nextCursor") if isinstance(data, dict) else None
            if not jobs or not cursor or not data.get("hasMore"):
                return
            if self.page_delay:
                time.sleep(self.page_delay)

    def map(self, item):
        salary_min, salary_max = (
            to_decimal(item.get("salaryMin")),
            to_decimal(item.get("salaryMax")),
        )
        has_salary = bool(salary_min or salary_max)
        period = str(item.get("salaryPeriod") or "").lower()
        return JobData(
            external_id=str(item.get("id") or ""),
            title=(item.get("jobTitle") or "").strip(),
            url=item.get("url") or "",
            apply_url=item.get("url") or "",  # their rule: apply via the original job URL
            company_name=(item.get("companyName") or "").strip(),
            location_raw=(item.get("jobGeo") or "").strip(),
            remote_type=RemoteType.REMOTE,
            employment_type=employment_type(" ".join(as_list(item.get("jobType")))),
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=(item.get("salaryCurrency") or "").upper()[:3] if has_salary else "",
            salary_period=_PERIODS.get(period, "") if has_salary else "",
            tags=as_list(item.get("jobIndustry")),
            description_html=item.get("jobDescription") or "",
            posted_at=to_datetime(item.get("pubDate")),
            expires_at=to_datetime(item.get("expiryDate")),
            raw={**item, "seniority": item.get("jobLevel")},
        )
