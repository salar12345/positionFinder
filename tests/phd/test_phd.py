"""PhD finder tests. All OpenAlex/ORCID data below is fictional (real response shapes)."""

from urllib.parse import unquote

import pytest
import responses
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.phd import services
from apps.phd.email_draft import build_draft
from apps.phd.models import PhdSearch, PhdSearchProfessor, Professor, University
from apps.phd.openalex import OpenAlex, OpenAlexError, short_id
from apps.phd.orcid import public_email
from apps.sources.http import HttpClient
from tests.factories import ProfileFactory, UserFactory

pytestmark = pytest.mark.django_db

OA = "https://openalex.org/"


def inst(i, name, country="XX", region="North", city="Alpha", kind="education"):
    return {
        "id": f"{OA}I{i}",
        "display_name": name,
        "geo": {"country_code": country, "region": region, "city": city},
        "homepage_url": f"https://www.uni{i}.example.edu",
        "ror": f"https://ror.org/0{i}",
        "type": kind,
    }


INSTITUTIONS = {
    "I1": inst(1, "Alpha University of Technology"),
    "I2": inst(2, "Beta University", region="Nórth", city="Beta"),  # accent: same region
    "I3": inst(3, "Gamma University", region="South", city="Gamma"),
    "I4": inst(4, "Delta Research Lab", kind="facility"),
    "I5": inst(5, "Epsilon University of Applied Sciences"),
    "I6": inst(6, "Foreign University", country="YY"),
}


def authorship(aid, name, insts, corresponding=False):
    return {
        "author": {
            "id": f"{OA}A{aid}",
            "display_name": name,
            "orcid": f"https://orcid.org/0000-000{aid}",
        },
        "institutions": [{"id": f"{OA}{i}"} for i in insts],
        "is_corresponding": corresponding,
    }


def work(n, authorships, topic="Carbon Dioxide Capture Technologies", year=2026):
    return {
        "id": f"{OA}W{n}",
        "title": f"Paper {n} on {topic}",
        "publication_year": year,
        "doi": f"https://doi.org/10.1/{n}",
        "authorships": authorships,
        "primary_topic": {"display_name": topic},
    }


WORKS = (
    # Prof. Rivera (I1): last author on 4 CO2 capture papers
    [work(i, [authorship(90 + i, "Student", ["I1"]), authorship(1, "Elena Rivera", ["I1"])])
     for i in range(4)]
    # Prof. Chen (I2): corresponding (not last) author on 2 ML papers
    + [work(10 + i, [authorship(2, "Wei Chen", ["I2"], corresponding=True),
                     authorship(80 + i, "Coauthor", ["I6"])], topic="Machine Learning Models")
       for i in range(2)]
    # Last author at a foreign institution only: nobody counted
    + [work(20, [authorship(3, "Someone", ["I1"]), authorship(4, "Abroad", ["I6"])])]
    # Consortium paper (30 authors): ignored
    + [work(21, [authorship(100 + k, f"A{k}", ["I1"]) for k in range(30)])]
    # A postdoc (I1), filtered out later by h-index
    + [work(22, [authorship(5, "Pat Postdoc", ["I1"])])]
)  # fmt: skip


def author(aid, name, inst_id, works=120, h=30, topics=("Carbon Dioxide Capture Technologies",)):
    return {
        "id": f"{OA}A{aid}",
        "display_name": name,
        "orcid": f"https://orcid.org/0000-000{aid}",
        "works_count": works,
        "cited_by_count": 5000,
        "summary_stats": {"h_index": h},
        "last_known_institutions": [{"id": f"{OA}{inst_id}"}],
        "topics": [{"display_name": t} for t in topics],
    }


AUTHORS = {
    "A1": author(
        1, "Elena Rivera", "I1", topics=("Carbon Dioxide Capture Technologies", "Catalysis")
    ),
    "A2": author(2, "Wei Chen", "I2", topics=("Machine Learning Models", "Neural Networks")),
    "A5": author(5, "Pat Postdoc", "I1", works=12, h=4),
}

