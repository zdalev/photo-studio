import logging
import re
import shutil
import tempfile
import zipfile

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.options import ActionLocation
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.dateformat import format as date_format
from django.utils.html import format_html
from django.utils.timezone import localtime

from .images import make_thumbnail
from .models import ClosedOrder, OpenOrder, Order, Photo, Service

logger = logging.getLogger(__name__)

admin.site.site_header = "Фото студио - администрация"
admin.site.site_title = "Фото студио"
admin.site.index_title = "Управление"


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "position", "is_active")
    list_editable = ("position", "is_active")


class StatusFilter(admin.SimpleListFilter):
    """All four real statuses; the default filter would also offer "Чернова"."""

    title = "Статус"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return [c for c in Order.Status.choices if c[0] != Order.Status.DRAFT]

    def queryset(self, request, queryset):
        return queryset.filter(status=self.value()) if self.value() else queryset


class PhotoInline(admin.TabularInline):
    """Read-only thumbnails with a download link; permissions come from the parent order."""

    model = Photo
    extra = 0
    fields = ("thumbnail", "original_name", "size", "download")
    readonly_fields = fields

    # The staff group has no Photo permissions: the order's own permission decides.
    def has_view_permission(self, request, obj=None):
        return True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @staticmethod
    def _url(name, photo):
        # the closed order's photos are served by the history admin, the others by the open one
        model = "closedorder" if photo.order.status == Order.Status.CLOSED else "openorder"
        return reverse(f"admin:orders_{model}_{name}", args=[photo.order_id, photo.pk])

    @admin.display(description="Снимка")
    def thumbnail(self, photo):
        return format_html(
            '<img src="{}" alt="{}" class="photo-thumb">',
            self._url("thumb", photo),
            photo.original_name,
        )

    @admin.display(description="Оригинал")
    def download(self, photo):
        return format_html('<a href="{}">Свали</a>', self._url("download", photo))


def entry_name(n, photo):
    """`NN_<base name>`: no path parts, no control characters; the NN_ prefix hides nothing."""
    base = photo.original_name.replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base)
    return f"{n:02d}_{base or 'snimka'}"


class BaseOrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "submitted",
        "name",
        "service",
        "status",
        "photo_count",
        "email_warning",
    )
    list_display_links = ("order_number",)
    list_filter = (StatusFilter, "service", "submitted_at")
    list_select_related = ("service",)
    search_fields = ("number", "name", "email", "phone")
    ordering = ("-submitted_at",)
    inlines = [PhotoInline]
    fieldsets = (
        (
            "Клиент",
            {
                "fields": (
                    "number",
                    "name",
                    "email",
                    "phone",
                    "service",
                    "description",
                    "submitted_at",
                    "closed_at",
                    "privacy_accepted_at",
                    "confirmation_sent",
                    "alert_sent",
                    "all_photos",
                )
            },
        ),
        ("Обработка", {"fields": ("status", "internal_notes")}),
    )
    readonly_fields = fieldsets[0][1]["fields"]
    list_status = ()  # set by the subclasses

    class Media:
        css = {"all": ["css/admin.css"]}

    def get_queryset(self, request):
        qs = super().get_queryset(request).filter(status__in=self.list_status)
        return qs.annotate(_photos=Count("photos"))

    @admin.display(description="Номер", ordering="number")
    def order_number(self, obj):
        return format_html('<span class="order-number">{}</span>', obj.number)

    @admin.display(description="Изпратена", ordering="submitted_at")
    def submitted(self, obj):
        # short date so the open-orders list fits at 1280 px
        return date_format(localtime(obj.submitted_at), "d.m.Y H:i") if obj.submitted_at else "-"

    @admin.display(description="Снимки", ordering="_photos")
    def photo_count(self, obj):
        return obj._photos

    @admin.display(description="Имейл")
    def email_warning(self, obj):
        missing = [
            label
            for label, sent in (("клиент", obj.confirmation_sent), ("известие", obj.alert_sent))
            if not sent
        ]
        if not missing:
            return ""
        return format_html(
            '<span class="email-warning" title="Имейлът не е изпратен">⚠ {}</span>',
            ", ".join(missing),
        )

    @admin.display(description="Всички снимки")
    def all_photos(self, obj):
        url = reverse(f"admin:{self.opts.app_label}_{self.opts.model_name}_zip", args=[obj.pk])
        return format_html(
            '<a href="{}">Свали всички снимки (ZIP)</a> ({})', url, obj.photos.count()
        )

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "status":
            kwargs["choices"] = [c for c in Order.Status.choices if c[0] != Order.Status.DRAFT]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data and obj.status != Order.Status.CLOSED:
            obj.closed_at = None  # reopened by hand
        super().save_model(request, obj, form, change)
        if "status" in form.changed_data and obj.status == Order.Status.CLOSED:
            obj.close()

    def get_action_choices(
        self, request, default_choices=None, action_location=ActionLocation.CHANGE_LIST
    ):
        # the default blank label is "- Select an option -" (untranslated in Bulgarian)
        return super().get_action_choices(request, [("", "- Изберете действие -")], action_location)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    # Photo files: admin_view checks only is_staff, so each view checks the permission itself.
    def get_urls(self):
        prefix = f"{self.opts.app_label}_{self.opts.model_name}"
        wrap = self.admin_site.admin_view
        custom = [
            path(
                "<int:order_id>/snimka/<int:photo_id>/",
                wrap(self.thumb_view),
                name=f"{prefix}_thumb",
            ),
            path(
                "<int:order_id>/snimka/<int:photo_id>/svali/",
                wrap(self.download_view),
                name=f"{prefix}_download",
            ),
            path("<int:order_id>/zip/", wrap(self.zip_view), name=f"{prefix}_zip"),
        ]
        return custom + super().get_urls()  # before the default patterns, which match anything

    def _order(self, request, order_id):
        order = get_object_or_404(self.get_queryset(request), pk=order_id)
        if not self.has_view_permission(request, order):
            raise PermissionDenied
        return order

    def _photo(self, request, order_id, photo_id):
        order = self._order(request, order_id)
        return get_object_or_404(Photo, pk=photo_id, order=order)

    def thumb_view(self, request, order_id, photo_id):
        photo = self._photo(request, order_id, photo_id)
        response = FileResponse(default_storage.open(make_thumbnail(photo)))
        response["Cache-Control"] = "private, max-age=300"
        return response

    def zip_view(self, request, order_id):
        order = self._order(request, order_id)
        # anonymous temp file: never the whole ZIP in memory; closed by the response
        tmp = tempfile.TemporaryFile(dir=settings.FILE_UPLOAD_TEMP_DIR)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as zf:  # photos are already compressed
            for n, photo in enumerate(order.photos.all(), 1):
                try:
                    src = photo.file.open("rb")
                except FileNotFoundError:  # log only the order number, no personal data
                    logger.warning("Липсва файл към поръчка %s", order.number)
                    continue
                with src, zf.open(entry_name(n, photo), "w") as dst:
                    shutil.copyfileobj(src, dst)
        tmp.seek(0)  # FileResponse measures Content-Length from the current position
        response = FileResponse(tmp, as_attachment=True, filename=f"{order.number}.zip")
        response["Cache-Control"] = "private, no-store"
        return response

    def download_view(self, request, order_id, photo_id):
        photo = self._photo(request, order_id, photo_id)
        try:
            src = photo.file.open("rb")
        except FileNotFoundError:
            logger.warning("Липсва файл към поръчка %s", photo.order.number)
            raise Http404("Файлът липсва.") from None
        return FileResponse(src, as_attachment=True, filename=photo.original_name)


@admin.register(OpenOrder)
class OpenOrderAdmin(BaseOrderAdmin):
    list_status = Order.OPEN_STATUSES
    actions = ["close_selected"]

    @admin.action(description="Затвори избраните", permissions=["change"])
    def close_selected(self, request, queryset):
        for order in queryset:
            order.close()
        self.message_user(request, f"Затворени поръчки: {len(queryset)}.", messages.SUCCESS)


@admin.register(ClosedOrder)
class ClosedOrderAdmin(BaseOrderAdmin):
    list_status = (Order.Status.CLOSED,)
    actions = ["reopen_selected"]

    @admin.action(description="Отвори отново", permissions=["change"])
    def reopen_selected(self, request, queryset):
        for order in queryset:
            order.reopen()
        self.message_user(request, f"Отворени отново: {len(queryset)}.", messages.SUCCESS)
