"""Profile and resume operations used by both the web views and the REST API."""

from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import dataclass
from pathlib import PurePath

from django.conf import settings
from django.db import transaction

from apps.core.choices import Seniority
from apps.core.skills.taxonomy import normalize_skill_list, normalize_title_list

from .extraction import Extraction, extract_from_description, extract_from_resume
from .extraction.text import normalize_text
from .models import Profile, Resume
from .parsers import ParseError, extract_docx_text, extract_pdf_text
from .validators import CONTENT_TYPES, DOCX, PDF, validate_resume_file

logger = logging.getLogger(__name__)

SCANNED_PDF_MESSAGE = (
    "This looks like a scanned or image-only file, so we couldn't read any text. Please upload "
    "a text PDF or DOCX, or fill in your profile by hand."
)
MAX_SUGGESTIONS = 15


def get_profile(user) -> Profile:
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


# --- Upload / replace / delete ----------------------------------------------------------


def _sha256(uploaded) -> str:
    digest = hashlib.sha256()
    uploaded.seek(0)
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    return digest.hexdigest()


def _clean_filename(name: str) -> str:
    base = PurePath(name or "resume").name
    return "".join(ch for ch in base if ch.isprintable())[:255] or "resume"


@transaction.atomic
def upload_resume(user, uploaded) -> tuple[Resume, bool]:
    """Validate and store a resume, replacing any existing one, then queue parsing.

    Returns (resume, changed). A byte-identical re-upload changes nothing (keeps edits).
    Raises django.core.exceptions.ValidationError for bad files.
    """
    kind = validate_resume_file(uploaded)
    sha = _sha256(uploaded)

    existing = Resume.objects.select_for_update().filter(user=user).first()
    # Skip only if the identical file was already read; a failed or stuck parse is retried.
    if existing and existing.sha256 == sha and existing.status == Resume.Status.PARSED:
        return existing, False
    if existing:
        existing.delete()  # its file is removed once this transaction commits

    original_name = _clean_filename(uploaded.name)
    resume = Resume.objects.create(
        user=user,
        file=uploaded,
        original_filename=original_name,
        content_type=CONTENT_TYPES[kind],
        size_bytes=uploaded.size,
        sha256=sha,
    )
    get_profile(user)

    from .tasks import parse_resume

    transaction.on_commit(lambda: parse_resume.delay(resume.pk))
    return resume, True


@transaction.atomic
def delete_resume(user) -> bool:
    """Delete the CV file, its text and parse evidence. The profile itself is kept."""
    deleted, _ = Resume.objects.filter(user=user).delete()
    Profile.objects.filter(user=user).update(extracted={})
    return bool(deleted)


# --- Parsing ------------------------------------------------------------------------------


def extract_resume_text(resume: Resume) -> str:
    kind = PDF if resume.content_type == CONTENT_TYPES[PDF] else DOCX
    # Files are capped at 5 MB, so read into memory: parsers need a real binary stream.
    with resume.file.open("rb") as fh:
        stream = io.BytesIO(fh.read())
    raw = extract_pdf_text(stream) if kind == PDF else extract_docx_text(stream)
    text = normalize_text(raw)
    if len(text) < settings.RESUME_MIN_TEXT_CHARS:
        raise ParseError(SCANNED_PDF_MESSAGE)
    return text


def run_parse(resume_id: int) -> None:
    """Parse a stored resume and merge the result into the user's profile."""
    resume = Resume.objects.filter(pk=resume_id).first()
    if resume is None:
        return  # replaced or deleted before we got to it
    Resume.objects.filter(pk=resume_id).update(status=Resume.Status.PARSING, error="")

    try:
        text = extract_resume_text(resume)
        extraction = extract_from_resume(text)
    except ParseError as exc:
        _mark_failed(resume_id, str(exc))
        return
    except Exception:
        logger.exception("Unexpected error parsing resume %s", resume_id)
        _mark_failed(resume_id, "Something went wrong while reading your CV. Please try again.")
        return

    with transaction.atomic():
        updated = Resume.objects.filter(pk=resume_id).update(
            raw_text=text, status=Resume.Status.PARSED, error=""
        )
        if not updated:
            return  # deleted/replaced while parsing
        profile, _ = Profile.objects.select_for_update().get_or_create(user_id=resume.user_id)
        merge_into_profile(profile, extraction, replace=False)


