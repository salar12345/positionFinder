from decimal import Decimal

import pytest
from django.db import IntegrityError, connection
from django.db.models import ProtectedError

from apps.jobs.models import Job
from apps.resumes.models import Profile, Resume, resume_upload_to
from apps.searches.models import SearchRequest, SearchResult, SourceRun
from apps.sources.models import Source
from tests.factories import (
    JobFactory,
    ProfileFactory,
    ResumeFactory,
    SearchRequestFactory,
    SearchResultFactory,
    SourceFactory,
    SourceRunFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def test_running_on_postgresql_with_test_settings():
    from django.conf import settings

    assert settings.SETTINGS_MODULE == "config.settings.test"
    assert connection.vendor == "postgresql"


class TestSources:
    def test_mvp_sources_seeded_by_migration(self):
        assert set(Source.objects.values_list("key", flat=True)) >= {"remoteok", "remotive"}
        assert Source.objects.get(key="remoteok").enabled

    def test_source_with_jobs_cannot_be_deleted(self):
        job = JobFactory()
        with pytest.raises(ProtectedError):
            job.source.delete()


class TestResume:
    def test_one_resume_per_user(self):
        resume = ResumeFactory()
        with pytest.raises(IntegrityError):
            ResumeFactory(user=resume.user)

    def test_upload_path_hides_original_filename(self):
        user = UserFactory()
        path = resume_upload_to(Resume(user=user), "My Secret CV.PDF")
        assert path.startswith(f"resumes/{user.pk}/")
        assert path.endswith(".pdf")
        assert "Secret" not in path

    def test_deleting_resume_deletes_file(self, django_capture_on_commit_callbacks):
        resume = ResumeFactory()
        storage, name = resume.file.storage, resume.file.name
        assert storage.exists(name)

        with django_capture_on_commit_callbacks(execute=True):
            resume.delete()

        assert not storage.exists(name)

    def test_one_profile_per_user(self):
        profile = ProfileFactory()
        with pytest.raises(IntegrityError):
            ProfileFactory(user=profile.user)

    def test_profile_snapshot_is_json_friendly(self):
        profile = ProfileFactory(years_experience=Decimal("6.5"))
        snap = profile.snapshot()
        assert snap["years_experience"] == 6.5
        assert snap["skills"] == ["python", "django", "postgresql"]
        assert "description" in snap


class TestCascadeDeletes:
    def _full_chain(self):
        result = SearchResultFactory()
        search = result.search
        SourceRunFactory(search=search)
        resume = ResumeFactory(user=search.user)
        return resume, search, result.job

    def test_deleting_resume_keeps_profile_and_searches(self):
        resume, search, _job = self._full_chain()
        resume.delete()

        assert Profile.objects.filter(pk=search.profile_id).exists()
        assert SearchRequest.objects.filter(pk=search.pk).exists()

    def test_deleting_user_removes_everything_they_own_but_keeps_jobs(self):
        resume, _search, job = self._full_chain()
        resume.user.delete()

        assert not Resume.objects.exists()
        assert not Profile.objects.exists()
        assert not SearchRequest.objects.exists()
        assert not SourceRun.objects.exists()
        assert not SearchResult.objects.exists()
        assert Job.objects.filter(pk=job.pk).exists()  # jobs are shared


class TestUserIsolation:
    def test_for_user_only_returns_own_data(self):
        mine = SearchResultFactory()
        theirs = SearchResultFactory()
        SourceRunFactory(search=mine.search)
        SourceRunFactory(search=theirs.search)
        me = mine.search.user
        my_resume = ResumeFactory(user=me)
        ResumeFactory(user=theirs.search.user)

        assert list(Resume.objects.for_user(me)) == [my_resume]
        assert list(Profile.objects.for_user(me)) == [mine.search.profile]
        assert list(SearchRequest.objects.for_user(me)) == [mine.search]
        assert list(SourceRun.objects.for_user(me).values_list("search", flat=True)) == [
            mine.search.pk
        ]
        assert list(SearchResult.objects.for_user(me)) == [mine]


class TestJob:
    def test_unique_per_source_and_external_id(self):
        job = JobFactory()
        with pytest.raises(IntegrityError):
            JobFactory(source=job.source, external_id=job.external_id)

    def test_same_external_id_allowed_on_different_sources(self):
        job = JobFactory()
        JobFactory(source=SourceFactory(), external_id=job.external_id)

    def test_salary_min_must_not_exceed_max(self):
        with pytest.raises(IntegrityError):
            JobFactory(salary_min=100_000, salary_max=50_000)

    def test_searchable_excludes_duplicates_and_inactive(self):
        canonical = JobFactory()
        duplicate = JobFactory(duplicate_of=canonical)
        inactive = JobFactory(is_active=False)

        searchable = set(Job.objects.searchable())
        assert canonical in searchable
        assert duplicate not in searchable
        assert inactive not in searchable
        assert set(canonical.duplicates.all()) == {duplicate}

    def test_deleting_canonical_keeps_duplicate_as_standalone(self):
        canonical = JobFactory()
        duplicate = JobFactory(duplicate_of=canonical)
        canonical.delete()
        duplicate.refresh_from_db()
        assert duplicate.duplicate_of is None


class TestSearch:
    def test_one_source_run_per_source_per_search(self):
        run = SourceRunFactory()
        with pytest.raises(IntegrityError):
            SourceRunFactory(search=run.search, source=run.source)

    def test_job_appears_once_per_search(self):
        result = SearchResultFactory()
        with pytest.raises(IntegrityError):
            SearchResultFactory(search=result.search, job=result.job)

    def test_score_must_be_between_0_and_100(self):
        with pytest.raises(IntegrityError):
            SearchResultFactory(score=120)

    def test_snapshot_survives_profile_edit(self):
        search = SearchRequestFactory()
        profile = search.profile
        profile.skills = ["rust"]
        profile.save()
        search.refresh_from_db()
        assert search.profile_snapshot["skills"] == ["python", "django", "postgresql"]
