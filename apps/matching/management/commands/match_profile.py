from django.core.management.base import BaseCommand, CommandError

from apps.matching.ranking import rank_jobs
from apps.resumes.models import Profile


class Command(BaseCommand):
    help = "Print the best-matching jobs for a user's profile (development check)."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--limit", type=int, default=20)
        parser.add_argument("--min-score", type=float, default=0)

    def handle(self, *args, email, limit, min_score, **options):
        profile = Profile.objects.filter(user__email__iexact=email).first()
        if profile is None:
            raise CommandError(f"No profile for {email}")
        matches = rank_jobs(profile.snapshot(), {"limit": limit, "min_score": min_score})
        for i, m in enumerate(matches, 1):
            b = m.breakdown
            parts = " ".join(
                f"{k}={b[k]['score']}" for k in ("skills", "title", "text", "seniority")
            )
            self.stdout.write(
                f"{i:>3}. {m.score:5.1f}  {m.job.title[:60]} @ {m.job.company_name[:30]} "
                f"[{m.job.source.key}]  {parts}  +{','.join(m.matched_skills[:5])}"
            )
        if not matches:
            self.stdout.write("No matches.")
