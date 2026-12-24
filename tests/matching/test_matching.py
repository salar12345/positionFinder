from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.matching.profile import MatchProfile
from apps.matching.ranking import candidate_jobs, rank_jobs
from apps.matching.scoring import (
    eligibility,
    remote_ok,
    score_job,
    seniority_score,
    skill_score,
    text_score,
    title_score,
)
from apps.matching.text import TfidfScorer, tokenize
from tests.factories import JobFactory, ProfileFactory, SourceFactory

BACKEND = {
    "titles": ["Senior Backend Developer"],
    "skills": ["Python", "Django", "PostgreSQL", "Docker"],
    "description": "Backend engineer building REST APIs with Python and Django.",
    "seniority": "senior",
    "location": "Berlin, Germany",
    "remote_preference": "any",
}


def job(**kw):
    """An unsaved, job-like object for the pure functions."""
    base = dict(
        title="Backend Engineer",
        title_canonical="Backend Engineer",
        skills=["python", "django"],
        seniority="senior",
        regions=["Worldwide"],
        remote_type="remote",
    )
    return SimpleNamespace(**{**base, **kw})


# --- profile -------------------------------------------------------------------------------


def test_profile_normalizes_titles_skills_and_country():
    p = MatchProfile.from_snapshot(BACKEND)
    assert p.titles == ("Backend Engineer",)
    assert {"python", "django", "postgresql", "docker"} <= p.skill_keys
    assert p.country == "Germany"
    assert p.seniority == "senior"


def test_profile_uses_description_skills_and_titles_when_typed_only():
    p = MatchProfile.from_snapshot(
        {"description": "I'm a frontend developer working with React and TypeScript."}
    )
    assert p.titles == ("Frontend Engineer",)
    assert {"react", "typescript"} <= p.skill_keys


def test_profile_seniority_falls_back_to_years():
    assert (
        MatchProfile.from_snapshot({"skills": ["Go"], "years_experience": 1}).seniority == "junior"
    )
    assert MatchProfile.from_snapshot({}).is_empty


# --- text similarity -------------------------------------------------------------------------


def test_tokenize_keeps_tech_tokens_and_drops_stopwords():
    assert tokenize("We use C++, C#, Node.js and the services.") == [
        "c++",
        "c#",
        "node.js",
        "service",
    ]


def test_tfidf_ranks_relevant_document_first():
    docs = [
        "Kubernetes platform engineer, Terraform and AWS",
        "Frontend developer with React and CSS",
        "Sales manager for enterprise accounts",
    ]
    sims = TfidfScorer(docs).similarities("React frontend developer")
    assert sims.index(max(sims)) == 1
    assert sims[2] == 0
    assert TfidfScorer(docs).similarities("") == [0.0, 0.0, 0.0]


# --- components ------------------------------------------------------------------------------


def test_skill_score_matched_and_missing():
    p = MatchProfile.from_snapshot(BACKEND)
    score, matched, missing = skill_score(p, ["python", "django", "kubernetes", "aws"])
    assert matched == ["python", "django"]
    assert missing == ["kubernetes", "aws"]
    assert score == pytest.approx(0.6 * 2 / 4 + 0.4 * 2 / 3)


def test_skill_score_long_job_lists_are_not_overpenalized():
    p = MatchProfile.from_snapshot(BACKEND)
    many = ["python", "django", "postgresql", "docker"] + [f"skill{i}" for i in range(16)]
    score, _, _ = skill_score(p, many)
    assert score == pytest.approx(0.6 * 4 / 8 + 0.4)


def test_skill_score_skipped_without_skills():
    p = MatchProfile.from_snapshot(BACKEND)
    assert skill_score(p, [])[0] is None
    assert skill_score(MatchProfile.from_snapshot({"titles": ["SRE"]}), ["python"])[0] is None