def mark_failed(resume_id: int, message: str) -> None:
    _mark_failed(resume_id, message)


def _mark_failed(resume_id: int, message: str) -> None:
    Resume.objects.filter(pk=resume_id).update(status=Resume.Status.FAILED, error=message)


# --- Merge rules ----------------------------------------------------------------------------


def merge_into_profile(profile: Profile, ex: Extraction, *, replace: bool) -> Profile:
    """Apply CV data to the profile (Step 3 merge rules).

    - replace=True ("Replace my profile with CV data"): overwrite titles, skills, years,
      seniority and location. Description and remote preference are never touched.
    - Otherwise, fields the user has edited are kept; CV values fill only empty fields.
      (Kept fields still show the CV's extra skills/titles as suggestions.)
    """
    free = replace or not profile.is_edited

    if free or not profile.titles:
        profile.titles = ex.titles or ([] if replace else profile.titles)
    if free or not profile.skills:
        profile.skills = ex.skills or ([] if replace else profile.skills)
    if (free or profile.years_experience is None) and (ex.years_experience is not None or replace):
        profile.years_experience = ex.years_experience
    if (free or profile.seniority == Seniority.UNKNOWN) and (
        ex.seniority != Seniority.UNKNOWN or replace
    ):
        profile.seniority = ex.seniority
    if (free or not profile.location) and (ex.location or replace):
        profile.location = ex.location

    profile.extracted = ex.evidence
    if replace:
        profile.is_edited = False
    profile.save()
    return profile


@transaction.atomic
def apply_resume_to_profile(user) -> Profile:
    """'Replace my profile with CV data'. Requires a parsed resume."""
    resume = Resume.objects.get(user=user, status=Resume.Status.PARSED)
    profile = Profile.objects.select_for_update().get_or_create(user=user)[0]
    return merge_into_profile(profile, extract_from_resume(resume.raw_text), replace=True)


# --- Manual editing & suggestions ----------------------------------------------------------


def save_profile(profile: Profile, **fields) -> Profile:
    """Save user edits (normalizing skills/titles) and mark the profile as edited."""
    if "titles" in fields:
        fields["titles"] = normalize_title_list(fields["titles"])
    if "skills" in fields:
        fields["skills"] = normalize_skill_list(fields["skills"])
    for name, value in fields.items():
        setattr(profile, name, value)
    profile.is_edited = True
    profile.save()
    return profile


@dataclass
class Suggestions:
    skills: list[str]
    titles: list[str]


def suggest(profile: Profile, *, description: str | None = None, skills=None, titles=None):
    """Skills/titles found in the description or CV that aren't in the profile yet."""
    description = profile.description if description is None else description
    have_skills = {s.lower() for s in (profile.skills if skills is None else skills)}
    have_titles = {t.lower() for t in (profile.titles if titles is None else titles)}

    found = extract_from_description(description)
    found_skills, found_titles = list(found.skills), list(found.titles)
    resume = Resume.objects.filter(user_id=profile.user_id, status=Resume.Status.PARSED).first()
    if resume:
        cv = extract_from_resume(resume.raw_text)
        found_skills += cv.skills
        found_titles += cv.titles

    def fresh(values, have, limit):
        out = []
        for v in values:
            if v.lower() not in have and v not in out:
                out.append(v)
        return out[:limit]

    return Suggestions(
        skills=fresh(found_skills, have_skills, MAX_SUGGESTIONS),
        titles=fresh(found_titles, have_titles, 5),
    )
