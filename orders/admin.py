from django.contrib import admin

from .models import Service

admin.site.site_header = "Фото студио - администрация"
admin.site.site_title = "Фото студио"
admin.site.index_title = "Управление"


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "position", "is_active")
    list_editable = ("position", "is_active")