def test_title_score_exact_canonical_and_word_overlap():
    p = MatchProfile.from_snapshot(BACKEND)
    assert title_score(p, "Sr. Back-end Developer", "Backend Engineer") == (1.0, "Backend Engineer")
    partial, _ = title_score(p, "Backend Platform Lead", "Backend Platform Lead")
    assert 0 < partial < 1
    assert title_score(p, "Account Executive", "Account Executive")[0] == 0
    assert title_score(MatchProfile.from_snapshot({"skills": ["Go"]}), "X", "X")[0] is None


@pytest.mark.parametrize(
    ("profile", "job_level", "expected"),
    [
        ("senior", "senior", 1.0),
        ("senior", "lead", 0.6),
        ("junior", "senior", 0.2),
        ("intern", "principal", 0.0),
        ("unknown", "senior", 0.5),
        ("senior", "unknown", 0.5),
    ],
)
def test_seniority_score(profile, job_level, expected):
    assert seniority_score(profile, job_level) == expected


def test_text_score_scales_and_caps():
    assert text_score(None) is None
    assert text_score(0.15) == pytest.approx(0.5)
    assert text_score(0.9) == 1.0


def test_eligibility_and_remote_preference():
    p = MatchProfile.from_snapshot(BACKEND)
    assert eligibility(p, job(regions=["Europe"])) is True
    assert eligibility(p, job(regions=["United States"])) is False
    assert (
        eligibility(MatchProfile.from_snapshot({"skills": ["Go"]}), job(regions=["Canada"])) is None
    )

    remote_only = MatchProfile.from_snapshot({**BACKEND, "remote_preference": "remote_only"})
    assert remote_ok(remote_only, job(remote_type="remote"))
    assert remote_ok(remote_only, job(remote_type="unknown"))
    assert not remote_ok(remote_only, job(remote_type="hybrid"))
    hybrid = MatchProfile.from_snapshot({**BACKEND, "remote_preference": "remote_or_hybrid"})
    assert remote_ok(hybrid, job(remote_type="hybrid"))
    assert not remote_ok(hybrid, job(remote_type="onsite"))


# --- total -----------------------------------------------------------------------------------


def test_score_job_perfect_match_and_breakdown():
    p = MatchProfile.from_snapshot(BACKEND)
    m = score_job(p, job(skills=["python", "django", "postgresql"]), cosine=0.3)
    assert m.score == 100
    assert m.matched_skills == ["python", "django", "postgresql"]
    b = m.breakdown
    assert b["total"] == 100
    assert b["title"]["best"] == "Backend Engineer"
    assert b["seniority"] == {"score": 1.0, "weight": 10, "job": "senior", "profile": "senior"}
    assert b["location"] == {
        "eligible": True,
        "job_places": ["Worldwide"],
        "profile_country": "Germany",
        "unplaced_factor": None,
    }


def test_score_job_unplaced_office_job_ranks_a_bit_lower():
    p = MatchProfile.from_snapshot(BACKEND)
    m = score_job(p, job(skills=["python", "django", "postgresql"], regions=[]), cosine=0.3)
    assert m.score == 90
    assert m.breakdown["location"]["eligible"] is None
    assert m.breakdown["location"]["unplaced_factor"] == 0.9
    no_country = MatchProfile.from_snapshot({**BACKEND, "location": ""})
    m2 = score_job(no_country, job(skills=["python"], regions=[]), cosine=0.3)
    assert m2.breakdown["location"]["unplaced_factor"] is None


def test_score_job_missing_components_drop_out_of_average():
    p = MatchProfile.from_snapshot({"titles": ["Backend Developer"]})
    m = score_job(p, job(seniority="unknown"), cosine=None)
    # title 1.0 (w25) + seniority 0.5 (w10); skills/text skipped
    assert m.score == pytest.approx(100 * (25 + 5) / 35, abs=0.1)
    assert m.breakdown["skills"]["score"] is None