AWARDS = [
    {
        "id": f"{OA}G1",
        "display_name": "Doctoral network on carbon capture",
        "start_year": 2026,
        "funder": {"display_name": "Example Science Foundation"},
        "lead_investigator": {
            "author": {"id": f"{OA}A1"},
            "institutions": [{"id": f"{OA}I1"}],
        },
        "landing_page_url": "https://grants.example.org/1",
    },
    {
        "id": f"{OA}G2",
        "display_name": "Unnamed PI project",
        "start_year": 2025,
        "funder": {"display_name": "EU"},
        "lead_investigator": {"author": None, "institutions": [{"id": f"{OA}I2"}]},
    },
]


class FakeOpenAlex:
    """Answers like OpenAlex for the calls the pipeline makes."""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0
        self.requests = []

    def _check(self, path, **kw):
        self.calls += 1
        self.requests.append((path, kw))
        if self.fail:
            raise OpenAlexError("budget exhausted")

    def group(self, path, filter, group_by):
        self._check(path, filter=filter, group_by=group_by)
        counts = {"I1": 50, "I2": 40, "I3": 60, "I4": 70, "I5": 80, "I6": 90}
        return [{"key": f"{OA}{k}", "key_display_name": k, "count": v} for k, v in counts.items()]

    def list(self, path, filter, select, per_page=200, pages=1, sort=None):
        self._check(path, filter=filter)
        if path == "works":
            return WORKS
        if path == "awards":
            return AWARDS
        return []

    def by_ids(self, path, ids, select):
        if not ids:
            return []  # like the real client: no ids, no request
        self._check(path, ids=ids)
        table = INSTITUTIONS if path == "institutions" else AUTHORS
        return [table[i] for i in ids if i in table]

    def close(self):
        pass


@pytest.fixture
def user():
    user = UserFactory()
    ProfileFactory(
        user=user,
        titles=["Chemical Engineer"],
        skills=["Python", "Catalysis", "Process Simulation"],
        description="MSc in chemical engineering. I worked on catalytic CO2 conversion.",
        years_experience=2,
    )
    return user


def make_search(user, **kw):
    from apps.resumes.models import Profile

    data = dict(
        user=user,
        fields=["chemical_engineering"],
        country_code="XX",
        country_name="Exampleland",
        region="north",
        interests="CO2 capture, catalysis",
        student_name="Sara Ahmadi",
        start_term="Fall 2027",
        profile_snapshot=Profile.objects.get(user=user).snapshot(),
    )
    data.update(kw)
    return PhdSearch.objects.create(**data)


# --- helpers ---------------------------------------------------------------------------------


def test_short_id_and_place_matching():
    assert short_id(f"{OA}I62916508") == "I62916508"
    uni = University(name="X", region="Māzandarān", city="Babol")
    assert services.region_matches("Mazandaran Province", uni)
    assert services.region_matches("babol", uni)
    assert services.region_matches("", uni)
    assert not services.region_matches("Tehran", uni)
    assert not services.awards_doctorates(University(name="Munich University of Applied Sciences"))
    assert services.awards_doctorates(
        University(name="ETH Zurich (Eidgenössische Technische Hochschule)")
    )


def test_group_leader_rules():
    targets = {"I1"}
    last = [authorship(1, "S", ["I1"]), authorship(2, "Prof", ["I1"])]
    assert services._group_leader(last, targets)[0]["author"]["display_name"] == "Prof"
    corr = [authorship(1, "Corr", ["I1"], corresponding=True), authorship(2, "Last", ["I1"])]
    assert services._group_leader(corr, targets)[0]["author"]["display_name"] == "Corr"
    abroad = [authorship(1, "S", ["I1"]), authorship(2, "Prof", ["I9"])]
    assert services._group_leader(abroad, targets) is None
    huge = [authorship(k, "A", ["I1"]) for k in range(30)]
    assert services._group_leader(huge, targets) is None


# --- pipeline --------------------------------------------------------------------------------


