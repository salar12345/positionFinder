from datetime import timedelta
from io import StringIO

import pytest
import responses
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone

from apps.jobs.models import Job
from apps.sources.adapters import himalayas, remoteok
from apps.sources.http import HttpClient
from apps.sources.ingest import ingest_source
from apps.sources.models import Source
from apps.sources.tasks import fetch_all_sources
from tests.sources import fixtures

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(himalayas.Himalayas, "page_delay", 0)
    cache.clear()


def ingest(key, **kwargs):
    return ingest_source(key, client=HttpClient(retries=0, backoff=0), **kwargs)


@responses.activate
def test_creates_then_updates_without_duplicates():
    responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)

    first = ingest("remoteok")
    assert (first.status, first.fetched, first.created, first.skipped) == ("done", 3, 2, 1)
    assert Job.objects.filter(source__key="remoteok").count() == 2

    second = ingest("remoteok", force=True)
    assert (second.created, second.updated) == (0, 2)
    assert Job.objects.filter(source__key="remoteok").count() == 2

    source = Source.objects.get(key="remoteok")
    assert source.last_success_at and source.last_fetch_at and source.last_error == ""


@responses.activate
def test_update_refreshes_fields_and_reactivates():
    responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
    ingest("remoteok")
    job = Job.objects.get(external_id="1001")
    old_seen = job.last_seen_at
    Job.objects.filter(pk=job.pk).update(is_active=False, title="Old title")

    ingest("remoteok", force=True)
    job.refresh_from_db()
    assert job.is_active and job.title == "Senior Python Engineer"
    assert job.last_seen_at > old_seen
    assert job.first_seen_at <= old_seen


@responses.activate
def test_expired_jobs_are_stored_inactive():
    page = fixtures.himalayas_page([1, 2])
    page["jobs"][1]["expiryDate"] = 1_000_000_000  # 2001
    responses.add(responses.GET, himalayas.API_URL, json=page)
    ingest("himalayas")
    assert Job.objects.get(external_id__endswith="backend-1").is_active
    assert not Job.objects.get(external_id__endswith="backend-2").is_active


@responses.activate
def test_politeness_interval_and_force():
    responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
    assert ingest("remoteok").status == "done"

    again = ingest("remoteok")
    assert again.status == "skipped" and "ago" in again.reason
    assert len(responses.calls) == 1

    Source.objects.filter(key="remoteok").update(last_fetch_at=timezone.now() - timedelta(hours=2))
    assert ingest("remoteok").status == "done"


def test_disabled_source_is_skipped():
    result = ingest("remotive")
    assert result.status == "disabled"


def test_lock_prevents_parallel_fetches():
    cache.add("sources:ingest-lock:remoteok", "1")
    assert ingest("remoteok").reason == "a fetch is already running"


@responses.activate
def test_failure_is_recorded_and_other_sources_still_work():
    responses.add(responses.GET, remoteok.API_URL, status=500)
    responses.add(responses.GET, himalayas.API_URL, json=fixtures.himalayas_page([1]))

    failed = ingest("remoteok")
    ok = ingest("himalayas")

    assert failed.status == "failed" and "500" in failed.reason
    assert "500" in Source.objects.get(key="remoteok").last_error
    assert ok.status == "done" and ok.created == 1
    assert not cache.get("sources:ingest-lock:remoteok")  # lock released after failure


@responses.activate
def test_dry_run_saves_nothing():
    responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
    result = ingest("remoteok", dry_run=True)
    assert len(result.jobs) == 2
    assert not Job.objects.exists()
    assert Source.objects.get(key="remoteok").last_fetch_at is None


@responses.activate
def test_long_values_are_truncated():
    item = fixtures.himalayas_job(1, title="T" * 500, companyName="C" * 500)
    responses.add(responses.GET, himalayas.API_URL, json={"jobs": [item], "nextCursor": None})
    ingest("himalayas")
    job = Job.objects.get()
    assert len(job.title) == 300 and len(job.company_name) == 300


@responses.activate
def test_management_command(monkeypatch):
    responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
    out = StringIO()
    call_command("fetch_jobs", "--source", "remoteok", "--dry-run", stdout=out)
    assert "remoteok   done" in out.getvalue()
    assert "Senior Python Engineer | Acme Rockets" in out.getvalue()


def test_fetch_all_queues_only_enabled_sources(monkeypatch):
    queued = []
    monkeypatch.setattr(
        "apps.sources.tasks.fetch_source.delay", lambda key, force=False: queued.append(key)
    )
    assert sorted(fetch_all_sources()) == [
        "ashby",
        "greenhouse",
        "himalayas",
        "jobicy",
        "lever",
        "remoteok",
    ]
    assert sorted(queued) == ["ashby", "greenhouse", "himalayas", "jobicy", "lever", "remoteok"]