def test_score_job_seniority_alone_is_not_a_match():
    p = MatchProfile.from_snapshot({"skills": ["Python"]})
    assert score_job(p, job(skills=[]), cosine=None).score == 0


# --- ranking (DB) ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_rank_jobs_orders_filters_and_explains():
    good = JobFactory(
        title="Senior Backend Engineer",
        title_canonical="Backend Engineer",
        seniority="senior",
        skills=["python", "django", "postgresql"],
        description="Build REST APIs in Python and Django on PostgreSQL.",
        regions=["Europe"],
    )
    ok = JobFactory(
        title="Data Engineer",
        title_canonical="Data Engineer",
        seniority="mid",
        skills=["python", "spark", "airflow"],
        description="Pipelines with Spark and Airflow.",
        regions=["Worldwide"],
    )
    JobFactory(
        title="Account Executive",
        title_canonical="Account Executive",
        skills=[],
        description="Sell to enterprise customers.",
        regions=["Worldwide"],
    )
    JobFactory(
        title="Backend Engineer", title_canonical="Backend Engineer", regions=["United States"]
    )
    JobFactory(title="Backend Engineer", title_canonical="Backend Engineer", is_active=False)
    dup_target = JobFactory(title="Backend Engineer", title_canonical="Backend Engineer")
    JobFactory(
        title="Backend Engineer", title_canonical="Backend Engineer", duplicate_of=dup_target
    )

    matches = rank_jobs(BACKEND)
    ids = [m.job.id for m in matches]
    assert ids[0] == good.id
    assert ok.id in ids
    assert ids.index(good.id) < ids.index(ok.id)
    # US-only job (candidate in Germany), inactive and duplicate jobs are excluded;
    # the sales job scores under the default minimum of 20.
    assert len(ids) == 3
    assert dup_target.id in ids
    top = matches[0]
    assert top.breakdown["location"]["eligible"] is True
    assert 0 <= top.score <= 100


@pytest.mark.django_db
def test_rank_jobs_filters_limit_and_empty_profile():
    old = JobFactory(posted_at=timezone.now() - timedelta(days=40))
    new = JobFactory(source=SourceFactory(key="himalayas"))
    JobFactory(remote_type="onsite")

    assert rank_jobs({}) == []
    ids = lambda f: {m.job.id for m in rank_jobs(BACKEND, f)}  # noqa: E731
    assert old.id not in ids({"posted_within_days": 30})
    assert ids({"sources": ["himalayas"]}) == {new.id}
    assert len(ids({"remote_only": True})) == 2
    assert len(rank_jobs(BACKEND, {"limit": 1})) == 1
    assert rank_jobs(BACKEND, {"min_score": 101}) == []


@pytest.mark.django_db
def test_rank_jobs_shows_one_copy_per_fingerprint():
    JobFactory(fingerprint="same", posted_at=timezone.now() - timedelta(days=1))
    newest = JobFactory(fingerprint="same")
    other = JobFactory(fingerprint="other")
    assert {m.job.id for m in rank_jobs(BACKEND)} == {newest.id, other.id}


@pytest.mark.django_db
def test_candidate_jobs_respects_cap(settings):
    settings.MATCH_MAX_CANDIDATES = 2
    JobFactory.create_batch(3)
    assert len(list(candidate_jobs())) == 2


@pytest.mark.django_db
def test_rank_profile_snapshot_from_model():
    profile = ProfileFactory(titles=["Python Developer"], skills=["Python", "Django"])
    JobFactory()
    matches = rank_jobs(profile.snapshot())
    assert matches and matches[0].matched_skills == ["python", "django"]


@pytest.mark.django_db
def test_match_profile_command(capsys):
    profile = ProfileFactory(titles=["Python Developer"], skills=["Python"])
    JobFactory()
    from django.core.management import call_command

    call_command("match_profile", profile.user.email)
    assert "Senior Python Developer" in capsys.readouterr().out