class TestPipeline:
    def test_full_run(self, user):
        search = make_search(user)
        api = FakeOpenAlex()
        result = services.execute_phd_search(search.pk, api=api)
        assert result.status == PhdSearch.Status.DONE and result.error == ""

        unis = [r.university.name for r in result.universities.select_related("university")]
        # Region "north" matches I1 and I2 ("Nórth"); I3 is in the south, I4 is not a
        # university, I5 can't award doctorates, I6 is abroad.
        assert unis == ["Alpha University of Technology", "Beta University"]
        alpha = result.universities.get(rank=1)
        assert alpha.field_works == {"chemical_engineering": 50}
        assert alpha.funded_projects[0]["title"] == "Doctoral network on carbon capture"
        assert result.universities.get(rank=2).funded_projects[0]["funder"] == "EU"

        rows = list(result.professors.select_related("professor"))
        assert [r.professor.name for r in rows] == ["Elena Rivera", "Wei Chen"]  # no postdoc
        top = rows[0]
        assert top.pi_papers == 4
        assert top.grants[0]["url"] == "https://grants.example.org/1"
        assert "Carbon Dioxide Capture Technologies" in top.matched_terms
        assert top.score > rows[1].score
        assert top.score_breakdown["funding"]["score"] == 1.0
        assert rows[1].pi_papers == 2  # counted as corresponding author, not last author
        assert Professor.objects.get(openalex_id="A1").university.openalex_id == "I1"
        # Universities were only requested for their details once, then stored.
        assert University.objects.count() == 6

    def test_second_run_reuses_stored_universities(self, user):
        services.execute_phd_search(make_search(user).pk, api=FakeOpenAlex())
        api = FakeOpenAlex()
        services.execute_phd_search(make_search(user).pk, api=api)
        assert not [r for r in api.requests if r[0] == "institutions"]

    def test_without_interests_text_activity_and_funding_decide(self, user):
        from apps.resumes.models import Profile

        Profile.objects.filter(user=user).update(titles=[], skills=[], description="")
        search = make_search(user, interests="", profile_snapshot={})
        result = services.execute_phd_search(search.pk, api=FakeOpenAlex())
        top = result.professors.first()
        assert top.score_breakdown["interest"]["score"] is None
        assert top.professor.name == "Elena Rivera"

    def test_no_universities_in_region(self, user):
        search = make_search(user, region="Nowhere")
        result = services.execute_phd_search(search.pk, api=FakeOpenAlex())
        assert result.status == "done"
        assert not result.universities.exists() and not result.professors.exists()

    def test_openalex_failure_is_reported(self, user):
        result = services.execute_phd_search(make_search(user).pk, api=FakeOpenAlex(fail=True))
        assert result.status == PhdSearch.Status.FAILED
        assert "OpenAlex" in result.error

    def test_finished_search_is_not_rerun(self, user):
        search = make_search(user, status="done")
        api = FakeOpenAlex()
        services.execute_phd_search(search.pk, api=api)
        assert api.calls == 0


class TestStart:
    def test_validation(self, user):
        with pytest.raises(ValidationError, match="field"):
            services.start_phd_search(user, {"fields": ["history"], "country_code": "DE"})
        with pytest.raises(ValidationError, match="country"):
            services.start_phd_search(user, {"fields": ["ai"], "country_code": "Germany"})

    def test_creates_reuses_and_prunes(self, user, monkeypatch):
        search, created = services.start_phd_search(
            user, {"fields": ["ai", "nope"], "country_code": "de", "region": " Bavaria "}
        )
        assert created and search.fields == ["ai"] and search.country_code == "DE"
        assert search.region == "Bavaria"
        assert search.profile_snapshot["titles"] == ["Chemical Engineer"]
        again, created = services.start_phd_search(user, {"fields": ["ai"], "country_code": "DE"})
        assert not created and again == search

        monkeypatch.setattr(services, "KEEP_SEARCHES", 2)
        PhdSearch.objects.update(status="done")
        for _ in range(3):
            services.start_phd_search(user, {"fields": ["ai"], "country_code": "DE"})
            PhdSearch.objects.update(status="done")
        assert PhdSearch.objects.for_user(user).count() == 2


# --- email draft -----------------------------------------------------------------------------


def run_search(user, **kw):
    search = make_search(user, **kw)
    services.execute_phd_search(search.pk, api=FakeOpenAlex())
    return search


