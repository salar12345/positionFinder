from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.resumes import services
from apps.resumes.extraction import Extraction
from apps.resumes.models import Profile, Resume
from tests.factories import ProfileFactory, UserFactory
from tests.resumes.builders import build_pdf, build_sample
from tests.resumes.samples import SAMPLES

pytestmark = pytest.mark.django_db


def sample_upload(index=0):
    data, name = build_sample(SAMPLES[index])
    return SimpleUploadedFile(name, data)


@pytest.fixture
def upload(django_capture_on_commit_callbacks):
    """Upload and run the (eager) parse task that is queued on commit."""

    def _upload(user, file):
        with django_capture_on_commit_callbacks(execute=True):
            resume, changed = services.upload_resume(user, file)
        if Resume.objects.filter(pk=resume.pk).exists():
            resume.refresh_from_db()
        return resume, changed

    return _upload


class TestUploadAndParse:
    def test_upload_parses_and_fills_empty_profile(self, upload):
        user = UserFactory()
        resume, changed = upload(user, sample_upload(0))

        assert changed
        assert resume.status == Resume.Status.PARSED
        assert resume.original_filename == "junior-frontend.pdf"
        assert "Brightleaf" in resume.raw_text
        profile = Profile.objects.get(user=user)
        assert profile.titles == ["Frontend Engineer"]
        assert {"react", "typescript"} <= set(profile.skills)
        assert profile.location == "Toronto, Canada"
        assert profile.extracted["titles"][0]["title"] == "Frontend Engineer"
        assert not profile.is_edited

    def test_identical_reupload_changes_nothing(self, upload):
        user = UserFactory()
        first, _ = upload(user, sample_upload(0))
        services.save_profile(services.get_profile(user), skills=["rust"])

        second, changed = upload(user, sample_upload(0))
        assert not changed
        assert second.pk == first.pk
        assert services.get_profile(user).skills == ["rust"]

    def test_identical_reupload_retries_a_stuck_parse(self, upload):
        user = UserFactory()
        first, _ = upload(user, sample_upload(0))
        Resume.objects.filter(pk=first.pk).update(status=Resume.Status.UPLOADED)

        second, changed = upload(user, sample_upload(0))
        assert changed
        assert second.status == Resume.Status.PARSED

    def test_replace_deletes_old_file(self, upload):
        user = UserFactory()
        first, _ = upload(user, sample_upload(0))
        storage, old_name = first.file.storage, first.file.name

        second, changed = upload(user, sample_upload(2))
        assert changed
        assert not Resume.objects.filter(pk=first.pk).exists()
        assert not storage.exists(old_name)
        assert second.status == Resume.Status.PARSED
        # profile wasn't edited by the user, so the new CV refills it
        assert services.get_profile(user).titles == ["Backend Engineer"]

    def test_scanned_pdf_fails_with_clear_message(self, upload):
        user = UserFactory()
        resume, _ = upload(user, SimpleUploadedFile("scan.pdf", build_pdf(["Jane"])))
        assert resume.status == Resume.Status.FAILED
        assert "scanned" in resume.error

    def test_parse_of_deleted_resume_is_a_no_op(self):
        services.run_parse(999_999)


class TestMergeRules:
    cv = Extraction(
        titles=["Data Engineer"],
        skills=["python", "airflow"],
        years_experience=5.0,
        seniority="senior",
        location="Berlin, Germany",
        evidence={"x": 1},
    )

    def test_edited_fields_are_kept_and_empty_ones_filled(self):
        profile = ProfileFactory(
            titles=[], skills=["rust"], years_experience=None, seniority="unknown",
            location="", description="My words", is_edited=True,
        )  # fmt: skip
        services.merge_into_profile(profile, self.cv, replace=False)
        profile.refresh_from_db()

        assert profile.skills == ["rust"]  # edited → kept (CV skills become suggestions)
        assert profile.titles == ["Data Engineer"]  # empty → filled
        assert profile.years_experience == Decimal("5.0")
        assert profile.seniority == "senior"
        assert profile.location == "Berlin, Germany"
        assert profile.description == "My words"
        assert profile.extracted == {"x": 1}

    def test_unedited_profile_is_refilled(self):
        profile = ProfileFactory(skills=["old"], is_edited=False)
        services.merge_into_profile(profile, self.cv, replace=False)
        assert profile.skills == ["python", "airflow"]

    def test_replace_overwrites_but_keeps_description_and_remote(self):
        profile = ProfileFactory(
            skills=["rust"], description="Mine", remote_preference="remote_only", is_edited=True
        )
        services.merge_into_profile(profile, self.cv, replace=True)
        profile.refresh_from_db()
        assert profile.skills == ["python", "airflow"]
        assert profile.description == "Mine"
        assert profile.remote_preference == "remote_only"
        assert not profile.is_edited


class TestProfileEditing:
    def test_save_profile_normalizes_and_marks_edited(self):
        profile = services.get_profile(UserFactory())
        services.save_profile(
            profile, titles=["Sr. Back-end Developer"], skills=["Postgres", "postgresql", "K8s"]
        )
        profile.refresh_from_db()
        assert profile.titles == ["Backend Engineer"]
        assert profile.skills == ["postgresql", "kubernetes"]
        assert profile.is_edited

    def test_delete_resume_keeps_profile(self, upload):
        user = UserFactory()
        upload(user, sample_upload(0))
        assert services.delete_resume(user)
        profile = Profile.objects.get(user=user)
        assert profile.skills  # kept
        assert profile.extracted == {}
        assert not Resume.objects.filter(user=user).exists()

    def test_suggestions_from_description_and_cv(self, upload):
        user = UserFactory()
        upload(user, sample_upload(0))
        profile = services.get_profile(user)
        services.save_profile(
            profile, skills=["react"], description="I also use Docker and Go, Python"
        )

        result = services.suggest(profile)
        assert "react" not in result.skills  # already in the profile
        assert {"docker", "python", "typescript"} <= set(result.skills)  # description + CV

    def test_apply_cv_requires_parsed_resume(self):
        with pytest.raises(Resume.DoesNotExist):
            services.apply_resume_to_profile(UserFactory())
