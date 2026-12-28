from django.apps import AppConfig
from django.db.models.signals import post_migrate


class OrdersConfig(AppConfig):
    name = "orders"
    verbose_name = "Поръчки"

    def ready(self):
        from . import signals

        post_migrate.connect(signals.create_staff_group, sender=self)
