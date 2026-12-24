"""Link the same job posted on different sources to one canonical row."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from django.db.models.functions import Length

from .models import Job
from .normalize.keys import title_key

logger = logging.getLogger(__name__)

SIMILARITY = 0.90


@dataclass
class _Row:
    id: int
    source_id: int
    company_key: str
    title: str
    fingerprint: str
    has_salary: bool
    description_len: int
    first_seen_at: object
    duplicate_of_id: int | None


class _UnionFind:
    """Union-find where a group may contain at most one job per source."""

    def __init__(self, rows: list[_Row]):
        self.parent = {r.id: r.id for r in rows}
        self.sources = {r.id: {r.source_id} for r in rows}

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb or self.sources[ra] & self.sources[rb]:
            return False  # already together, or would put two jobs of one source together
        self.parent[ra] = rb
        self.sources[rb] |= self.sources.pop(ra)
        return True


def _load() -> list[_Row]:
    rows = (
        Job.objects.filter(is_active=True)
        .exclude(fingerprint="")
        .annotate(description_len=Length("description"))
        .values_list(
            "id",
            "source_id",
            "company_key",
            "title",
            "fingerprint",
            "salary_min",
            "description_len",
            "first_seen_at",
            "duplicate_of_id",
        )  # fmt: skip
    )
    return [
        _Row(r[0], r[1], r[2], r[3], r[4], r[5] is not None, r[6] or 0, r[7], r[8]) for r in rows
    ]


def _group(rows: list[_Row]) -> _UnionFind:
    uf = _UnionFind(rows)
    # 1) identical fingerprints from different sources
    by_fp: dict[str, list[_Row]] = defaultdict(list)
    for row in rows:
        by_fp[row.fingerprint].append(row)
    for group in by_fp.values():
        for row in group[1:]:
            uf.union(row.id, group[0].id)
    # 2) same company, very similar titles, different sources
    by_company: dict[str, list[_Row]] = defaultdict(list)
    for row in rows:
        if row.company_key:
            by_company[row.company_key].append(row)
    for group in by_company.values():
        if len({r.source_id for r in group}) < 2:
            continue
        keys = {r.id: title_key(r.title) for r in group}
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if a.source_id == b.source_id or uf.find(a.id) == uf.find(b.id):
                    continue
                if SequenceMatcher(None, keys[a.id], keys[b.id]).ratio() >= SIMILARITY:
                    uf.union(a.id, b.id)
    return uf


def _best(group: list[_Row]) -> _Row:
    return max(
        group,
        key=lambda r: (r.has_salary, r.description_len, -r.first_seen_at.timestamp(), -r.id),
    )


def run_dedup() -> dict:
    """Recompute duplicate links for all active jobs. Returns counts."""
    rows = _load()
    uf = _group(rows)
    components: dict[int, list[_Row]] = defaultdict(list)
    for row in rows:
        components[uf.find(row.id)].append(row)

    target: dict[int, int | None] = {}
    groups = 0
    for group in components.values():
        if len(group) == 1:
            target[group[0].id] = None
            continue
        groups += 1
        canonical = _best(group)
        for row in group:
            target[row.id] = None if row.id == canonical.id else canonical.id

    changed = [row for row in rows if target[row.id] != row.duplicate_of_id]
    jobs = []
    for row in changed:
        job = Job(id=row.id)
        job.duplicate_of_id = target[row.id]
        jobs.append(job)
    Job.objects.bulk_update(jobs, ["duplicate_of"], batch_size=500)

    # Inactive jobs must not stay canonical for active duplicates.
    stale = Job.objects.filter(is_active=True, duplicate_of__is_active=False)
    cleared = stale.update(duplicate_of=None)

    duplicates = sum(1 for v in target.values() if v is not None)
    result = {"groups": groups, "duplicates": duplicates, "changed": len(changed) + cleared}
    logger.info("dedup: %s", result)
    return result
