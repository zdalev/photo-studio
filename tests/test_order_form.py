import re
from pathlib import Path

import pytest
from django.core.files.storage import default_storage
from django.test import Client
from PIL import Image

from orders.models import Order, Photo
from tests import images

URL = "/porachka/"


@pytest.fixture
def valid():
    def build(**over):
        data = {
            "name": "Тест Тестов",
            "email": "test@example.com",
            "phone": "+359 88 123 4567",
            "description": "Моля, обработка.",
            "privacy": "on",
            "website": "",
            "photos": [images.jpeg()],
        }
        data.update(over)
        return data

    return build


def assert_nothing_saved(response, text=None):
    from django.conf import settings

    assert response.status_code == 200
    assert Order.objects.count() == 0
    assert Photo.objects.count() == 0
    assert not [f for f in Path(settings.MEDIA_ROOT).rglob("*") if f.is_file()]
    if text:
        assert text in response.content.decode()


@pytest.mark.django_db
def test_form_page_ok(client):
    body = client.get(URL).content.decode()
    assert 'enctype="multipart/form-data"' in body
    assert "multiple" in body and "image/*,.heic,.heif" in body
    assert 'name="privacy"' in body and "checked" not in body
    assert 'tabindex="-1"' in body and 'autocomplete="off"' in body
    assert 'type="hidden" name="website"' not in body


@pytest.mark.django_db
def test_valid_post_with_five_formats(client, valid):
    files = [images.jpeg(), images.mpo(), images.png(), images.webp(), images.heic()]
    response = client.post(URL, valid(photos=files))
    assert response.status_code == 302 and response.url == "/porachka/pregled/"
    order = Order.objects.get()
    assert order.status == "draft" and order.number is None and order.privacy_accepted_at
    assert order.photos.count() == 5 and Photo.objects.count() == 5
    assert client.session["draft_id"] == order.pk
    for photo in order.photos.all():
        assert photo.file.name.startswith(f"orders/{order.pk}/")
        assert re.fullmatch(
            rf"orders/{order.pk}/[0-9a-f]{{32}}\.(jpg|png|webp|heic)", photo.file.name
        )
        assert Path(photo.file.name).stem != Path(photo.original_name).stem
        assert default_storage.exists(photo.file.name)
    assert "Снимки (5)" in client.get("/porachka/pregled/").content.decode()


@pytest.mark.django_db
def test_review_without_draft_redirects(client):
    assert client.get("/porachka/pregled/").status_code == 302


@pytest.mark.django_db
@pytest.mark.parametrize(
    "over, text",
    [
        ({"photos": [images.fake_jpg()]}, "не е поддържана снимка"),
        ({"photos": [images.gif()]}, "не е поддържана снимка"),
        ({"photos": []}, "Това поле е задължително"),
        ({"service": "", "description": ""}, "Изберете услуга или опишете"),
        ({"privacy": ""}, "Без съгласие"),
        ({"email": "nope"}, "имейл адрес"),
        ({"phone": "abc"}, "Телефонът може да съдържа"),
        ({"phone": "123"}, "Телефонът може да съдържа"),
        ({"website": "http://spam.example"}, "Нещо се обърка"),
    ],
)
def test_invalid_posts_save_nothing(client, valid, over, text):
    response = client.post(URL, valid(**over), headers={"accept-language": "en"})
    assert_nothing_saved(response, text)
    body = response.content.decode()
    assert 'lang="bg"' in body and "This field is required" not in body


@pytest.mark.django_db
def test_honeypot_error_does_not_name_the_trap(client, valid):
    body = client.post(URL, valid(website="x")).content.decode()
    errors = body.split('class="form-errors"')[1].split("</div>")[0]
    assert "Нещо се обърка" in errors
    assert not any(w in errors.lower() for w in ("website", "уебсайт", "спам", "робот"))


@pytest.mark.django_db
def test_oversize_file(client, valid, settings):
    settings.UPLOAD_MAX_FILE_MB = 0.0001  # ~100 bytes
    big = images.upload("big.jpg", images.make_image("JPEG", size=(300, 300), quality=95))
    assert_nothing_saved(client.post(URL, valid(photos=[big])), "твърде голям")


@pytest.mark.django_db
def test_too_many_files(client, valid, settings):
    settings.UPLOAD_MAX_FILES = 2
    files = [images.jpeg(f"{i}.jpg") for i in range(3)]
    assert_nothing_saved(client.post(URL, valid(photos=files)), "най-много 2 снимки")


@pytest.mark.django_db
def test_31_files_get_form_error(client, valid):
    files = [images.jpeg(f"{i}.jpg") for i in range(31)]
    assert_nothing_saved(client.post(URL, valid(photos=files)), "най-много 30 снимки")


@pytest.mark.django_db
def test_101_files_get_bulgarian_400(valid):
    client = Client(raise_request_exception=False)
    response = client.post(URL, valid(photos=[images.jpeg(f"{i}.jpg") for i in range(101)]))
    assert response.status_code == 400
    assert "Неправилна заявка" in response.content.decode()
    assert Order.objects.count() == 0


@pytest.mark.django_db
def test_pixel_cap(client, valid, settings):
    settings.UPLOAD_MAX_PIXELS = 1000
    ok = client.post(URL, valid(photos=[images.light_png((40, 25))]))  # exactly 1000
    assert ok.status_code == 302
    Order.objects.all().delete()
    over = client.post(URL, valid(photos=[images.light_png((40, 26))]))  # one row more
    assert_nothing_saved(over, "твърде голяма резолюция")


@pytest.mark.django_db
def test_pixel_cap_above_twice_the_limit(client, valid, settings, monkeypatch):
    settings.UPLOAD_MAX_PIXELS = 1000
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)  # Pillow raises above 2x
    response = client.post(URL, valid(photos=[images.light_png((100, 100))]))
    assert_nothing_saved(response, "не е поддържана снимка")


@pytest.mark.django_db
def test_inactive_service_not_accepted(client, valid):
    from orders.models import Service

    s = Service.objects.create(name="Скрита", is_active=False)
    assert_nothing_saved(client.post(URL, valid(service=s.pk)), "валиден избор")
