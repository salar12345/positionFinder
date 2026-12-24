"""Create the two MVP sources approved in Step 0 (RemoteOK, Remotive)."""

from django.db import migrations

MVP_SOURCES = [
    {"key": "remoteok", "name": "RemoteOK", "kind": "remote_board"},
    {"key": "remotive", "name": "Remotive", "kind": "remote_board"},
]


def seed(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    for data in MVP_SOURCES:
        Source.objects.get_or_create(key=data["key"], defaults={**data, "enabled": True})


def unseed(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    Source.objects.filter(key__in=[s["key"] for s in MVP_SOURCES], jobs__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("sources", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
