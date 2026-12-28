from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ClosedOrder, OpenOrder, Photo, Service

STAFF_GROUP = "Служители"


@receiver(post_delete, sender=Photo)
def delete_photo_files(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
    default_storage.delete(instance.thumbnail_name)


def create_staff_group(sender, **kwargs):
    """Idempotent: runs after every migrate/flush, after auth made the permissions."""
    codenames = {OpenOrder: ("view", "change"), ClosedOrder: ("view", "change")}
    codenames[Service] = ("view", "add", "change")
    perms = []
    for model, actions in codenames.items():
        # proxy models have their own content type and permissions
        ct = ContentType.objects.get_for_model(model, for_concrete_model=False)
        perms += Permission.objects.filter(
            content_type=ct, codename__in=[f"{a}_{model._meta.model_name}" for a in actions]
        )
    group, _ = Group.objects.get_or_create(name=STAFF_GROUP)
    group.permissions.set(perms)
