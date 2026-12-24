from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.resumes import services
from apps.resumes.models import Profile, Resume
from tests.factories import ResumeFactory, UserFactory
from tests.resumes.builders import build_sample
from tests.resumes.samples import SAMPLES

pytestmark = pytest.mark.django_db


def sample_file():
    data, name = build_sample(SAMPLES[0])
    return SimpleUploadedFile(name, data)


@pytest.fixture
def logged_in(client, user):
    client.force_login(user)
    return client


class TestProfilePage:
    def test_requires_login(self, client):
        response = client.get(reverse("resumes:profile"))
        assert response.status_code == 302
        assert reverse("accounts:login") in response["Location"]

    def test_works_without_a_resume(self, logged_in):
        response = logged_in.get(reverse("resumes:profile"))
        assert response.status_code == 200
        assert b"No CV uploaded" in response.content

    def test_manual_profile(self, logged_in, user):
        response = logged_in.post(
            reverse("resumes:profile"),
            {
                "titles_text": "Back-end Developer",
                "skills_text": "Postgres, django\nAWS",
                "description": "6 years building APIs, looking for remote work.",
                "years_experience": "6",
                "seniority": "senior",
                "location": "Lisbon, Portugal",
                "remote_preference": "remote_only",
            },
        )
        assert response.status_code == 302
        profile = Profile.objects.get(user=user)
        assert profile.titles == ["Backend Engineer"]
        assert profile.skills == ["postgresql", "django", "aws"]
        assert profile.remote_preference == "remote_only"
        assert profile.is_edited

    def test_invalid_years(self, logged_in):
        response = logged_in.post(
            reverse("resumes:profile"),
            {"years_experience": "99", "seniority": "unknown", "remote_preference": "any"},
        )
        assert response.status_code == 200
        assert b"between 0 and 60" in response.content

    def test_suggestions_fragment(self, logged_in):
        response = logged_in.get(
            reverse("resumes:suggestions"),
            {"description": "I build Kubernetes and Terraform setups", "skills_text": "terraform"},
        )
        assert b"+ kubernetes" in response.content
        assert b"+ terraform" not in response.content


class TestResumeWeb:
    def test_upload_parse_and_poll(self, logged_in, user, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            response = logged_in.post(reverse("resumes:resume_upload"), {"file": sample_file()})
        assert response.status_code == 302
        assert Resume.objects.get(user=user).status == Resume.Status.PARSED

        done = logged_in.get(reverse("resumes:resume_status") + "?polling=1")
        assert done["HX-Refresh"] == "true"

    def test_polling_while_parsing(self, logged_in, user):
        ResumeFactory(user=user, status=Resume.Status.PARSING)
        response = logged_in.get(reverse("resumes:resume_status") + "?polling=1")
        assert "HX-Refresh" not in response
        assert b'hx-trigger="every 2s"' in response.content

    def test_stuck_parse_stops_polling(self, logged_in, user):
        resume = ResumeFactory(user=user, status=Resume.Status.UPLOADED)
        Resume.objects.filter(pk=resume.pk).update(updated_at=timezone.now() - timedelta(minutes=5))
        assert logged_in.get(reverse("resumes:resume_status") + "?polling=1")["HX-Refresh"]
        page = logged_in.get(reverse("resumes:profile")).content
        assert b"taking longer than expected" in page
        assert b"every 2s" not in page

    def test_invalid_upload_shows_message(self, logged_in, user):
        response = logged_in.post(
            reverse("resumes:resume_upload"),
            {"file": SimpleUploadedFile("cv.pdf", b"not a pdf")},
            follow=True,
        )
        assert b"not a valid PDF" in response.content
        assert not Resume.objects.filter(user=user).exists()

    def test_download_own_resume_only(self, client, user):
        ResumeFactory(user=user, original_filename="my cv.pdf")
        other = UserFactory()

        client.force_login(user)
        response = client.get(reverse("resumes:resume_download"))
        assert response.status_code == 200
        assert "my cv.pdf" in response["Content-Disposition"]
        assert b"".join(response.streaming_content).startswith(b"%PDF")

        client.force_login(other)
        assert client.get(reverse("resumes:resume_download")).status_code == 404

    def test_delete(self, logged_in, user):
        ResumeFactory(user=user)
        services.get_profile(user)
        logged_in.post(reverse("resumes:resume_delete"))
        assert not Resume.objects.filter(user=user).exists()
        assert Profile.objects.filter(user=user).exists()

    def test_apply_cv_data(self, logged_in, user, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            logged_in.post(reverse("resumes:resume_upload"), {"file": sample_file()})
        services.save_profile(services.get_profile(user), titles=["Chef"])

        logged_in.post(reverse("resumes:resume_apply"))
        assert services.get_profile(user).titles == ["Frontend Engineer"]


@pytest.fixture
def api(api_client, user):
    api_client.force_authenticate(user)
    return api_client


class TestApi:
    def test_requires_auth(self, api_client):
        assert api_client.get(reverse("api:profile")).status_code == 401
        assert api_client.get(reverse("api:resume")).status_code == 401

    def test_profile_without_resume(self, api, user):
        response = api.get(reverse("api:profile"))
        assert response.status_code == 200
        assert response.json()["skills"] == []

        response = api.patch(
            reverse("api:profile"),
            {"skills": ["Postgres", "Go"], "description": "Backend dev"},
            format="json",
        )
        assert response.status_code == 200
        assert response.json()["skills"] == ["postgresql", "go"]
        assert response.json()["is_edited"] is True

    def test_profile_validation(self, api):
        response = api.patch(reverse("api:profile"), {"years_experience": 99}, format="json")
        assert response.status_code == 400

    def test_resume_lifecycle(self, api, user, django_capture_on_commit_callbacks):
        assert api.get(reverse("api:resume")).status_code == 404

        with django_capture_on_commit_callbacks(execute=True):
            response = api.post(reverse("api:resume"), {"file": sample_file()}, format="multipart")
        assert response.status_code == 202
        assert api.get(reverse("api:resume")).json()["status"] == "parsed"

        same = api.post(reverse("api:resume"), {"file": sample_file()}, format="multipart")
        assert same.status_code == 200

        assert api.delete(reverse("api:resume")).status_code == 204
        assert api.delete(reverse("api:resume")).status_code == 404

    def test_bad_file(self, api):
        response = api.post(
            reverse("api:resume"),
            {"file": SimpleUploadedFile("cv.docx", b"nope")},
            format="multipart",
        )
        assert response.status_code == 400
        assert "file" in response.json()

    def test_users_only_see_their_own(self, api, user):
        ResumeFactory(user=UserFactory())
        assert api.get(reverse("api:resume")).status_code == 404
