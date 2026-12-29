import logging
import os

from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ClosedOrder, OpenOrder, Order, Photo, Service

logger = logging.getLogger(__name__)

STAFF_GROUP = "Служители"


@receiver(post_delete, sender=Photo)
def delete_photo_files(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
    default_storage.delete(instance.thumbnail_name)


@receiver(post_delete)
def remove_empty_order_folder(sender, instance, **kwargs):
    """Runs after the photos' own post_delete. A folder with an unknown file stays (data-safe)."""
    # no sender=: the admin deletes through the proxies (OpenOrder, ClosedOrder), which signal
    # with their own class
    if not isinstance(instance, Order):
        return
    # str(instance) is the order number only: no personal data in the log
    logger.info("Изтрита поръчка %s", instance)
    try:
        os.rmdir(default_storage.path(f"orders/{instance.pk}"))
    except OSError:
        pass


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
