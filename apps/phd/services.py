"""PhD finder pipeline: universities in a region → active group leaders → grants → ranking."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.matching.text import TfidfScorer, tokenize

from .fields import FIELDS
from .models import PhdSearch, PhdSearchProfessor, PhdSearchUniversity, Professor, University
from .openalex import OpenAlex, OpenAlexError, short_id

logger = logging.getLogger(__name__)

MAX_UNIVERSITIES = 15
MAX_PROFESSORS = 50
MAX_AUTHORS_PER_PAPER = 25  # bigger papers are consortia: the last author isn't "the" supervisor
WORKS_PAGES = 2  # x200 works per field
CANDIDATES = 120
MIN_WORKS, MIN_H_INDEX = 20, 8  # below this it's usually a student or postdoc
MAX_AFFILIATIONS = 4  # more usually means OpenAlex merged several people with one name
ACTIVE_YEARS, GRANT_YEARS = 2, 3
FULL_ACTIVITY_PAPERS = 6
INTEREST_FULL_MARKS = 0.25
WEIGHTS = {"interest": 50, "activity": 30, "funding": 20}
KEEP_SEARCHES = 10
IN_PROGRESS = (PhdSearch.Status.PENDING, PhdSearch.Status.RUNNING)
REUSE_WINDOW = timedelta(minutes=5)
STALE_AFTER = timedelta(minutes=10)
UNIVERSITY_REFRESH = timedelta(days=30)

_WORK_SELECT = "id,title,publication_year,doi,authorships,primary_topic"
_AUTHOR_SELECT = (
    "id,display_name,orcid,works_count,cited_by_count,summary_stats,last_known_institutions,topics"
)
_INSTITUTION_SELECT = "id,display_name,geo,homepage_url,ror,type"
_AWARD_SELECT = (
    "id,display_name,start_year,amount,currency,funder,lead_investigator,landing_page_url,doi"
)


# --- starting a search ---------------------------------------------------------------------


def start_phd_search(user, data: dict) -> tuple[PhdSearch, bool]:
    from apps.resumes.services import get_profile

    fields = [f for f in data.get("fields") or [] if f in FIELDS]
    if not fields:
        raise ValidationError("Choose at least one field.")
    country = (data.get("country_code") or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise ValidationError("Choose a country.")

    running = (
        PhdSearch.objects.for_user(user)
        .filter(status__in=IN_PROGRESS, created_at__gte=timezone.now() - REUSE_WINDOW)
        .first()
    )
    if running:
        return running, False

    profile = get_profile(user)
    with transaction.atomic():
        search = PhdSearch.objects.create(
            user=user,
            fields=fields,
            country_code=country,
            country_name=(data.get("country_name") or "")[:100],
            region=(data.get("region") or "").strip()[:150],
            interests=(data.get("interests") or "").strip()[:2000],
            student_name=(data.get("student_name") or "").strip()[:100],
            start_term=(data.get("start_term") or "").strip()[:50],
            profile_snapshot=profile.snapshot(),
        )
        keep = PhdSearch.objects.for_user(user).values_list("id", flat=True)[:KEEP_SEARCHES]
        PhdSearch.objects.for_user(user).exclude(id__in=list(keep)).delete()

    from .tasks import run_phd_search

    transaction.on_commit(lambda: run_phd_search.delay(search.pk))
    return search, True


def is_stale(search: PhdSearch) -> bool:
    return search.status in IN_PROGRESS and timezone.now() - search.created_at > STALE_AFTER


def student_text(search: PhdSearch) -> str:
    """Everything we know about the student's interests: form text, profile and CV."""
    from apps.resumes.models import Resume

    snap = search.profile_snapshot or {}
    parts = [
        search.interests,
        " ".join(snap.get("titles") or []),
        " ".join(snap.get("skills") or []),
        snap.get("description") or "",
    ]
    resume = Resume.objects.for_user(search.user).filter(status=Resume.Status.PARSED).first()
    if resume:
        parts.append((resume.raw_text or "")[:4000])
    return "\n".join(p for p in parts if p).strip()


# --- execution (Celery) --------------------------------------------------------------------


