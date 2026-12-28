from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_migrate


class OrdersConfig(AppConfig):
    name = "orders"
    verbose_name = "Поръчки"

    def ready(self):
        from PIL import Image
        from pillow_heif import register_heif_opener

        from . import signals

        post_migrate.connect(signals.create_staff_group, sender=self)
        register_heif_opener()
        Image.MAX_IMAGE_PIXELS = settings.UPLOAD_MAX_PIXELS
