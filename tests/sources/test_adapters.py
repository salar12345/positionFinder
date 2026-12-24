from datetime import UTC, datetime
from decimal import Decimal

import pytest
import responses
from responses import matchers

from apps.sources.adapters import himalayas, remoteok, remotive
from apps.sources.base import JobData, SkipItem, SourceQuery, to_datetime, to_decimal
from apps.sources.http import HttpClient
from apps.sources.registry import adapter_keys, get_adapter
from tests.sources import fixtures


@pytest.fixture
def client():
    return HttpClient(retries=0, backoff=0)


def test_registry():
    assert adapter_keys() == [
        "ashby", "greenhouse", "himalayas", "jobicy", "lever", "remoteok", "remotive",
    ]  # fmt: skip
    assert get_adapter("himalayas", {"max_items": 40, "min_interval_minutes": 5}).max_items == 40
    with pytest.raises(KeyError):
        get_adapter("nope")


class TestRemoteOK:
    @responses.activate
    def test_fetch_skips_legal_notice(self, client):
        responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
        items = list(get_adapter("remoteok").fetch(client, SourceQuery()))
        assert [i["id"] for i in items] == ["1001", "1002", "1003"]

    def test_map(self):
        job = get_adapter("remoteok").map(fixtures.REMOTEOK[1])
        assert job.external_id == "1001"
        assert job.title == "Senior Python Engineer"
        assert job.company_name == "Acme Rockets"
        assert job.remote_type == "remote"
        assert (job.salary_min, job.salary_max) == (Decimal("90000"), Decimal("120000"))
        assert (job.salary_currency, job.salary_period) == ("USD", "year")
        assert job.tags == ["python", "django", "backend"]
        assert job.posted_at == datetime(2026, 12, 23, 6, 0, 22, tzinfo=UTC)
        assert job.url.startswith("https://remoteok.com/")

    def test_zero_salary_means_unknown(self):
        job = get_adapter("remoteok").map(fixtures.REMOTEOK[2])
        assert job.salary_min is None and job.salary_currency == ""
        assert job.apply_url == job.url

    def test_item_without_title_is_skipped(self):
        with pytest.raises(SkipItem):
            get_adapter("remoteok").map(fixtures.REMOTEOK[3])


class TestHimalayas:
    @pytest.fixture(autouse=True)
    def no_delay(self, monkeypatch):
        monkeypatch.setattr(himalayas.Himalayas, "page_delay", 0)

    @responses.activate
    def test_follows_cursor_and_respects_cap(self, client):
        responses.add(
            responses.GET,
            himalayas.API_URL,
            json=fixtures.himalayas_page(range(0, 20), next_cursor="c2"),
            match=[matchers.query_param_matcher({"limit": "20"})],
        )
        responses.add(
            responses.GET,
            himalayas.API_URL,
            json=fixtures.himalayas_page(range(20, 40), next_cursor="c3"),
            match=[matchers.query_param_matcher({"limit": "20", "cursor": "c2"})],
        )
        adapter = get_adapter("himalayas", {"max_items": 30})
        items = list(adapter.fetch(client, SourceQuery()))
        assert len(items) == 30
        assert len(responses.calls) == 2  # never asked for the third page

    @responses.activate
    def test_stops_when_no_next_cursor(self, client):
        responses.add(responses.GET, himalayas.API_URL, json=fixtures.himalayas_page(range(5)))
        assert len(list(get_adapter("himalayas").fetch(client, SourceQuery()))) == 5

    def test_map(self):
        job = get_adapter("himalayas").map(fixtures.himalayas_job(7))
        assert (
            job.external_id == job.url == "https://himalayas.app/companies/initech/jobs/backend-7"
        )
        assert job.apply_url.endswith("backend-7?utm_source=api")  # kept unchanged
        assert job.location_raw == "Germany, Netherlands"
        assert job.employment_type == "full_time"
        assert (job.salary_min, job.salary_max) == (Decimal("80000"), Decimal("110000"))
        assert (job.salary_currency, job.salary_period) == ("USD", "year")
        assert job.posted_at == datetime.fromtimestamp(1798000000, tz=UTC)
        assert job.expires_at.year == 2100
        assert job.tags == ["Backend-Engineer", "Software-Engineer"]

    def test_worldwide_and_no_salary(self):
        item = fixtures.himalayas_job(1, locationRestrictions=[], minSalary=None, maxSalary=None)
        job = get_adapter("himalayas").map(item)
        assert job.location_raw == "Worldwide"
        assert job.salary_currency == "" and job.salary_period == ""


class TestRemotive:
    @responses.activate
    def test_fetch_and_map(self, client):
        responses.add(responses.GET, remotive.API_URL, json=fixtures.REMOTIVE)
        adapter = get_adapter("remotive")
        items = list(adapter.fetch(client, SourceQuery()))
        job = adapter.map(items[0])
        assert job.employment_type == "contract"
        assert job.salary_text == "$70k - $90k"
        assert job.posted_at.tzinfo is not None
        with pytest.raises(SkipItem):
            adapter.map(items[1])


class TestHelpers:
    @pytest.mark.parametrize(
        "value,expected",
        [("78000", Decimal("78000")), (0, None), ("0", None), (None, None), ("n/a", None)],
    )
    def test_to_decimal(self, value, expected):
        assert to_decimal(value) == expected

    def test_to_datetime(self):
        assert to_datetime("2026-12-18T17:17:18").tzinfo is not None
        assert to_datetime("1798000000") == datetime.fromtimestamp(1798000000, tz=UTC)
        assert to_datetime("garbage") is None and to_datetime("") is None

    def test_inverted_salary_range_is_fixed(self):
        job = JobData(external_id="1", title="t", url="u", salary_min=10, salary_max=5)
        assert (job.salary_min, job.salary_max) == (5, 10)
