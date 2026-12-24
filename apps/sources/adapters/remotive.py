"""Remotive — https://remotive.com/api/remote-jobs

DISABLED by default (Step 4 decision): the public API currently returns only ~12 jobs, and
its terms say showing their jobs "in order to collect signups/email addresses" breaches
them — our app requires an account. Terms also ask for at most ~4 calls per day.
"""

from datetime import timedelta

from apps.core.choices import RemoteType

from ..base import JobData, JobSource, as_list, employment_type, to_datetime
from ..registry import register

API_URL = "https://remotive.com/api/remote-jobs"


@register
class Remotive(JobSource):
    key = "remotive"
    name = "Remotive"
    attribution_url = "https://remotive.com"
    min_interval = timedelta(hours=6)
    max_items = 500

    def fetch(self, client, query):
        data = client.get_json(API_URL)
        jobs = data.get("jobs") or [] if isinstance(data, dict) else []
        yield from jobs[: self.max_items]

    def map(self, item):
        url = item.get("url") or ""
        return JobData(
            external_id=str(item.get("id") or ""),
            title=(item.get("title") or "").strip(),
            url=url,
            apply_url=url,
            company_name=(item.get("company_name") or "").strip(),
            location_raw=(item.get("candidate_required_location") or "").strip(),
            remote_type=RemoteType.REMOTE,
            employment_type=employment_type(item.get("job_type")),
            salary_text=(item.get("salary") or "").strip()[:100],
            tags=as_list(item.get("tags")),
            description_html=item.get("description") or "",
            posted_at=to_datetime(item.get("publication_date")),
            raw=item,
        )
