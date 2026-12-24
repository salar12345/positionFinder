import hashlib

import factory
from django.utils import timezone

from apps.accounts.models import User
from apps.jobs.models import Job
from apps.resumes.models import Profile, Resume
from apps.searches.models import SearchRequest, SearchResult, SourceRun
from apps.sources.models import Source

DEFAULT_PASSWORD = "s3cure-Passw0rd!"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    password = factory.PostGenerationMethodCall("set_password", DEFAULT_PASSWORD)

    @factory.post_generation
    def _save(obj, create, extracted, **kwargs):
        if create:
            obj.save()


class ResumeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Resume

    user = factory.SubFactory(UserFactory)
    file = factory.django.FileField(filename="cv.pdf", data=b"%PDF-1.4 fake resume")
    original_filename = "cv.pdf"
    content_type = "application/pdf"
    size_bytes = 20
    sha256 = factory.Sequence(lambda n: hashlib.sha256(str(n).encode()).hexdigest())
    raw_text = "Senior Python developer with Django and PostgreSQL experience."
    status = Resume.Status.PARSED


class ProfileFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Profile

    user = factory.SubFactory(UserFactory)
    titles = factory.LazyFunction(lambda: ["Backend Engineer"])
    skills = factory.LazyFunction(lambda: ["python", "django", "postgresql"])
    years_experience = 6
    seniority = "senior"
    location = "Berlin, Germany"


class SourceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Source
        django_get_or_create = ("key",)

    key = factory.Sequence(lambda n: f"source-{n}")
    name = factory.LazyAttribute(lambda o: o.key.title())
    kind = Source.Kind.REMOTE_BOARD


class JobFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Job

    source = factory.SubFactory(SourceFactory)
    external_id = factory.Sequence(lambda n: f"ext-{n}")
    url = factory.LazyAttribute(lambda o: f"https://jobs.example.com/{o.external_id}")
    title = "Senior Python Developer"
    company_name = "Acme"
    location_raw = "Remote"
    remote_type = "remote"
    description = "We need Python, Django and PostgreSQL."
    skills = factory.LazyFunction(lambda: ["python", "django", "postgresql"])
    posted_at = factory.LazyFunction(timezone.now)


class SearchRequestFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SearchRequest

    profile = factory.SubFactory(ProfileFactory)
    user = factory.LazyAttribute(lambda o: o.profile.user)
    profile_snapshot = factory.LazyAttribute(lambda o: o.profile.snapshot())


class SourceRunFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SourceRun

    search = factory.SubFactory(SearchRequestFactory)
    source = factory.SubFactory(SourceFactory)


class SearchResultFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SearchResult

    search = factory.SubFactory(SearchRequestFactory)
    job = factory.SubFactory(JobFactory)
    score = 80.0
    rank = factory.Sequence(lambda n: n + 1)
