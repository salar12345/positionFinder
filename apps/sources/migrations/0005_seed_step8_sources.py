"""Step 8: Jobicy plus company career boards on Greenhouse, Lever and Ashby (all enabled).

Company lists live in each adapter (starter list); set Source.config["companies"] in the
admin to override them.
"""

from django.db import migrations

NEW = [
    ("jobicy", "Jobicy", "remote_board"),
    ("greenhouse", "Greenhouse", "company_board"),
    ("lever", "Lever", "company_board"),
    ("ashby", "Ashby", "company_board"),
]


def forwards(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    for key, name, kind in NEW:
        Source.objects.update_or_create(
            key=key, defaults={"name": name, "kind": kind, "enabled": True}
        )


def backwards(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    Source.objects.filter(key__in=[k for k, _, _ in NEW], jobs__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("sources", "0004_seed_himalayas_disable_remotive")]

    operations = [migrations.RunPython(forwards, backwards)]