def execute_phd_search(search_id: int, api: OpenAlex | None = None) -> PhdSearch | None:
    search = PhdSearch.objects.filter(pk=search_id).first()
    if search is None or search.status not in IN_PROGRESS:
        return search
    search.status, search.started_at = PhdSearch.Status.RUNNING, timezone.now()
    search.save(update_fields=["status", "started_at", "updated_at"])
    own = api is None
    api = api or OpenAlex()
    try:
        _run(search, api)
        search.status = PhdSearch.Status.DONE
    except OpenAlexError as exc:
        logger.warning("PhD search %s: OpenAlex failed: %s", search_id, exc)
        search.status = PhdSearch.Status.FAILED
        search.error = (
            "The research database (OpenAlex) didn't answer. Its free daily budget may be used "
            "up; please try again later."
        )
    except Exception as exc:
        logger.exception("PhD search %s failed", search_id)
        search.status, search.error = PhdSearch.Status.FAILED, f"Search failed: {exc}"[:1000]
    finally:
        if own:
            api.close()
    search.finished_at = timezone.now()
    search.save(update_fields=["status", "error", "finished_at", "updated_at"])
    logger.info("PhD search %s: %s (%s OpenAlex calls)", search_id, search.status, api.calls)
    return search


def _run(search: PhdSearch, api: OpenAlex) -> None:
    fields = [FIELDS[f] for f in search.fields if f in FIELDS]
    today = date.today()
    since = (today - timedelta(days=365 * ACTIVE_YEARS)).isoformat()

    universities, field_works = find_universities(api, search, fields, since)
    uni_ids = [u.openalex_id for u in universities]
    candidates = find_group_leaders(api, fields, uni_ids, since) if uni_ids else {}
    professors = load_professors(api, candidates)
    grants_by_uni, grants_by_author = find_grants(api, fields, uni_ids, today.year - GRANT_YEARS)
    ranked = rank_professors(student_text(search), professors, candidates, grants_by_author)

    with transaction.atomic():
        search.universities.all().delete()
        search.professors.all().delete()
        PhdSearchUniversity.objects.bulk_create(
            PhdSearchUniversity(
                search=search,
                university=u,
                rank=i,
                field_works=field_works[u.openalex_id],
                funded_projects=grants_by_uni.get(u.openalex_id, [])[:5],
            )
            for i, u in enumerate(universities, 1)
        )
        PhdSearchProfessor.objects.bulk_create(
            PhdSearchProfessor(search=search, rank=i, **row)
            for i, row in enumerate(ranked[:MAX_PROFESSORS], 1)
        )


# --- step 1: universities ------------------------------------------------------------------