class TestEmailDraft:
    def test_draft_content(self, user):
        search = run_search(user)
        row = search.professors.select_related("professor__university").first()
        draft = build_draft(
            search, row, to_email="rivera@uni1.example.edu", sender_email=user.email
        )
        assert draft["subject"] == (
            "Prospective PhD student - Carbon Dioxide Capture Technologies (Fall 2027)"
        )
        body = draft["body"]
        assert body.startswith("Dear Professor Rivera,")
        assert (
            "My name is Sara Ahmadi, and I am a Chemical Engineer with 2 years of experience."
            in body
        )
        assert "Alpha University of Technology, starting Fall 2027" in body
        assert '"Paper 0 on Carbon Dioxide Capture Technologies" (2026)' in body
        assert "My research interests include CO2 capture and catalysis." in body
        assert "Catalysis" in body  # relevant skill
        assert body.rstrip().endswith(user.email)
        assert draft["mailto"].startswith("mailto:rivera%40uni1.example.edu?subject=")
        assert unquote(draft["mailto"].split("body=")[1]) == body

    def test_draft_without_name_or_term(self, user):
        search = run_search(user, student_name="", start_term="")
        row = search.professors.first()
        draft = build_draft(search, row)
        assert "[Your name]" in draft["body"] and "the next intake" in draft["subject"]
        assert draft["to"] == "" and draft["mailto"].startswith("mailto:?subject=")


# --- external clients ------------------------------------------------------------------------


@responses.activate
def test_openalex_client_caches_and_hides_key(settings):
    settings.OPENALEX_API_KEY = "secret-key"
    responses.add(
        responses.GET, "https://api.openalex.org/works", json={"group_by": [{"key": "x"}]}
    )
    api = OpenAlex(HttpClient(retries=0, backoff=0))
    assert api.group("works", "a:b", "c") == [{"key": "x"}]
    assert api.group("works", "a:b", "c") == [{"key": "x"}]
    assert len(responses.calls) == 1 and api.calls == 1
    assert "api_key=secret-key" in responses.calls[0].request.url

    responses.add(responses.GET, "https://api.openalex.org/authors", status=500)
    with pytest.raises(OpenAlexError) as exc:
        api.get("authors", filter="x")
    assert "secret-key" not in str(exc.value)


@responses.activate
def test_orcid_public_email_only():
    url = "https://pub.orcid.org/v3.0/0000-0001/email"
    responses.add(
        responses.GET,
        url,
        json={"email": [{"email": "prof@uni.example.edu", "visibility": "public"}]},
    )
    assert public_email("https://orcid.org/0000-0001") == "prof@uni.example.edu"
    responses.replace(responses.GET, url, json={"email": []})
    assert public_email("https://orcid.org/0000-0001") == "prof@uni.example.edu"  # cached
    assert public_email("") == ""


# --- pages & API -----------------------------------------------------------------------------


@pytest.fixture
def logged_in(client, user, monkeypatch):
    monkeypatch.setattr(
        "apps.phd.forms.countries", lambda: [("DE", "Germany"), ("XX", "Exampleland")]
    )
    monkeypatch.setattr("apps.phd.views.public_email", lambda orcid: "")
    monkeypatch.setattr("apps.phd.api.public_email", lambda orcid: "")
    client.force_login(user)
    return client


