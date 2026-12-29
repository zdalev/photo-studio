import qrcode
from django.conf import settings
from django.http import Http404, HttpResponse
from django.middleware.csrf import REASON_NO_CSRF_COOKIE
from django.shortcuts import render
from django.views.decorators.http import require_GET
from qrcode.image.svg import SvgPathFillImage

from orders.models import Service

from .site_config import load


def home(request):
    services = Service.objects.filter(is_active=True)  # Meta.ordering = position, name
    return render(request, "pages/home.html", {"services": services})


def contacts(request):
    return render(request, "pages/contacts.html")


def social(request):
    return render(request, "pages/social.html")


@require_GET
def qr_svg(request, key):
    """QR of a configured network URL (never user input); white background suits dark footers."""
    urls = {n["key"]: n["url"] for n in load(settings.SITE_CONFIG_PATH)["social"]}
    if key not in urls:
        raise Http404
    svg = qrcode.make(urls[key], image_factory=SvgPathFillImage).to_string()
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "public, max-age=86400"
    return response


def privacy(request):
    context = {
        "draft_hours": settings.DRAFT_RETENTION_HOURS,
        "closed_days": settings.CLOSED_ORDER_RETENTION_DAYS,
        "session_cookie": settings.SESSION_COOKIE_NAME,
        "csrf_cookie": settings.CSRF_COOKIE_NAME,
    }
    return render(request, "pages/privacy.html", context)


def csrf_failure(request, reason=""):
    if reason == REASON_NO_CSRF_COOKIE:
        message = "Моля, разрешете бисквитките за този сайт, за да изпратите поръчка."
    else:
        message = "Страницата е изтекла. Моля, презаредете я и опитайте отново."
    return render(request, "403.html", {"message": message}, status=403)
