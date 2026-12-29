import io
import zipfile
from pathlib import Path

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.storage import default_storage
from django.urls import reverse

from tests import images
from tests.test_admin_orders import add_photo, make_order, staff  # noqa: F401

pytestmark = pytest.mark.django_db


def zip_url(order, model="openorder"):
    return reverse(f"admin:orders_{model}_zip", args=[order.pk])


def read(response):
    body = b"".join(response.streaming_content)
    response.close()
    return zipfile.ZipFile(io.BytesIO(body)), body


def test_zip_has_originals_in_order_with_numbered_names(client, staff, settings, tmp_path):  # noqa: F811
    settings.FILE_UPLOAD_TEMP_DIR = tmp_path / "tmp"
    settings.FILE_UPLOAD_TEMP_DIR.mkdir()
    order = make_order()
    datas = [images.make_image("JPEG", size=(300 + i, 200)) for i in range(3)]
    names = ["../../x.jpg", "C:\\a\\b.jpg", "снимка.jpg"]
    for name, data in zip(names, datas, strict=True):
        add_photo(order, data, name)
    response = client.get(zip_url(order))
    assert response.status_code == 200
    assert response["Content-Disposition"] == f'attachment; filename="{order.number}.zip"'
    assert "no-store" in response["Cache-Control"] and "private" in response["Cache-Control"]
    zf, body = read(response)
    assert int(response["Content-Length"]) == len(body)
    assert zf.namelist() == ["01_x.jpg", "02_b.jpg", "03_снимка.jpg"]
    assert all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
    assert [zf.read(n) for n in zf.namelist()] == datas
    assert list(settings.FILE_UPLOAD_TEMP_DIR.iterdir()) == []


def test_zip_with_30_photos_and_odd_names(client, staff):  # noqa: F811
    order = make_order()
    data = images.make_image("JPEG", size=(50, 50))
    for i in range(30):
        add_photo(order, data, "...." if i == 0 else f"{i}.jpg")
    zf, _ = read(client.get(zip_url(order)))
    assert len(zf.namelist()) == 30 and zf.namelist()[0] == "01_...."


def test_closed_order_zip_only_through_history_admin(client, staff):  # noqa: F811
    order = make_order("closed")
    add_photo(order)
    assert client.get(zip_url(order, "closedorder")).status_code == 200
    assert client.get(zip_url(order)).status_code == 404
    link = f"/admin/orders/closedorder/{order.pk}/zip/"
    assert link in client.get(f"/admin/orders/closedorder/{order.pk}/change/").content.decode()


def test_change_page_has_zip_link(client, staff):  # noqa: F811
    order = make_order()
    body = client.get(f"/admin/orders/openorder/{order.pk}/change/").content.decode()
    assert "Свали всички снимки (ZIP)" in body and f"/{order.pk}/zip/" in body
    assert "css/admin.css" in body


def test_zip_access_rules(client):
    order = make_order()
    add_photo(order)
    url = zip_url(order)
    r = client.get(url)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]
    User.objects.create_user("c", password="pw")
    client.login(username="c", password="pw")
    r = client.get(url)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]
    user = User.objects.create_user("s", password="pw", is_staff=True)
    client.force_login(user)
    assert client.get(url).status_code == 403
    user.groups.add(Group.objects.get(name="Служители"))
    client.force_login(User.objects.get(pk=user.pk))
    assert client.get(url).status_code == 200


def test_single_download_of_a_missing_file_is_404_not_500(client, staff):  # noqa: F811
    client.raise_request_exception = False
    order = make_order()
    photo = add_photo(order, name="a.jpg")
    Path(default_storage.path(photo.file.name)).unlink()
    url = reverse("admin:orders_openorder_download", args=[order.pk, photo.pk])
    assert client.get(url).status_code == 404


def test_thumbnail_of_a_missing_file_is_404_not_500(client, staff):  # noqa: F811
    client.raise_request_exception = False
    order = make_order()
    photo = add_photo(order, name="a.jpg")
    Path(default_storage.path(photo.file.name)).unlink()
    default_storage.delete(photo.thumbnail_name)
    url = reverse("admin:orders_openorder_thumb", args=[order.pk, photo.pk])
    assert client.get(url).status_code == 404