class TestPages:
    def test_home_and_start(self, logged_in, user):
        page = logged_in.get(reverse("phd:home"))
        assert page.status_code == 200 and b"Exampleland" in page.content
        response = logged_in.post(
            reverse("phd:home"),
            {"fields": ["chemical_engineering", "ai"], "country_code": "XX", "region": "North"},
        )
        search = PhdSearch.objects.get(user=user)
        assert response["Location"] == reverse("phd:detail", args=[search.pk])
        assert search.country_name == "Exampleland" and search.fields == [
            "chemical_engineering",
            "ai",
        ]

    def test_invalid_form(self, logged_in):
        response = logged_in.post(reverse("phd:home"), {"country_code": "XX"})
        assert response.status_code == 200 and not PhdSearch.objects.exists()

    def test_regions_fragment(self, logged_in, monkeypatch):
        monkeypatch.setattr("apps.phd.views.regions", lambda code: ["Bavaria", "Berlin"])
        html = logged_in.get(reverse("phd:regions"), {"country_code": "DE"}).content.decode()
        assert '<option value="Bavaria">' in html
        assert (
            "<option"
            not in logged_in.get(reverse("phd:regions"), {"country_code": "x"}).content.decode()
        )

    def test_detail_and_email_pages(self, logged_in, user):
        search = run_search(user)
        html = logged_in.get(reverse("phd:detail", args=[search.pk])).content.decode()
        assert "Elena Rivera" in html and "Alpha University of Technology" in html
        assert "Doctoral network on carbon capture" in html
        assert "site%3Auni1.example.edu" in html  # pre-filled openings search
        prof = Professor.objects.get(openalex_id="A1")
        email = logged_in.get(reverse("phd:email", args=[search.pk, prof.pk])).content.decode()
        assert "Dear Professor Rivera" in email
        assert "never sends emails to professors" in email
        assert "ORCID profile" in email  # no public email: help finding it

    def test_status_polling(self, logged_in, user):
        search = make_search(user, status="running")
        url = reverse("phd:status", args=[search.pk])
        assert b"Looking through" in logged_in.get(url).content
        PhdSearch.objects.filter(pk=search.pk).update(status="done")
        assert logged_in.get(url)["HX-Refresh"] == "true"

    def test_isolation(self, logged_in):
        other_user = UserFactory()
        ProfileFactory(user=other_user)
        other = run_search(other_user)
        prof = Professor.objects.first()
        for url in (
            reverse("phd:detail", args=[other.pk]),
            reverse("phd:status", args=[other.pk]),
            reverse("phd:email", args=[other.pk, prof.pk]),
        ):
            assert logged_in.get(url).status_code == 404
        assert logged_in.post(reverse("phd:delete", args=[other.pk])).status_code == 404

    def test_delete(self, logged_in, user):
        search = run_search(user)
        logged_in.post(reverse("phd:delete", args=[search.pk]))
        assert not PhdSearch.objects.filter(pk=search.pk).exists()
        assert not PhdSearchProfessor.objects.exists()
        assert Professor.objects.exists()  # shared research data stays


class TestAPI:
    def test_create_retrieve_and_draft(self, api_client, user, monkeypatch):
        monkeypatch.setattr("apps.phd.api.public_email", lambda orcid: "")
        api_client.force_authenticate(user)
        created = api_client.post(
            "/api/v1/phd/searches/",
            {"fields": ["chemical_engineering"], "country_code": "XX", "region": "North"},
            format="json",
        )
        assert created.status_code == 201 and created.data["status"] == "pending"
        search = PhdSearch.objects.get(pk=created.data["id"])
        services.execute_phd_search(search.pk, api=FakeOpenAlex())

        data = api_client.get(f"/api/v1/phd/searches/{search.pk}/").data
        assert data["status"] == "done"
        assert data["universities"][0]["university"]["name"] == "Alpha University of Technology"
        prof = data["professors"][0]
        assert prof["professor"]["name"] == "Elena Rivera" and prof["grants"]

        draft = api_client.get(
            f"/api/v1/phd/searches/{search.pk}/email-draft/{prof['professor']['id']}/"
        ).data
        assert draft["body"].startswith("Dear Professor Rivera")
        assert {link["label"] for link in draft["find_email_links"]} >= {"OpenAlex profile"}

    def test_validation_and_isolation(self, api_client, user):
        api_client.force_authenticate(user)
        bad = api_client.post(
            "/api/v1/phd/searches/", {"fields": ["history"], "country_code": "DE"}, format="json"
        )
        assert bad.status_code == 400
        other = make_search(user)
        stranger = UserFactory()
        api_client.force_authenticate(stranger)
        assert api_client.get(f"/api/v1/phd/searches/{other.pk}/").status_code == 404
        assert api_client.get("/api/v1/").data["phd_searches"].endswith("/api/v1/phd/searches/")
