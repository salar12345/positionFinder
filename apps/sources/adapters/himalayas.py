"""Himalayas — https://himalayas.app/jobs/api (docs: https://himalayas.app/api)

Newest-first feed of remote jobs, 20 per page, paginated with `cursor`. No key needed.
Terms: show a visible link to himalayas.app and say the data is sourced from Himalayas;
use `applicationLink` unchanged for Apply; remove expired jobs; don't pass jobs on to
other job boards, Google Jobs or LinkedIn.
"""

import time
from datetime import timedelta

from apps.core.choices import RemoteType

from ..base import (
    JobData,
    JobSource,
    as_list,
    employment_type,
    to_datetime,
    to_decimal,
)
from ..registry import register

API_URL = "https://himalayas.app/jobs/api"
PAGE_SIZE = 20  # the API's maximum
_PERIODS = {"annual": "year", "yearly": "year", "monthly": "month", "hourly": "hour"}


@register
class Himalayas(JobSource):
    key = "himalayas"
    name = "Himalayas"
    attribution_url = "https://himalayas.app"
    min_interval = timedelta(hours=2)  # their browse responses are cached ~2 h
    max_items = 2000
    page_delay = 1.0  # seconds between pages (unkeyed limit is 60 requests/minute)

    def fetch(self, client, query):
        cursor = None
        yielded = 0
        while yielded < self.max_items:
            params = {"limit": PAGE_SIZE}
            if cursor:
                params["cursor"] = cursor
            data = client.get_json(API_URL, params=params)
            jobs = data.get("jobs") or [] if isinstance(data, dict) else []
            for item in jobs:
                if yielded >= self.max_items:
                    return
                yield item
                yielded += 1
            cursor = data.get("nextCursor") if isinstance(data, dict) else None
            if not jobs or not cursor:
                return
            if self.page_delay:
                time.sleep(self.page_delay)

    def map(self, item):
        url = item.get("guid") or ""
        currency = (item.get("currency") or "").upper()
        salary_min = to_decimal(item.get("minSalary"))
        salary_max = to_decimal(item.get("maxSalary"))
        has_salary = bool(salary_min or salary_max)
        locations = as_list(item.get("locationRestrictions"))
        return JobData(
            external_id=url,
            title=(item.get("title") or "").strip(),
            url=url,
            apply_url=item.get("applicationLink") or url,
            company_name=(item.get("companyName") or "").strip(),
            location_raw=", ".join(locations) if locations else "Worldwide",
            remote_type=RemoteType.REMOTE,
            employment_type=employment_type(item.get("employmentType")),
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=currency if has_salary and len(currency) == 3 else "",
            salary_period=_PERIODS.get((item.get("salaryPeriod") or "").lower(), "")
            if has_salary
            else "",
            tags=as_list(item.get("categories")),
            description_html=item.get("description") or "",
            posted_at=to_datetime(item.get("pubDate")),
            expires_at=to_datetime(item.get("expiryDate")),
            raw=item,
        )
