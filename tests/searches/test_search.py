from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.searches import services
from apps.searches.models import SearchRequest, SearchResult, SourceRun
from apps.sources.ingest import IngestResult
from apps.sources.models import Source
from tests.factories import JobFactory, ProfileFactory, SearchRequestFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def sources(db):
    """The two seeded, enabled sources; both fresh."""
    now = timezone.now()
    Source.objects.exclude(key__in=["remoteok", "himalayas"]).update(enabled=False)
    Source.objects.filter(key__in=["remoteok", "himalayas"]).update(
        enabled=True, last_success_at=now, last_fetch_at=now
    )
    return {s.key: s for s in Source.objects.filter(enabled=True)}


@pytest.fixture
def profile(user):
    return ProfileFactory(user=user)


@pytest.fixture
def jobs(sources):
    """A good match, a weak match and a non-match spread over both sources."""
    good = JobFactory(
        source=sources["remoteok"],
        title="Senior Backend Engineer",
        title_canonical="Backend Engineer",
        seniority="senior",
        skills=["python", "django", "postgresql"],
        regions=["Europe"],
        apply_url="https://apply.example.com/1?ref=board",
    )
    weak = JobFactory(
        source=sources["himalayas"],
        title="Data Engineer",
        title_canonical="Data Engineer",
        skills=["python", "spark"],
        regions=["Worldwide"],
        remote_type="hybrid",
    )
    JobFactory(
        source=sources["himalayas"],
        title="Account Executive",
        title_canonical="Account Executive",
        skills=[],
        description="Sell things.",
    )
    return good, weak


@pytest.fixture
def no_fetch(monkeypatch):
    """Record (and fake) synchronous and background fetches: tests never touch the network."""
    calls = {"sync": [], "background": []}

    def fake_ingest(key, **kw):
        calls["sync"].append(key)
        return IngestResult(source=key, fetched=0)

    monkeypatch.setattr(services, "ingest_source", fake_ingest)
    monkeypatch.setattr(
        "apps.sources.tasks.fetch_source.delay", lambda key, **kw: calls["background"].append(key)
    )
    return calls


@pytest.fixture
def logged_in(client, user):
    client.force_login(user)
    return client


def run(user, filters=None, capture=None):
    """Start a search and run its task (eagerly, after commit)."""
    with capture(execute=True):
        search, created = services.start_search(user, filters)
    search.refresh_from_db()
    return search, created


# --- start_search ---------------------------------------------------------------------------


class TestStartSearch:
    def test_profile_must_have_something(self, user, sources):
        ProfileFactory(user=user, titles=[], skills=[], description="too short")
        with pytest.raises(ValidationError, match="Add at least"):
            services.start_search(user)

    def test_description_alone_is_enough(self, user, sources, no_fetch):
        ProfileFactory(user=user, titles=[], skills=[], description="x" * 30)
        search, created = services.start_search(user)
        assert created

    def test_creates_snapshot_runs_and_cleans_filters(self, user, profile, sources):
        search, created = services.start_search(
            user, {"remote_only": "on", "posted_within_days": "7", "sources": ["remoteok"]}
        )
        assert created and search.status == SearchRequest.Status.PENDING
        assert search.profile_snapshot["titles"] == ["Backend Engineer"]
        assert search.filters == {
            "remote_only": True,
            "posted_within_days": 7,
            "sources": ["remoteok"],
            "min_score": 20,
        }
        assert [r.source.key for r in search.source_runs.all()] == ["remoteok"]

    @pytest.mark.parametrize(
        "filters",
        [{"posted_within_days": 3}, {"sources": ["remotive"]}, {"min_score": 150}],
    )
    def test_rejects_bad_filters(self, user, profile, sources, filters):
        with pytest.raises(ValidationError):
            services.start_search(user, filters)

    def test_reuses_a_running_search(self, user, profile, sources):
        first, _ = services.start_search(user)
        second, created = services.start_search(user)
        assert not created and second == first

    def test_old_running_search_is_not_reused(self, user, profile, sources):
        old = SearchRequestFactory(user=user, profile=profile, status="running")
        SearchRequest.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(minutes=10)
        )
        _, created = services.start_search(user)
        assert created
        old.refresh_from_db()
        assert services.is_stale(old)

    def test_keeps_only_recent_searches(self, user, profile, sources, monkeypatch):
        monkeypatch.setattr(services, "KEEP_SEARCHES", 3)
        for _ in range(4):
            SearchRequestFactory(user=user, profile=profile, status="done")
        services.start_search(user)
        assert SearchRequest.objects.for_user(user).count() == 3


