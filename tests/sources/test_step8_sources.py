from datetime import timedelta
from decimal import Decimal

import pytest
import responses
from django.utils import timezone

from apps.jobs.models import Job
from apps.sources.adapters import jobicy
from apps.sources.http import HttpClient
from apps.sources.ingest import ingest_source
from apps.sources.models import Source
from apps.sources.registry import get_adapter
from tests.factories import JobFactory
from tests.sources import fixtures

GH = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"
LEVER = "https://api.lever.co/v0/postings/{}?mode=json"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true"


@pytest.fixture
def client():
    return HttpClient(retries=0, backoff=0)


def fetch_all(key, client, config=None):
    adapter = get_adapter(key, config)
    adapter.page_delay = adapter.company_delay = 0
    return [adapter.map(item) for item in adapter.fetch(client, None)], adapter


class TestJobicy:
    @responses.activate
    def test_paginates_with_cursor(self, client):
        responses.add(responses.GET, jobicy.API_URL, json=fixtures.jobicy_page(range(3), "c2"))
        responses.add(responses.GET, jobicy.API_URL, json=fixtures.jobicy_page(range(3, 5)))
        jobs, _ = fetch_all("jobicy", client)
        assert len(jobs) == 5
        assert "cursor=c2" in responses.calls[1].request.url

    def test_map(self):
        job = get_adapter("jobicy").map(fixtures.jobicy_job(1))
        assert job.external_id == "5001"
        assert job.url == job.apply_url == "https://jobicy.com/jobs/5001-backend-engineer"
        assert job.company_name == "Umbrella Labs"
        assert job.location_raw == "Europe"
        assert job.remote_type == "remote"
        assert job.employment_type == "full_time"
        assert (job.salary_min, job.salary_max) == (Decimal("90000"), Decimal("110000"))
        assert (job.salary_currency, job.salary_period) == ("USD", "year")
        assert job.raw["seniority"] == "Senior"
        assert job.expires_at.year == 2099

    def test_map_without_salary(self):
        job = get_adapter("jobicy").map(fixtures.jobicy_job(2, salaryMin=None, salaryMax=None))
        assert job.salary_currency == job.salary_period == ""


class TestGreenhouse:
    @responses.activate
    def test_fetch_and_map(self, client):
        responses.add(responses.GET, GH.format("hooli"), json=fixtures.GREENHOUSE)
        jobs, adapter = fetch_all("greenhouse", client, {"companies": ["hooli"]})
        sre, office = jobs
        assert sre.external_id == "hooli:111"
        assert sre.url == sre.apply_url == "https://job-boards.greenhouse.io/hooli/jobs/111"
        assert sre.company_name == "Hooli"
        assert sre.remote_type == "remote"
        assert sre.description_html == "<p>Run <b>Kubernetes</b>.</p>"  # unescaped
        assert sre.tags == ["Infrastructure"]
        assert "content" not in sre.raw
        assert office.remote_type == "onsite"
        assert adapter.fetch_errors == []

    @responses.activate
    def test_one_company_failing_does_not_stop_the_rest(self, client):
        responses.add(responses.GET, GH.format("gone"), status=404, json={"error": "not found"})
        responses.add(responses.GET, GH.format("hooli"), json=fixtures.GREENHOUSE)
        jobs, adapter = fetch_all("greenhouse", client, {"companies": ["gone", "hooli"]})
        assert len(jobs) == 2
        assert adapter.fetch_errors and adapter.fetch_errors[0].startswith("gone:")

    @responses.activate
    def test_all_companies_failing_is_a_source_error(self, client):
        from apps.sources.base import SourceError

        responses.add(responses.GET, GH.format("gone"), status=404, json={})
        with pytest.raises(SourceError, match="every company board failed"):
            fetch_all("greenhouse", client, {"companies": ["gone"]})

    def test_starter_list_and_config_entries(self):
        assert len(get_adapter("greenhouse").companies()) >= 10
        cfg = {"companies": ["a", {"token": "b", "name": "Bee"}, {"name": "no token"}]}
        assert get_adapter("lever", cfg).companies() == [
            {"token": "a", "name": ""},
            {"token": "b", "name": "Bee"},
        ]


