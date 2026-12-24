"""Remote OK — https://remoteok.com/api

One call returns the latest ~100 jobs (no search). The first array element is a legal
notice, not a job. Terms: link back to the Remote OK job URL (followed link) and name
"Remote OK" as the source; don't use their logo.
"""

from datetime import timedelta

from apps.core.choices import RemoteType

from ..base import JobData, JobSource, SkipItem, as_list, to_datetime, to_decimal
from ..registry import register

API_URL = "https://remoteok.com/api"


@register
class RemoteOK(JobSource):
    key = "remoteok"
    name = "Remote OK"
    attribution_url = "https://remoteok.com"
    min_interval = timedelta(hours=1)
    max_items = 500

    def fetch(self, client, query):
        data = client.get_json(API_URL)
        if not isinstance(data, list):
            return
        jobs = [item for item in data if isinstance(item, dict) and item.get("id")]
        yield from jobs[: self.max_items]

    def map(self, item):
        salary_min = to_decimal(item.get("salary_min"))
        salary_max = to_decimal(item.get("salary_max"))
        if not item.get("url"):
            raise SkipItem("no url")
        return JobData(
            external_id=str(item.get("id", "")),
            title=(item.get("position") or "").strip(),
            url=item["url"],
            apply_url=item.get("apply_url") or item["url"],
            company_name=(item.get("company") or "").strip(),
            location_raw=(item.get("location") or "").strip(),
            remote_type=RemoteType.REMOTE,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency="USD" if (salary_min or salary_max) else "",
            salary_period="year" if (salary_min or salary_max) else "",
            tags=as_list(item.get("tags")),
            description_html=item.get("description") or "",
            posted_at=to_datetime(item.get("date")) or to_datetime(item.get("epoch")),
            raw=item,
        )
