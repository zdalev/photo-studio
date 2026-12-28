from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .forms import OrderForm
from .models import Order, Photo

DRAFT_SESSION_KEY = "draft_id"


def _create_draft(data):
    """Create the draft and its photos; remove the stored files if anything fails."""
    saved = []
    try:
        with transaction.atomic():
            order = Order.objects.create(
                name=data["name"],
                email=data["email"],
                phone=data["phone"],
                service=data["service"],
                description=data["description"],
                privacy_accepted_at=timezone.now(),
            )
            for upload in data["photos"]:
                photo = Photo.objects.create(
                    order=order, file=upload, original_name=upload.name[:255], size=upload.size
                )
                saved.append(photo.file.name)
    except Exception:
        for name in saved:
            default_storage.delete(name)
        raise
    return order


@require_http_methods(["GET", "POST"])
def order_form(request):
    form = OrderForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        order = _create_draft(form.cleaned_data)
        request.session[DRAFT_SESSION_KEY] = order.pk
        return redirect("review")
    return render(
        request,
        "orders/form.html",
        {
            "form": form,
            "max_files": settings.UPLOAD_MAX_FILES,
            "max_mb": settings.UPLOAD_MAX_FILE_MB,
        },
    )


def review(request):
    # Stub until batch 1.4: only proves the draft is linked to the session.
    draft = Order.objects.filter(pk=request.session.get(DRAFT_SESSION_KEY), status="draft").first()
    if draft is None:
        return redirect("order_form")
    return render(request, "orders/review.html", {"order": draft})
