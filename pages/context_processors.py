from django.conf import settings

from .site_config import load


def site(request):
    return {"site": load(settings.SITE_CONFIG_PATH)}