# --- execution --------------------------------------------------------------------------------


class TestExecuteSearch:
    def test_ranks_and_stores_results(
        self, user, profile, jobs, no_fetch, django_capture_on_commit_callbacks
    ):
        good, weak = jobs
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        assert search.status == SearchRequest.Status.DONE
        assert search.started_at and search.finished_at
        results = list(search.results.order_by("rank"))
        assert [r.job for r in results] == [good, weak]
        top = results[0]
        assert top.rank == 1 and top.score > results[1].score
        assert top.matched_skills == ["python", "django", "postgresql"]
        assert top.score_breakdown["location"]["eligible"] is True
        runs = {r.source.key: r for r in search.source_runs.select_related("source")}
        assert all(r.status == SourceRun.Status.DONE and r.from_cache for r in runs.values())
        assert runs["himalayas"].jobs_fetched == 2
        assert no_fetch == {"sync": [], "background": []}

    def test_filters_apply(self, user, profile, jobs, no_fetch, django_capture_on_commit_callbacks):
        search, _ = run(user, {"remote_only": True}, capture=django_capture_on_commit_callbacks)
        assert [r.job for r in search.results.all()] == [jobs[0]]

    def test_empty_source_is_fetched_now(
        self, user, profile, sources, no_fetch, django_capture_on_commit_callbacks
    ):
        JobFactory(source=sources["remoteok"])
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        assert no_fetch["sync"] == ["himalayas"]
        himalayas = search.source_runs.get(source__key="himalayas")
        assert himalayas.status == SourceRun.Status.DONE and not himalayas.from_cache

    def test_stale_source_refreshes_in_background(
        self, user, profile, jobs, sources, no_fetch, django_capture_on_commit_callbacks
    ):
        Source.objects.filter(key="remoteok").update(
            last_success_at=timezone.now() - timedelta(days=2)
        )
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        assert no_fetch["background"] == ["remoteok"]
        assert search.results.count() == 2  # still answered from stored jobs

    def test_failed_source_gives_partial(
        self, user, profile, sources, monkeypatch, django_capture_on_commit_callbacks
    ):
        JobFactory(source=sources["remoteok"], skills=["python"])
        monkeypatch.setattr(
            services,
            "ingest_source",
            lambda key, **kw: IngestResult(source=key, status="failed", reason="HTTP 503"),
        )
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        assert search.status == SearchRequest.Status.PARTIAL
        failed = search.source_runs.get(source__key="himalayas")
        assert failed.status == SourceRun.Status.FAILED and failed.error == "HTTP 503"
        assert search.results.count() == 1

    def test_unexpected_error_marks_failed(
        self, user, profile, jobs, no_fetch, monkeypatch, django_capture_on_commit_callbacks
    ):
        def boom(*a, **kw):
            raise RuntimeError("kaput")

        monkeypatch.setattr(services, "rank_jobs", boom)
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        assert search.status == SearchRequest.Status.FAILED
        assert "kaput" in search.error

    def test_finished_or_deleted_search_is_ignored(self, user, profile):
        done = SearchRequestFactory(user=user, profile=profile, status="done")
        assert services.execute_search(done.pk).status == "done"
        assert services.execute_search(999999) is None


# --- web pages --------------------------------------------------------------------------------


