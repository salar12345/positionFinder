from datetime import timedelta
from decimal import Decimal

import pytest
import responses
from django.core.cache import cache
from django.utils import timezone

from apps.core.skills.geo import can_apply, country_of, parse_job_location
from apps.jobs.dedup import run_dedup
from apps.jobs.models import Job
from apps.jobs.normalize import NORMALIZER_VERSION, canonical_title, job_seniority, normalize_job
from apps.jobs.normalize.html import html_to_text
from apps.jobs.normalize.keys import company_key, fingerprint, title_key
from apps.jobs.normalize.salary import parse_salary
from apps.jobs.services import process_jobs
from apps.sources.adapters import remoteok
from apps.sources.http import HttpClient
from apps.sources.ingest import ingest_source
from tests.factories import JobFactory, SourceFactory
from tests.sources import fixtures


class TestHtml:
    def test_blocks_lists_and_entities(self):
        html = (
            "<h2>About</h2><p>We&nbsp;build <b>APIs</b> &amp; tools.</p>"
            "<ul><li>Python</li><li>Go</li></ul>"
        )
        assert html_to_text(html) == "About\n\nWe build APIs & tools.\n\n- Python\n- Go"

    def test_scripts_are_dropped(self):
        assert html_to_text("<p>Hi</p><script>alert(1)</script><style>p{}</style>") == "Hi"

    def test_plain_text_passthrough(self):
        assert html_to_text("Tom &amp; Jerry") == "Tom & Jerry"
        assert html_to_text("") == ""


class TestLocation:
    @pytest.mark.parametrize(
        "raw,places,country",
        [
            ("US Only", ["United States"], "United States"),
            ("UK Only", ["United Kingdom"], "United Kingdom"),
            ("Germany, Netherlands", ["Germany", "Netherlands"], ""),
            ("Europe", ["Europe"], ""),
            ("EMEA", ["EMEA"], ""),
            ("LATAM", ["Latin America"], ""),
            ("", ["Worldwide"], ""),
            ("Anywhere in the world", ["Worldwide"], ""),
            ("Remote - Europe", ["Europe"], ""),
            ("USA, Canada, USA timezones", ["United States", "Canada"], ""),
            ("San Francisco, CA", ["United States"], "United States"),
            ("Berlin", ["Germany"], "Germany"),
        ],
    )
    def test_parse_job_location(self, raw, places, country):
        got_places, got_country, _ = parse_job_location(raw)
        assert got_places == places
        assert got_country == country

    def test_city(self):
        assert parse_job_location("Berlin")[2] == "Berlin"

    @pytest.mark.parametrize(
        "location,country",
        [
            ("Berlin, Germany", "Germany"),
            ("Austin, TX, United States", "United States"),
            ("Toronto", "Canada"),
            ("", None),
        ],
    )
    def test_country_of_profile_location(self, location, country):
        assert country_of(location) == country

    def test_can_apply(self):
        assert can_apply("Germany", ["Europe"]) is True
        assert can_apply("Germany", ["EMEA"]) is True
        assert can_apply("Germany", ["United States"]) is False
        assert can_apply("Brazil", ["Latin America", "Canada"]) is True
        assert can_apply(None, ["Worldwide"]) is True
        assert can_apply(None, ["United States"]) is None
        assert can_apply("Germany", []) is None  # location we couldn't place

    @pytest.mark.parametrize(
        "text,places",
        [
            ("Massachusetts - Boston", ["United States"]),
            ("Remote (US), Remote (Canada)", ["United States", "Canada"]),
            ("Remote - US: Select locations", ["United States"]),
            ("Washington, D.C.", ["United States"]),
            ("Remote - Europe", ["Europe"]),
        ],
    )
    def test_more_location_formats(self, text, places):
        assert parse_job_location(text)[0] == places

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "location,remote_type,regions",
        [
            ("Hybrid", "hybrid", []),
            ("In-Office", "onsite", []),
            ("", "onsite", []),
            ("Home based - Worldwide", "onsite", ["Worldwide"]),
            ("Flexible", "remote", ["Worldwide"]),
        ],
    )
    def test_unplaced_office_jobs_are_unknown_not_worldwide(self, location, remote_type, regions):
        job = JobFactory.build(location_raw=location, remote_type=remote_type, raw={})
        normalize_job(job)
        assert job.regions == regions


class TestSalary:
    @pytest.mark.parametrize(
        "text,low,high,currency,period",
        [
            ("$75k - $95k", 75000, 95000, "USD", "year"),
            ("$14 - $20/hour", 14, 20, "USD", "hour"),
            ("$3.5k–$5k/month", 3500, 5000, "USD", "month"),
            ("OTE $25k - $35k", 25000, 35000, "USD", "year"),
            ("$35,3k- $52k", 35300, 52000, "USD", "year"),
            ("€60,000 - €80,000 per year", 60000, 80000, "EUR", "year"),
            ("$50-$75 /hour", 50, 75, "USD", "hour"),
            ("120000 USD", 120000, 120000, "USD", "year"),
        ],
    )
    def test_parse(self, text, low, high, currency, period):
        s = parse_salary(text)
        assert (s.min, s.max, s.currency, s.period) == (
            Decimal(low), Decimal(high), currency, period,
        )  # fmt: skip

    @pytest.mark.parametrize("text", ["", "Competitive", "DOE"])
    def test_unparseable(self, text):
        assert parse_salary(text) is None


