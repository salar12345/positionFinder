from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Resume


@receiver(post_delete, sender=Resume)
def delete_resume_file(sender, instance: Resume, **kwargs):
    """Remove the stored file once the deletion is committed (privacy requirement)."""
    if not instance.file:
        return
    storage, name = instance.file.storage, instance.file.name
    transaction.on_commit(lambda: storage.delete(name))