class TestPages:
    def test_requires_login(self, client):
        assert client.get(reverse("searches:list")).status_code == 302

    def test_list_and_start(
        self, logged_in, user, profile, jobs, no_fetch, django_capture_on_commit_callbacks
    ):
        page = logged_in.get(reverse("searches:list"))
        assert page.status_code == 200 and b"Remote OK" in page.content
        with django_capture_on_commit_callbacks(execute=True):
            response = logged_in.post(reverse("searches:list"), {"min_score": "20"})
        search = SearchRequest.objects.get(user=user)
        assert response["Location"] == reverse("searches:detail", args=[search.pk])

        detail = logged_in.get(response["Location"])
        html = detail.content.decode()
        assert "Senior Backend Engineer" in html
        assert 'via <a href="https://jobs.example.com/' in html
        assert 'href="https://apply.example.com/1?ref=board"' in html  # apply URL unchanged
        assert "JobPosting" not in html

    def test_empty_profile_redirects_to_profile(self, logged_in, user, sources):
        ProfileFactory(user=user, titles=[], skills=[], description="")
        response = logged_in.post(reverse("searches:list"), {})
        assert response["Location"] == reverse("resumes:profile")

    def test_detail_filters_and_pagination(self, logged_in, user, profile, jobs, no_fetch,
                                           django_capture_on_commit_callbacks):  # fmt: skip
        search, _ = run(user, capture=django_capture_on_commit_callbacks)
        url = reverse("searches:detail", args=[search.pk])
        assert "Data Engineer" not in logged_in.get(url, {"q": "backend"}).content.decode()
        assert (
            "Senior Backend" not in logged_in.get(url, {"remote_type": "hybrid"}).content.decode()
        )
        assert b"No results match" in logged_in.get(url, {"min_score": "101"}).content
        assert logged_in.get(url, {"page": "99", "min_score": "x"}).status_code == 200

    def test_status_polling(self, logged_in, user, profile):
        search = SearchRequestFactory(user=user, profile=profile, status="running")
        url = reverse("searches:status", args=[search.pk])
        assert b"Searching" in logged_in.get(url).content
        SearchRequest.objects.filter(pk=search.pk).update(status="done")
        assert logged_in.get(url)["HX-Refresh"] == "true"

    def test_other_users_search_is_404(self, logged_in):
        other = SearchRequestFactory(user=UserFactory())
        for name in ("detail", "status"):
            assert logged_in.get(reverse(f"searches:{name}", args=[other.pk])).status_code == 404
        assert logged_in.post(reverse("searches:delete", args=[other.pk])).status_code == 404

    def test_delete(self, logged_in, user, profile):
        search = SearchRequestFactory(user=user, profile=profile)
        logged_in.post(reverse("searches:delete", args=[search.pk]))
        assert not SearchRequest.objects.filter(pk=search.pk).exists()


# --- API ---------------------------------------------------------------------------------------


class TestAPI:
    def test_requires_auth(self, api_client):
        assert api_client.get("/api/v1/searches/").status_code == 401

    def test_create_poll_results(self, api_client, user, profile, jobs, no_fetch,
                                 django_capture_on_commit_callbacks):  # fmt: skip
        api_client.force_authenticate(user)
        with django_capture_on_commit_callbacks(execute=True):
            response = api_client.post("/api/v1/searches/", {"min_score": 10}, format="json")
        assert response.status_code == 201
        search_id = response.data["id"]

        detail = api_client.get(f"/api/v1/searches/{search_id}/").data
        assert detail["status"] == "done"
        assert detail["result_count"] == 2
        assert {r["source"] for r in detail["source_runs"]} == {"remoteok", "himalayas"}

        results = api_client.get(detail["results_url"]).data
        assert results["count"] == 2
        top = results["results"][0]
        assert top["rank"] == 1
        assert top["job"]["apply_url"] == "https://apply.example.com/1?ref=board"
        assert top["job"]["source"] == "Remote OK"
        assert set(top["score_breakdown"]) >= {"skills", "title", "text", "seniority"}

        hybrid = api_client.get(detail["results_url"], {"remote_type": "hybrid"}).data
        assert [r["job"]["title"] for r in hybrid["results"]] == ["Data Engineer"]

    def test_running_search_returns_200(self, api_client, user, profile, sources):
        api_client.force_authenticate(user)
        assert api_client.post("/api/v1/searches/", {}, format="json").status_code == 201
        assert api_client.post("/api/v1/searches/", {}, format="json").status_code == 200

    def test_validation_errors(self, api_client, user, sources):
        api_client.force_authenticate(user)
        ProfileFactory(user=user, titles=[], skills=[], description="")
        response = api_client.post("/api/v1/searches/", {}, format="json")
        assert response.status_code == 400
        assert "Add at least" in str(response.data)
        bad = api_client.post("/api/v1/searches/", {"posted_within_days": 3}, format="json")
        assert bad.status_code == 400

    def test_list_delete_and_isolation(self, api_client, user, profile):
        mine = SearchRequestFactory(user=user, profile=profile)
        other = SearchRequestFactory(user=UserFactory())
        api_client.force_authenticate(user)
        listed = api_client.get("/api/v1/searches/").data
        assert [s["id"] for s in listed["results"]] == [mine.pk]
        assert api_client.get(f"/api/v1/searches/{other.pk}/").status_code == 404
        assert api_client.get(f"/api/v1/searches/{other.pk}/results/").status_code == 404
        assert api_client.delete(f"/api/v1/searches/{other.pk}/").status_code == 404
        assert api_client.delete(f"/api/v1/searches/{mine.pk}/").status_code == 204
        assert not SearchResult.objects.filter(search_id=mine.pk).exists()

    def test_api_root_lists_searches(self, api_client, user):
        api_client.force_authenticate(user)
        assert api_client.get("/api/v1/").data["searches"].endswith("/api/v1/searches/")
