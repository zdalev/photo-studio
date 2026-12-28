from django.apps import AppConfig
from django.conf import settings


class PagesConfig(AppConfig):
    name = "pages"

    def ready(self):
        from .site_config import load

        load(settings.SITE_CONFIG_PATH)  # fail at start, not on the first visitor
