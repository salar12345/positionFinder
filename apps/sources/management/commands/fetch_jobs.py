from django.core.management.base import BaseCommand, CommandError

from apps.sources.ingest import ingest_source
from apps.sources.models import Source
from apps.sources.registry import adapter_keys


class Command(BaseCommand):
    help = "Fetch jobs from job sources and store them (respects each source's interval)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source", action="append", dest="sources", help="Source key (repeatable)."
        )
        parser.add_argument(
            "--force", action="store_true", help="Ignore the politeness interval / disabled flag."
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Fetch and map, but don't save anything."
        )
        parser.add_argument(
            "--max-items", type=int, help="Override the per-fetch cap (handy with --dry-run)."
        )

    def handle(self, *args, sources=None, force=False, dry_run=False, max_items=None, **opts):
        known = set(adapter_keys())
        if sources:
            unknown = set(sources) - known
            if unknown:
                raise CommandError(f"Unknown source(s): {', '.join(sorted(unknown))}")
            keys = sources
        else:
            keys = list(Source.objects.filter(enabled=True).values_list("key", flat=True))

        for key in keys:
            result = ingest_source(
                key, force=force or dry_run, dry_run=dry_run, max_items=max_items
            )
            style = {"done": self.style.SUCCESS, "failed": self.style.ERROR}.get(
                result.status, self.style.WARNING
            )
            self.stdout.write(
                style(
                    f"{key:10} {result.status:8} fetched={result.fetched} "
                    f"created={result.created} updated={result.updated} "
                    f"skipped={result.skipped} closed={result.closed} "
                    f"{result.duration:.1f}s {result.reason}"
                )
            )
            for job in result.jobs[:3]:
                salary = (
                    f"{job.salary_min}-{job.salary_max} {job.salary_currency}/{job.salary_period}"
                    if job.salary_min or job.salary_max
                    else job.salary_text or "-"
                )
                self.stdout.write(
                    f"    · {job.title} | {job.company_name} | {job.location_raw} | "
                    f"{job.employment_type} | {salary} | {job.posted_at:%Y-%m-%d} | {job.url}"
                    if job.posted_at
                    else f"    · {job.title} | {job.company_name} | {job.url}"
                )