class TestLever:
    @responses.activate
    def test_fetch_and_map(self, client):
        responses.add(responses.GET, LEVER.format("pied"), json=fixtures.LEVER)
        cfg = {"companies": [{"token": "pied", "name": "Pied Piper"}]}
        (job,), _ = fetch_all("lever", client, cfg)
        assert job.external_id == "pied:aaaa-1111"
        assert job.company_name == "Pied Piper"
        assert job.url == "https://jobs.lever.co/pied/aaaa-1111"
        assert job.apply_url == "https://jobs.lever.co/pied/aaaa-1111/apply"
        assert job.location_raw == "Berlin, Munich"
        assert job.remote_type == "hybrid"
        assert job.employment_type == "full_time"
        assert (job.salary_min, job.salary_currency, job.salary_period) == (
            Decimal("70000"), "EUR", "year",
        )  # fmt: skip
        assert "Airflow" in job.description_html and "Visa support" in job.description_html
        assert job.posted_at.year == 2026


class TestAshby:
    @responses.activate
    def test_fetch_and_map(self, client):
        responses.add(responses.GET, ASHBY.format("vandelay"), json=fixtures.ASHBY)
        cfg = {"companies": [{"token": "vandelay", "name": "Vandelay"}]}
        jobs, _ = fetch_all("ashby", client, cfg)
        assert len(jobs) == 1  # unlisted job dropped
        job = jobs[0]
        assert job.external_id == "vandelay:bbbb-2222"
        assert job.location_raw == "Europe, United Kingdom"
        assert job.remote_type == "remote"
        assert job.employment_type == "full_time"
        assert (job.salary_min, job.salary_max) == (Decimal("92000"), Decimal("126000"))
        assert (job.salary_currency, job.salary_period) == ("GBP", "year")
        assert job.salary_text == "£92K - £126K"
        assert job.apply_url.endswith("/application")


@pytest.mark.django_db
class TestCompleteListings:
    @responses.activate
    def test_jobs_missing_from_a_board_are_closed(self, client):
        source = Source.objects.get(key="greenhouse")
        source.config = {"companies": ["hooli"]}
        source.save()
        old = JobFactory(source=source, external_id="hooli:999")
        responses.add(responses.GET, GH.format("hooli"), json=fixtures.GREENHOUSE)
        result = ingest_source("greenhouse", client=client)
        assert (result.status, result.created, result.closed) == ("done", 2, 1)
        old.refresh_from_db()
        assert not old.is_active
        sre = Job.objects.get(external_id="hooli:111")
        assert sre.is_active and sre.regions == ["Netherlands"]

    @responses.activate
    def test_nothing_closed_when_a_board_failed(self, client):
        source = Source.objects.get(key="greenhouse")
        source.config = {"companies": ["gone", "hooli"]}
        source.save()
        old = JobFactory(source=source, external_id="hooli:999")
        responses.add(responses.GET, GH.format("gone"), status=500, json={})
        responses.add(responses.GET, GH.format("hooli"), json=fixtures.GREENHOUSE)
        result = ingest_source("greenhouse", client=client)
        assert result.status == "done" and result.closed == 0
        assert "1 board(s) failed" in result.reason
        old.refresh_from_db()
        assert old.is_active

    @responses.activate
    def test_feeds_are_not_complete_listings(self, client):
        source = Source.objects.get(key="jobicy")
        old = JobFactory(
            source=source, external_id="1", last_seen_at=timezone.now() - timedelta(days=1)
        )
        responses.add(responses.GET, jobicy.API_URL, json=fixtures.jobicy_page(range(2)))
        get_adapter("jobicy").page_delay = 0
        result = ingest_source("jobicy", client=client)
        assert result.created == 2 and result.closed == 0
        old.refresh_from_db()
        assert old.is_active
