from datetime import timedelta

import pytest
from django.conf import settings
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.jobs.models import Job
from apps.jobs.services import cleanup_jobs
from apps.searches import alerts
from apps.searches.models import Alert
from apps.searches.tasks import send_due_alerts
from apps.sources.models import Source
from tests.factories import (
    JobFactory,
    ProfileFactory,
    SearchRequestFactory,
    SourceFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def profile(user):
    return ProfileFactory(user=user)


@pytest.fixture
def logged_in(client, user):
    client.force_login(user)
    return client


def make_alert(user, **kw):
    alert = Alert.objects.create(user=user, filters={"min_score": 20}, **kw)
    Alert.objects.filter(pk=alert.pk).update(created_at=timezone.now() - timedelta(days=2))
    alert.refresh_from_db()
    return alert


def matching_job(**kw):
    return JobFactory(
        title="Senior Backend Engineer",
        title_canonical="Backend Engineer",
        seniority="senior",
        skills=["python", "django", "postgresql"],
        apply_url="https://apply.example.com/42",
        **kw,
    )


# --- due / run --------------------------------------------------------------------------------


class TestRunAlert:
    def test_due_rules(self, user):
        now = timezone.now()
        never = make_alert(user)
        daily_due = make_alert(user, last_run_at=now - timedelta(hours=23, minutes=1))
        daily_not = make_alert(user, last_run_at=now - timedelta(hours=2))
        weekly_due = make_alert(user, frequency="weekly", last_run_at=now - timedelta(days=7))
        weekly_not = make_alert(user, frequency="weekly", last_run_at=now - timedelta(days=3))
        make_alert(user, is_active=False)
        due = set(alerts.due_alerts(now))
        assert due == {never, daily_due, weekly_due}
        assert daily_not not in due and weekly_not not in due

    def test_sends_only_new_matching_jobs(self, user, profile):
        alert = make_alert(user)
        old = matching_job()
        Job.objects.filter(pk=old.pk).update(first_seen_at=timezone.now() - timedelta(days=5))
        new = matching_job(company_name="Hooli")
        JobFactory(title="Account Executive", skills=[], description="Sales.")

        assert alerts.run_alert(alert.pk) == 1
        assert len(mail.outbox) == 1
        email = mail.outbox[0]
        assert email.to == [user.email]
        assert email.subject == "1 new job matching your profile"
        assert "Hooli" in email.body and new.url in email.body
        assert "Apply: https://apply.example.com/42" in email.body
        html = email.alternatives[0][0]
        assert f'via <a href="{new.url}">' in html
        assert settings.SITE_URL + "/searches/alerts/unsubscribe/" in email.body

        alert.refresh_from_db()
        assert alert.last_sent_count == 1 and alert.last_run_at and alert.last_sent_at
        # Not due again right away, and the same job is never sent twice.
        assert alerts.run_alert(alert.pk) is None
        assert alerts.run_alert(alert.pk, now=timezone.now() + timedelta(days=1)) == 0
        assert len(mail.outbox) == 1

    def test_nothing_new_sends_nothing(self, user, profile):
        alert = make_alert(user)
        assert alerts.run_alert(alert.pk) == 0
        assert mail.outbox == []
        alert.refresh_from_db()
        assert alert.last_run_at is not None and alert.last_sent_at is None

    def test_empty_profile_is_skipped(self, user):
        ProfileFactory(user=user, titles=[], skills=[], description="")
        alert = make_alert(user)
        matching_job()
        assert alerts.run_alert(alert.pk) == 0
        assert mail.outbox == []

    def test_respects_filters(self, user, profile):
        alert = make_alert(user)
        alert.filters = {"remote_only": True, "min_score": 20}
        alert.save()
        matching_job(remote_type="onsite")
        assert alerts.run_alert(alert.pk) == 0

    def test_send_due_alerts_task(self, user, profile, monkeypatch):
        sent = []
        monkeypatch.setattr("apps.searches.tasks.send_alert.delay", sent.append)
        due = make_alert(user)
        make_alert(user, last_run_at=timezone.now())
        assert send_due_alerts() == 1
        assert sent == [due.pk]

    def test_create_alert_limits_and_cleans(self, user):
        alert = alerts.create_alert(user, {"remote_only": "on"}, "weekly")
        assert alert.filters == {"remote_only": True, "min_score": 20}
        for _ in range(alerts.MAX_ALERTS_PER_USER - 1):
            alerts.create_alert(user, {})
        with pytest.raises(Exception, match="at most"):
            alerts.create_alert(user, {})


# --- pages ------------------------------------------------------------------------------------


class TestAlertPages:
    def test_create_from_search_toggle_delete(self, logged_in, user, profile):
        search = SearchRequestFactory(
            user=user,
            profile=profile,
            status="done",
            filters={"remote_only": True, "min_score": 30},
        )
        response = logged_in.post(
            reverse("searches:alert_create", args=[search.pk]), {"frequency": "weekly"}
        )
        assert response.status_code == 302
        alert = Alert.objects.get(user=user)
        assert alert.frequency == "weekly" and alert.filters["min_score"] == 30
        page = logged_in.get(reverse("searches:list")).content.decode()
        assert "Email alerts" in page and "Weekly" in page

        logged_in.post(reverse("searches:alert_toggle", args=[alert.pk]))
        alert.refresh_from_db()
        assert not alert.is_active
        logged_in.post(reverse("searches:alert_toggle", args=[alert.pk]))
        alert.refresh_from_db()
        assert alert.is_active and alert.last_run_at  # resuming doesn't send the backlog

        logged_in.post(reverse("searches:alert_delete", args=[alert.pk]))
        assert not Alert.objects.filter(pk=alert.pk).exists()

    def test_other_users_alerts_are_404(self, logged_in):
        other = Alert.objects.create(user=UserFactory())
        assert logged_in.post(reverse("searches:alert_toggle", args=[other.pk])).status_code == 404
        assert logged_in.post(reverse("searches:alert_delete", args=[other.pk])).status_code == 404
        search = SearchRequestFactory(user=other.user)
        url = reverse("searches:alert_create", args=[search.pk])
        assert logged_in.post(url).status_code == 404

    def test_unsubscribe_without_login(self, client, user):
        alert = make_alert(user)
        url = reverse("searches:alert_unsubscribe", args=[alerts.unsubscribe_token(alert)])
        page = client.get(url)
        assert page.status_code == 200 and user.email.encode() in page.content
        alert.refresh_from_db()
        assert alert.is_active  # GET changes nothing
        assert b"alert is paused" in client.post(url).content
        alert.refresh_from_db()
        assert not alert.is_active

    def test_bad_unsubscribe_token(self, client):
        response = client.get(reverse("searches:alert_unsubscribe", args=["forged"]))
        assert b"invalid" in response.content


# --- API ----------------------------------------------------------------------------------------


class TestAlertAPI:
    def test_crud_and_validation(self, api_client, user):
        api_client.force_authenticate(user)
        created = api_client.post(
            "/api/v1/alerts/",
            {"filters": {"remote_only": True}, "frequency": "weekly"},
            format="json",
        )
        assert created.status_code == 201
        assert created.data["filters"] == {"remote_only": True, "min_score": 20}
        alert_id = created.data["id"]
        patched = api_client.patch(
            f"/api/v1/alerts/{alert_id}/", {"is_active": False}, format="json"
        )
        assert patched.data["is_active"] is False
        bad = api_client.post(
            "/api/v1/alerts/", {"filters": {"posted_within_days": 3}}, format="json"
        )
        assert bad.status_code == 400
        assert api_client.delete(f"/api/v1/alerts/{alert_id}/").status_code == 204

    def test_isolation_and_limit(self, api_client, user):
        other = Alert.objects.create(user=UserFactory())
        api_client.force_authenticate(user)
        assert api_client.get(f"/api/v1/alerts/{other.pk}/").status_code == 404
        for _ in range(alerts.MAX_ALERTS_PER_USER):
            Alert.objects.create(user=user)
        assert api_client.post("/api/v1/alerts/", {}, format="json").status_code == 400
        assert api_client.get("/api/v1/alerts/").data["count"] == alerts.MAX_ALERTS_PER_USER


# --- cleanup ----------------------------------------------------------------------------------


class TestCleanup:
    def test_cleanup_jobs(self):
        now = timezone.now()
        fresh = JobFactory()
        expired = JobFactory(expires_at=now - timedelta(hours=1))
        unseen = JobFactory(last_seen_at=now - timedelta(days=31))
        ancient = JobFactory(last_seen_at=now - timedelta(days=91))
        source = SourceFactory(key="other")
        canonical = JobFactory(last_seen_at=now - timedelta(days=31), fingerprint="fp")
        dup = JobFactory(source=source, duplicate_of=canonical, fingerprint="fp")

        result = cleanup_jobs(now)
        assert result["expired"] == 1 and result["deleted"] >= 1
        assert Job.objects.get(pk=fresh.pk).is_active
        assert not Job.objects.get(pk=expired.pk).is_active
        assert not Job.objects.get(pk=unseen.pk).is_active
        assert not Job.objects.filter(pk=ancient.pk).exists()
        dup.refresh_from_db()
        assert dup.duplicate_of is None  # its canonical went inactive, so it stands alone

    def test_beat_schedule(self):
        tasks = {e["task"] for e in settings.CELERY_BEAT_SCHEDULE.values()}
        assert tasks == {
            "apps.sources.tasks.fetch_all_sources",
            "apps.jobs.tasks.cleanup_jobs",
            "apps.searches.tasks.send_due_alerts",
        }
        assert Source.objects.filter(enabled=True).exists()
