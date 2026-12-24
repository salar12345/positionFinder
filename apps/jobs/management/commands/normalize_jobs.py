from django.core.management.base import BaseCommand

from apps.jobs.dedup import run_dedup
from apps.jobs.services import process_jobs


class Command(BaseCommand):
    help = "Normalize jobs (descriptions, titles, skills, regions, salary) and refresh dedup."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Re-normalize every job.")
        parser.add_argument("--dedup-only", action="store_true", help="Only regroup duplicates.")

    def handle(self, *args, all=False, dedup_only=False, **options):
        result = run_dedup() if dedup_only else process_jobs(outdated_only=not all)
        self.stdout.write(self.style.SUCCESS(", ".join(f"{k}={v}" for k, v in result.items())))
