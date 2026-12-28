from django.conf import settings
from django.contrib import messages
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .emails import send_order_emails
from .forms import OrderForm, PhotosForm
from .images import make_thumbnail
from .models import Order, Photo

DRAFT_SESSION_KEY = "draft_id"
MISSING_DRAFT = (
    "Не намерихме вашата поръчка. Може да е изтекла след 24 часа или бисквитките "
    "да са блокирани. Моля, разрешете бисквитките за този сайт и започнете отново."
)


def _draft(request):
    pk = request.session.get(DRAFT_SESSION_KEY)
    return Order.objects.filter(pk=pk, status=Order.Status.DRAFT).first() if pk else None


def _no_draft(request):
    messages.error(request, MISSING_DRAFT)
    return redirect("order_form")


def _save_photos(order, uploads):
    """Store the uploads as Photo rows; remove the stored files if anything fails."""
    saved = []
    try:
        with transaction.atomic():
            for upload in uploads:
                photo = Photo.objects.create(
                    order=order, file=upload, original_name=upload.name[:255], size=upload.size
                )
                saved.append(photo.file.name)
    except Exception:
        for name in saved:
            default_storage.delete(name)
        raise


def _create_draft(data):
    with transaction.atomic():
        order = Order.objects.create(
            name=data["name"],
            email=data["email"],
            phone=data["phone"],
            service=data["service"],
            description=data["description"],
            privacy_accepted_at=timezone.now(),
        )
        _save_photos(order, data["photos"])
    return order


@require_http_methods(["GET", "POST"])
def order_form(request):
    draft = _draft(request)  # a draft in the session = edit mode
    kwargs = {"existing": draft.photos.count(), "photos_required": False} if draft else {}
    initial = (
        {f: getattr(draft, f) for f in ("name", "email", "phone", "service", "description")}
        if draft
        else None
    )
    form = OrderForm(request.POST or None, request.FILES or None, initial=initial, **kwargs)
    if draft:
        del form.fields["privacy"]  # consent was given on the first pass
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if draft:
            for field in ("name", "email", "phone", "service", "description"):
                setattr(draft, field, data[field])
            with transaction.atomic():
                draft.save()
                _save_photos(draft, data["photos"])
            return redirect("review")
        request.session[DRAFT_SESSION_KEY] = _create_draft(data).pk
        return redirect("review")
    return render(
        request,
        "orders/form.html",
        {
            "form": form,
            "editing": draft is not None,
            "max_files": settings.UPLOAD_MAX_FILES,
            "max_mb": settings.UPLOAD_MAX_FILE_MB,
        },
    )


@require_http_methods(["GET", "POST"])
def review(request):
    draft = _draft(request)
    if draft is None:
        return _no_draft(request)
    photos = list(draft.photos.all())
    add_form = PhotosForm(request.POST or None, request.FILES or None, existing=len(photos))
    if request.method == "POST" and add_form.is_valid():
        _save_photos(draft, add_form.cleaned_data["photos"])
        return redirect("review")
    return render(
        request,
        "orders/review.html",
        {
            "order": draft,
            "photos": photos,
            "add_form": add_form,
            "max_files": settings.UPLOAD_MAX_FILES,
            "max_mb": settings.UPLOAD_MAX_FILE_MB,
        },
    )


@require_POST
def new_order(request):
    """Drop only this session's draft (the post_delete signal removes its files)."""
    draft = _draft(request)
    if draft is not None:
        draft.delete()
    request.session.pop(DRAFT_SESSION_KEY, None)
    return redirect("order_form")


def _own_photo(request, photo_id):
    """The photo, only if it belongs to this session's draft; 404 otherwise (also for others)."""
    draft = _draft(request)
    if draft is None:
        raise Http404
    return get_object_or_404(Photo, pk=photo_id, order=draft)


@require_GET
def thumbnail(request, photo_id):
    response = FileResponse(default_storage.open(make_thumbnail(_own_photo(request, photo_id))))
    response["Cache-Control"] = "private, max-age=300"
    return response


@require_POST
def remove_photo(request, photo_id):
    _own_photo(request, photo_id).delete()  # the post_delete signal removes the files
    return redirect("review")


@require_POST
def send(request):
    draft = _draft(request)
    if draft is None:  # also a second click or refresh after sending
        return _no_draft(request)
    if not draft.photos.exists():
        messages.error(request, "Добавете поне една снимка, преди да изпратите поръчката.")
        return redirect("review")
    draft.submit()
    transaction.on_commit(lambda: send_order_emails(draft))
    del request.session[DRAFT_SESSION_KEY]
    request.session["sent_number"] = draft.number
    return redirect("thanks")


@require_GET
def thanks(request):
    number = request.session.get("sent_number")
    if not number:
        return _no_draft(request)
    return render(request, "orders/thanks.html", {"number": number})
