from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from orders.models import Order, Photo
from tests import images
from tests.test_order_form import valid  # noqa: F401  (fixture)

FORM = "/porachka/"
REVIEW = "/porachka/pregled/"


@pytest.fixture
def draft(client, valid):  # noqa: F811
    client.post(FORM, valid(photos=[images.jpeg(), images.heic()]))
    return Order.objects.get()


@pytest.mark.django_db
def test_review_lists_details_and_thumbnails(client, draft):
    body = client.get(REVIEW).content.decode()
    assert "Тест Тестов" in body and "test@example.com" in body and "Снимки (2)" in body
    for photo in draft.photos.all():  # HEIC too
        assert f"/porachka/snimka/{photo.pk}/" in body
        response = client.get(f"/porachka/snimka/{photo.pk}/")
        assert response.status_code == 200 and response["Content-Type"] == "image/jpeg"
        assert "private" in response["Cache-Control"]
    assert "Изпрати" in body and "Премахни" in body


@pytest.mark.django_db
def test_no_draft_goes_to_step_one_with_cookie_hint(client):
    response = client.get(REVIEW, follow=True)
    assert response.redirect_chain[-1][0] == FORM
    assert "разрешете бисквитките" in response.content.decode()


@pytest.mark.django_db
def test_remove_deletes_row_and_files(client, draft):
    photo = draft.photos.first()
    client.get(f"/porachka/snimka/{photo.pk}/")  # makes the thumbnail
    path, thumb = photo.file.path, photo.thumbnail_name
    assert client.post(f"/porachka/snimka/{photo.pk}/premahni/").status_code == 302
    assert draft.photos.count() == 1
    assert not Path(path).exists() and not default_storage.exists(thumb)
    assert client.get(f"/porachka/snimka/{photo.pk}/").status_code == 404


@pytest.mark.django_db
def test_add_photos_and_limit(client, draft, settings):
    assert client.post(REVIEW, {"photos": [images.png()]}).status_code == 302
    assert draft.photos.count() == 3
    settings.UPLOAD_MAX_FILES = 4
    response = client.post(REVIEW, {"photos": [images.png(), images.png()]})
    assert response.status_code == 200 and "най-много 4 снимки" in response.content.decode()
    assert draft.photos.count() == 3
    assert client.post(REVIEW, {"photos": [images.fake_jpg()]}).status_code == 200
    assert client.post(REVIEW, {}).status_code == 200  # nothing chosen


@pytest.mark.django_db
def test_edit_keeps_photos_and_updates_fields(client, draft, valid):  # noqa: F811
    body = client.get(FORM).content.decode()
    assert "Промяна на данните" in body and 'value="Тест Тестов"' in body
    assert 'name="privacy"' not in body
    data = valid(name="Нов Име", photos=[])
    del data["privacy"]
    assert client.post(FORM, data).status_code == 302
    draft.refresh_from_db()
    assert draft.name == "Нов Име" and draft.photos.count() == 2
    assert Order.objects.count() == 1
    assert "Нов Име" in client.get(REVIEW).content.decode()


@pytest.mark.django_db
def test_send_then_second_send_and_originals_untouched(client, draft):
    photo = draft.photos.first()
    before = Path(photo.file.path).read_bytes()
    response = client.post("/porachka/izprati/")
    assert response.status_code == 302 and response.url == "/porachka/blagodarim/"
    draft.refresh_from_db()
    assert draft.status == "new" and draft.number == f"{timezone.localtime().year}-{draft.pk:05d}"
    assert Path(photo.file.path).read_bytes() == before
    body = client.get("/porachka/blagodarim/").content.decode()
    assert draft.number in body
    again = client.post("/porachka/izprati/")
    assert again.status_code == 302 and again.url == FORM
    assert Order.objects.count() == 1 and Order.objects.get().status == "new"
    assert client.get(REVIEW).status_code == 302  # draft left the session


@pytest.mark.django_db
def test_send_without_photos_is_refused(client, draft):
    Photo.objects.all().delete()
    assert client.post("/porachka/izprati/").url == REVIEW
    draft.refresh_from_db()
    assert draft.status == "draft"


@pytest.mark.django_db
def test_other_session_cannot_touch_draft(client, draft):
    other = Client()
    photo = draft.photos.first()
    assert other.get(f"/porachka/snimka/{photo.pk}/").status_code == 404
    assert other.post(f"/porachka/snimka/{photo.pk}/premahni/").status_code == 404
    assert other.post("/porachka/izprati/").status_code == 302
    assert other.get(REVIEW).status_code == 302
    # a second customer with an own draft still cannot reach the first one's photo
    other.post(
        FORM,
        {
            "name": "B",
            "email": "b@example.com",
            "phone": "123456",
            "privacy": "on",
            "description": "x",
            "photos": [images.jpeg()],
        },
    )
    assert other.get(f"/porachka/snimka/{photo.pk}/").status_code == 404
    assert other.post(f"/porachka/snimka/{photo.pk}/premahni/").status_code == 404
    other.post("/porachka/izprati/")
    draft.refresh_from_db()
    assert draft.status == "draft" and draft.photos.count() == 2


@pytest.mark.django_db
def test_thanks_without_send_goes_to_step_one(client):
    assert client.get("/porachka/blagodarim/").status_code == 302


@pytest.mark.django_db
def test_purge_orders_dry_run_then_delete(client, draft, capsys):
    old = Order.objects.create(name="O", email="o@example.com", phone="123456")
    sent = Order.objects.create(name="S", email="s@example.com", phone="123456", status="new")
    Order.objects.filter(pk__in=[old.pk, sent.pk]).update(
        created_at=timezone.now() - timedelta(hours=25)
    )
    call_command("purge_orders")
    assert (
        Order.objects.count() == 3 and "Биха се изтрили стари чернови: 1" in capsys.readouterr().out
    )
    call_command("purge_orders", "--delete")
    call_command("purge_orders", "--delete")  # second run is safe
    assert set(Order.objects.values_list("pk", flat=True)) == {draft.pk, sent.pk}
    assert "Изтрити стари чернови: 0" in capsys.readouterr().out.splitlines()[-1]
