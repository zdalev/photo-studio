from django.middleware.csrf import REASON_NO_CSRF_COOKIE
from django.shortcuts import render


def home(request):
    return render(request, "pages/home.html")


def privacy(request):
    return render(request, "pages/privacy.html")


def csrf_failure(request, reason=""):
    if reason == REASON_NO_CSRF_COOKIE:
        message = "Моля, разрешете бисквитките за този сайт, за да изпратите поръчка."
    else:
        message = "Страницата е изтекла. Моля, презаредете я и опитайте отново."
    return render(request, "403.html", {"message": message}, status=403)
