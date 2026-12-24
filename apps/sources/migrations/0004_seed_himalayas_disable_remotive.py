"""Step 4 decision: MVP sources are RemoteOK + Himalayas; Remotive exists but is disabled."""

from django.db import migrations


def forwards(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    Source.objects.update_or_create(
        key="himalayas", defaults={"name": "Himalayas", "kind": "remote_board", "enabled": True}
    )
    Source.objects.filter(key="remoteok").update(name="Remote OK")
    Source.objects.filter(key="remotive").update(enabled=False)


def backwards(apps, schema_editor):
    Source = apps.get_model("sources", "Source")
    Source.objects.filter(key="himalayas", jobs__isnull=True).delete()
    Source.objects.filter(key="remotive").update(enabled=True)


class Migration(migrations.Migration):
    dependencies = [("sources", "0003_source_last_fetch_at")]

    operations = [migrations.RunPython(forwards, backwards)]
