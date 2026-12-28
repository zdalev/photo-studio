from django import forms
from django.conf import settings
from django.core.validators import RegexValidator

from .images import validate_photo
from .models import Service

GENERIC_ERROR = "Нещо се обърка. Моля, проверете данните и опитайте отново."


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if not data:  # Django's docs version returns [] here even when required
            single(None, initial)
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        return [single(d, initial) for d in data]


class PhotosForm(forms.Form):
    """Photo upload with the shared limits. `existing` = photos the draft already has."""

    photos = MultipleFileField(
        label="Снимки",
        widget=MultipleFileInput(attrs={"accept": "image/*,.heic,.heif"}),
    )

    def __init__(self, *args, existing=0, photos_required=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.existing = existing
        self.fields["photos"].required = photos_required

    def clean_photos(self):
        photos = self.cleaned_data["photos"]
        errors = []
        if self.existing + len(photos) > settings.UPLOAD_MAX_FILES:
            raise forms.ValidationError(
                "Една поръчка може да има най-много %(max)s снимки.",
                params={"max": settings.UPLOAD_MAX_FILES},
            )
        for photo in photos:
            try:
                validate_photo(photo)
            except forms.ValidationError as e:
                errors.extend(e.error_list)
        if errors:
            raise forms.ValidationError(errors)
        return photos


class OrderForm(PhotosForm):
    field_order = ["name", "email", "phone", "service", "description", "photos", "privacy"]

    name = forms.CharField(
        label="Име", max_length=100, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    email = forms.EmailField(
        label="Имейл", widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )
    phone = forms.CharField(
        label="Телефон",
        max_length=20,
        validators=[
            RegexValidator(
                r"^[0-9 +\-()]{6,20}$",
                "Телефонът може да съдържа цифри, интервали и + - ( ), от 6 до 20 знака.",
            )
        ],
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    service = forms.ModelChoiceField(
        label="Услуга",
        queryset=Service.objects.filter(is_active=True),
        required=False,
        empty_label="- изберете услуга -",
    )
    description = forms.CharField(
        label="Описание", required=False, widget=forms.Textarea(attrs={"rows": 5})
    )
    privacy = forms.BooleanField(
        label="Съгласен съм с обработката на данните и снимките ми, включително на деца",
        error_messages={"required": "Без съгласие не можем да приемем поръчката."},
    )
    # Honeypot: hidden by CSS, neutral name. Filled = bot (or an autofilled browser).
    website = forms.CharField(
        required=False,
        label="Уебсайт",
        widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}),
    )

    def clean(self):
        data = super().clean()
        if data.get("website"):
            raise forms.ValidationError(GENERIC_ERROR)
        if not data.get("service") and not data.get("description", "").strip():
            self.add_error("description", "Изберете услуга или опишете какво искате.")
        return data