class TestTitlesAndKeys:
    def test_canonical_title(self):
        assert canonical_title("Sr. Back-end Developer (Remote)") == "Backend Engineer"
        assert canonical_title("Senior Widget Wrangler") == "Widget Wrangler"

    def test_seniority_from_title_then_source_hint(self):
        assert job_seniority("Staff Engineer", {}) == "principal"
        assert job_seniority("Backend Engineer", {"seniority": ["Entry-level"]}) == "junior"
        assert job_seniority("Product Manager", {}) == "unknown"  # a role, not a level

    def test_company_and_title_keys(self):
        assert (
            company_key("Acme Rockets, Inc.") == company_key("ACME ROCKETS LLC") == "acme rockets"
        )
        assert title_key("Sr. Python Engineer (Remote) [m/f/d]") == "senior python engineer"
        assert fingerprint("Acme Inc", "Sr. Python Engineer") == fingerprint(
            "ACME", "Senior Python Engineer - Remote"
        )


@pytest.mark.django_db
class TestNormalizeJob:
    def test_fills_derived_fields(self):
        job = JobFactory(
            title="Senior Backend Engineer",
            tags=["golang", "Backend-Engineer"],
            description_html="<p>We use Django and Postgres.</p>",
            location_raw="US Only",
            salary_text="$120k - $150k",
            salary_min=None,
            salary_max=None,
            company_name="Acme Inc.",
        )
        normalize_job(job)
        assert job.description == "We use Django and Postgres."
        assert job.title_canonical == "Backend Engineer"
        assert job.seniority == "senior"
        assert job.skills[:1] == ["go"] and {"django", "postgresql"} <= set(job.skills)
        assert job.regions == ["United States"] and job.country == "United States"
        assert (job.salary_min, job.salary_max, job.salary_period) == (
            Decimal(120000), Decimal(150000), "year",
        )  # fmt: skip
        assert job.company_key == "acme"
        assert job.normalized_version == NORMALIZER_VERSION

    def test_numeric_salary_is_not_overwritten_by_text(self):
        job = JobFactory(salary_min=1, salary_max=2, salary_text="$100k")
        normalize_job(job)
        assert (job.salary_min, job.salary_max) == (1, 2)


@pytest.mark.django_db
class TestDedup:
    def _job(self, source, title, company="Acme", **kw):
        job = JobFactory(source=source, title=title, company_name=company, **kw)
        normalize_job(job)
        job.save()
        return job

    def test_same_job_on_two_sources(self):
        a, b = SourceFactory(), SourceFactory()
        first = self._job(a, "Senior Python Engineer", description_html="<p>short</p>")
        second = self._job(
            b, "Sr. Python Engineer (Remote)", description_html="<p>much longer text</p>"
        )
        result = run_dedup()
        first.refresh_from_db()
        second.refresh_from_db()
        assert result["groups"] == 1
        assert second.duplicate_of is None  # richer description wins
        assert first.duplicate_of == second
        assert set(Job.objects.searchable()) == {second}

    def test_fuzzy_title_match_same_company(self):
        a, b = SourceFactory(), SourceFactory()
        self._job(a, "Senior Software Engineer, Payments Platform")
        self._job(b, "Senior Software Engineer - Payment Platform")
        assert run_dedup()["groups"] == 1

    def test_same_source_never_merged(self):
        a = SourceFactory()
        self._job(a, "Software Engineer")
        self._job(a, "Software Engineer")
        assert run_dedup()["groups"] == 0

    def test_at_most_one_job_per_source_in_a_group(self):
        a, b = SourceFactory(), SourceFactory()
        self._job(a, "Software Engineer")
        self._job(a, "Software Engineer")
        self._job(b, "Software Engineer")
        run_dedup()
        assert Job.objects.filter(duplicate_of__isnull=False).count() == 1
        assert Job.objects.searchable().count() == 2

    def test_rerun_clears_stale_links(self):
        a, b = SourceFactory(), SourceFactory()
        first = self._job(a, "Data Engineer")
        second = self._job(b, "Data Engineer")
        run_dedup()
        second.refresh_from_db()
        first.refresh_from_db()
        dup = first if first.duplicate_of_id else second
        dup.title, dup.company_name = "Something Else", "Other Co"
        normalize_job(dup)
        dup.save()
        run_dedup()
        assert not Job.objects.filter(duplicate_of__isnull=False).exists()

    def test_inactive_canonical_releases_duplicates(self):
        a, b = SourceFactory(), SourceFactory()
        self._job(a, "QA Engineer", salary_min=10, salary_max=20)
        self._job(b, "QA Engineer")
        run_dedup()
        canonical = Job.objects.get(duplicate_of__isnull=True, salary_min=10)
        canonical.is_active = False
        canonical.save()
        run_dedup()
        assert Job.objects.searchable().count() == 1


@pytest.mark.django_db
class TestPipeline:
    def test_process_outdated_only(self):
        fresh = JobFactory(normalized_version=NORMALIZER_VERSION, description="keep")
        old = JobFactory(description_html="<p>new</p>")
        assert process_jobs(outdated_only=True)["normalized"] == 1
        fresh.refresh_from_db()
        old.refresh_from_db()
        assert fresh.description == "keep" and old.description == "new"

    @responses.activate
    def test_ingest_normalizes_what_it_stored(self):
        cache.clear()
        responses.add(responses.GET, remoteok.API_URL, json=fixtures.REMOTEOK)
        ingest_source("remoteok", client=HttpClient(retries=0))
        job = Job.objects.get(external_id="1001")
        assert job.description == "Build Django APIs."
        assert job.regions == ["Europe"]
        assert job.title_canonical == "Python Developer"
        assert job.normalized_version == NORMALIZER_VERSION

    def test_expiry_is_respected_by_searchable(self):
        JobFactory(is_active=False, expires_at=timezone.now() - timedelta(days=1))
        assert not Job.objects.searchable().exists()