def normalize_place(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = re.sub(r"\b(province|state|region|prefecture|county|of)\b", " ", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


# These can't award doctorates on their own (e.g. German/Dutch/Swiss/Austrian UAS).
_NON_DOCTORAL = re.compile(r"applied sciences|fachhochschule|hogeschool", re.IGNORECASE)


def awards_doctorates(university: University) -> bool:
    return not _NON_DOCTORAL.search(university.name)


def region_matches(wanted: str, university: University) -> bool:
    if not wanted:
        return True
    want = normalize_place(wanted)
    return bool(want) and want in {
        normalize_place(university.region),
        normalize_place(university.city),
    }


def find_universities(api, search, fields, since) -> tuple[list[University], dict]:
    counts: dict[str, dict[str, int]] = defaultdict(dict)
    country = search.country_code.lower()
    for field in fields:
        groups = api.group(
            "works",
            f"{field.works_filter()},authorships.institutions.country_code:{country},"
            f"from_publication_date:{since}",
            "authorships.institutions.id",
        )
        for g in groups:
            if g.get("key"):
                counts[short_id(g["key"])][field.key] = g.get("count", 0)

    _store_universities(api, list(counts))
    by_id = {u.openalex_id: u for u in University.objects.filter(openalex_id__in=list(counts))}
    eligible = [
        u
        for oid, u in by_id.items()
        if u.kind == "education"
        and awards_doctorates(u)
        and u.country_code == search.country_code
        and region_matches(search.region, u)
    ]
    eligible.sort(key=lambda u: -sum(counts[u.openalex_id].values()))
    top = eligible[:MAX_UNIVERSITIES]
    return top, {u.openalex_id: counts[u.openalex_id] for u in top}


def _store_universities(api, ids: list[str]) -> None:
    fresh = set(
        University.objects.filter(
            openalex_id__in=ids, updated_at__gte=timezone.now() - UNIVERSITY_REFRESH
        ).values_list("openalex_id", flat=True)
    )
    missing = [i for i in ids if i not in fresh]
    for item in api.by_ids("institutions", missing, _INSTITUTION_SELECT):
        geo = item.get("geo") or {}
        University.objects.update_or_create(
            openalex_id=short_id(item.get("id")),
            defaults={
                "name": (item.get("display_name") or "")[:300],
                "country_code": (geo.get("country_code") or "")[:2].upper(),
                "region": (geo.get("region") or "")[:150],
                "city": (geo.get("city") or "")[:150],
                "homepage_url": (item.get("homepage_url") or "")[:500],
                "ror": (item.get("ror") or "")[:200],
                "kind": (item.get("type") or "")[:30],
            },
        )


# --- step 2: group leaders from recent papers ---------------------------------------------


def find_group_leaders(api, fields, uni_ids: list[str], since: str) -> dict[str, dict]:
    """author id → {name, orcid, university, papers: [...], topics: Counter, fields: set}."""
    targets = set(uni_ids)
    found: dict[str, dict] = {}
    for field in fields:
        works = api.list(
            "works",
            f"{field.works_filter()},authorships.institutions.id:{'|'.join(uni_ids)},"
            f"from_publication_date:{since}",
            _WORK_SELECT,
            pages=WORKS_PAGES,
            sort="publication_date:desc",
        )
        for work in works:
            leader = _group_leader(work.get("authorships") or [], targets)
            if leader is None:
                continue
            authorship, uni = leader
            author = authorship.get("author") or {}
            aid = short_id(author.get("id"))
            if not aid:
                continue
            entry = found.setdefault(
                aid,
                {
                    "name": author.get("display_name") or "",
                    "orcid": author.get("orcid") or "",
                    "university": uni,
                    "papers": [],
                    "topics": Counter(),
                    "fields": set(),
                },
            )
            if len(entry["papers"]) < 50:
                entry["papers"].append(
                    {
                        "title": (work.get("title") or "")[:300],
                        "year": work.get("publication_year"),
                        "doi": work.get("doi") or "",
                    }
                )
            topic = (work.get("primary_topic") or {}).get("display_name")
            if topic:
                entry["topics"][topic] += 1
            entry["fields"].add(field.key)
    best = sorted(found.items(), key=lambda kv: -len(kv[1]["papers"]))[:CANDIDATES]
    return dict(best)


def _group_leader(authorships: list[dict], targets: set[str]):
    """The corresponding author at a target university, else the last author if there."""
    if not authorships or len(authorships) > MAX_AUTHORS_PER_PAPER:
        return None

    def target_of(a):
        for inst in a.get("institutions") or []:
            if short_id(inst.get("id")) in targets:
                return short_id(inst.get("id"))
        return None

    for a in authorships:
        if a.get("is_corresponding") and target_of(a):
            return a, target_of(a)
    last = authorships[-1]
    uni = target_of(last)
    return (last, uni) if uni else None


# --- step 3: professor details ----------------------------------------------------------------


def load_professors(api, candidates: dict[str, dict]) -> list[Professor]:
    if not candidates:
        return []
    unis = {
        u.openalex_id: u
        for u in University.objects.filter(
            openalex_id__in={c["university"] for c in candidates.values()}
        )
    }
    out = []
    for item in api.by_ids("authors", list(candidates), _AUTHOR_SELECT):
        aid = short_id(item.get("id"))
        cand = candidates.get(aid)
        if cand is None:
            continue
        affiliations = [short_id(i.get("id")) for i in item.get("last_known_institutions") or []]
        stats = item.get("summary_stats") or {}
        h_index = int(stats.get("h_index") or 0)
        works = int(item.get("works_count") or 0)
        if affiliations and cand["university"] not in affiliations:
            continue  # moved elsewhere
        if len(affiliations) > MAX_AFFILIATIONS or works < MIN_WORKS or h_index < MIN_H_INDEX:
            continue
        topics = [t.get("display_name") for t in (item.get("topics") or [])[:8]]
        prof, _ = Professor.objects.update_or_create(
            openalex_id=aid,
            defaults={
                "name": (item.get("display_name") or cand["name"])[:200],
                "orcid": (item.get("orcid") or cand["orcid"] or "")[:100],
                "university": unis.get(cand["university"]),
                "works_count": works,
                "cited_by_count": int(item.get("cited_by_count") or 0),
                "h_index": h_index,
                "topics": [t for t in topics if t],
            },
        )
        out.append(prof)
    return out


# --- step 4: grants ----------------------------------------------------------------------------


def find_grants(api, fields, uni_ids: list[str], from_year: int):
    """→ ({university id: [project, ...]}, {author id: [project, ...]})."""
    by_uni: dict[str, list] = defaultdict(list)
    by_author: dict[str, list] = defaultdict(list)
    if not uni_ids:
        return by_uni, by_author
    targets = set(uni_ids)
    seen = set()
    for field in fields:
        awards = api.list(
            "awards",
            f"start_year:>{from_year},lead_investigator.institutions.id:{'|'.join(uni_ids)},"
            f"{field.awards_filter()}",
            _AWARD_SELECT,
            per_page=100,
            sort="start_year:desc",
        )
        for award in awards:
            if award.get("id") in seen:
                continue
            seen.add(award.get("id"))
            lead = award.get("lead_investigator") or {}
            project = {
                "title": (award.get("display_name") or "")[:300],
                "funder": ((award.get("funder") or {}).get("display_name") or "")[:200],
                "start_year": award.get("start_year"),
                "amount": award.get("amount"),
                "currency": award.get("currency") or "",
                "url": award.get("landing_page_url") or award.get("doi") or "",
            }
            for inst in lead.get("institutions") or []:
                if short_id(inst.get("id")) in targets:
                    by_uni[short_id(inst.get("id"))].append(project)
                    break
            author_id = short_id((lead.get("author") or {}).get("id"))
            if author_id:
                by_author[author_id].append(project)
    return by_uni, by_author


# --- step 5: ranking ---------------------------------------------------------------------------


def rank_professors(text: str, professors, candidates, grants_by_author) -> list[dict]:
    if not professors:
        return []
    docs = []
    for p in professors:
        cand = candidates[p.openalex_id]
        titles = " ".join(w["title"] for w in cand["papers"][:15])
        docs.append(" ".join(p.topics) * 2 + " " + " ".join(cand["topics"]) + " " + titles)
    sims = TfidfScorer(docs).similarities(text) if text else None
    student_tokens = set(tokenize(text)) if text else set()

    rows = []
    for i, p in enumerate(professors):
        cand = candidates[p.openalex_id]
        grants = grants_by_author.get(p.openalex_id, [])[:3]
        parts = {
            "interest": None if sims is None else min(1.0, sims[i] / INTEREST_FULL_MARKS),
            "activity": min(1.0, len(cand["papers"]) / FULL_ACTIVITY_PAPERS),
            "funding": 1.0 if grants else 0.0,
        }
        available = {k: v for k, v in parts.items() if v is not None}
        total = 100 * sum(WEIGHTS[k] * v for k, v in available.items())
        total /= sum(WEIGHTS[k] for k in available)
        topic_names = list(dict.fromkeys([*p.topics, *cand["topics"]]))
        matched = [t for t in topic_names if student_tokens & set(tokenize(t))][:6]
        rows.append(
            {
                "professor": p,
                "score": round(total, 1),
                "score_breakdown": {
                    k: {"score": None if v is None else round(v, 3), "weight": WEIGHTS[k]}
                    for k, v in parts.items()
                },
                "fields": sorted(cand["fields"]),
                "pi_papers": len(cand["papers"]),
                "recent_works": cand["papers"][:3],
                "matched_terms": matched,
                "grants": grants,
            }
        )
    rows.sort(key=lambda r: (-r["score"], -r["pi_papers"], -r["professor"].h_index))
    return rows
