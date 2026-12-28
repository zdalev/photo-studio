"""Phase 1 gate: extra checks found missing by the phase-end tester (not yet committed).

Boundary and method checks that survived the mutation run, plus security basics: CSRF on every
form, no public photo URL, HTML in customer data is escaped.
"""

import re

import pytest
from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import Client

from orders.emails import send_order_emails
from orders.models import Order, Photo
from orders.signals import STAFF_GROUP
from tests import images
from tests.test_admin_orders import add_photo, make_order
from tests.test_order_form import valid  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db
FORM = "/porachka/"
REVIEW = "/porachka/pregled/"


@pytest.fixture
def draft(client, valid):  # noqa: F811
    client.post(FORM, valid(photos=[images.jpeg(), images.jpeg("b.jpg")]))
    return Order.objects.get()


def test_exactly_the_limit_is_accepted_and_one_more_is_refused(client, valid, settings):  # noqa: F811
    settings.UPLOAD_MAX_FILES = 3
    refused = client.post(FORM, valid(photos=[images.jpeg(f"{i}.jpg") for i in range(4)]))
    assert refused.status_code == 200 and Order.objects.count() == 0
    ok = client.post(FORM, valid(photos=[images.jpeg(f"{i}.jpg") for i in range(3)]))
    assert ok.status_code == 302 and Photo.objects.count() == 3


def test_remove_and_send_need_post(client, draft):
    photo = draft.photos.first()
    assert client.get(f"/porachka/snimka/{photo.pk}/premahni/").status_code == 405
    assert client.get("/porachka/izprati/").status_code == 405
    draft.refresh_from_db()
    assert draft.status == "draft" and draft.photos.count() == 2


def test_a_sent_order_cannot_be_reached_through_the_session(client, draft):
    photo = draft.photos.first()
    client.post("/porachka/izprati/")
    session = client.session
    session["draft_id"] = draft.pk  # forged: the id of an already sent order
    session.save()
    assert client.get(f"/porachka/snimka/{photo.pk}/").status_code == 404
    assert client.post(f"/porachka/snimka/{photo.pk}/premahni/").status_code == 404
    assert client.get(REVIEW).status_code == 302
    assert Photo.objects.filter(pk=photo.pk).exists()


def test_every_form_has_a_csrf_token_and_is_refused_without_one(draft, client):
    pages = [client.get(FORM).content.decode(), client.get(REVIEW).content.decode()]
    for body in pages:
        assert body.count("<form") == body.count("csrfmiddlewaretoken")
    strict = Client(enforce_csrf_checks=True)
    photo = draft.photos.first()
    for url in (FORM, REVIEW, "/porachka/izprati/", f"/porachka/snimka/{photo.pk}/premahni/"):
        assert strict.post(url, {}).status_code == 403
    draft.refresh_from_db()
    assert draft.status == "draft" and draft.photos.count() == 2


def test_photos_are_never_public(client, draft):
    add = make_order("new")
    shot = add_photo(add)
    anon = Client()
    for url in (
        f"/porachka/snimka/{shot.pk}/",
        f"/media/{shot.file.name}",
        f"/media/thumbs/{shot.pk}.jpg",
        "/static/../media/x.jpg",
    ):
        assert anon.get(url).status_code == 404
    base = f"/admin/orders/openorder/{add.pk}/snimka/{shot.pk}/"
    for url in (base, base + "svali/", "/admin/orders/openorder/"):
        response = anon.get(url)
        assert response.status_code == 302 and response.url.startswith("/admin/login/")
    plain = User.objects.create_user("c", password="pw")  # not staff
    anon.force_login(plain)
    assert anon.get(base).status_code == 302


def test_html_in_customer_data_is_escaped_everywhere(client, valid):  # noqa: F811
    evil = "<script>alert(1)</script>"
    client.post(FORM, valid(name=evil, description=evil))
    review = client.get(REVIEW).content.decode()
    assert evil not in review and "&lt;script&gt;" in review
    order = Order.objects.get()
    order.submit()
    send_order_emails(order)
    for message in mail.outbox:
        html = message.alternatives[0].content
        assert evil not in html
    user = User.objects.create_superuser("root", password="pw")
    client.force_login(user)
    page = client.get(f"/admin/orders/openorder/{order.pk}/change/").content.decode()
    assert evil not in page
    assert evil not in client.get("/admin/orders/openorder/").content.decode()


def test_download_uses_a_safe_header_for_a_nasty_file_name(client):
    order = make_order("new")
    photo = add_photo(order, name='x";\r\nX-Evil: 1/../../a.jpg')
    assert ".." not in photo.file.name and "X-Evil" not in photo.file.name
    user = User.objects.create_user("w", password="pw", is_staff=True)
    user.groups.add(Group.objects.get(name=STAFF_GROUP))
    client.force_login(user)
    response = client.get(f"/admin/orders/openorder/{order.pk}/snimka/{photo.pk}/svali/")
    assert response.status_code == 200
    assert "X-Evil" not in response.headers and "\n" not in response["Content-Disposition"]
    assert response["Content-Disposition"].startswith("attachment")


def test_english_browser_gets_bulgarian_order_pages(client, valid):  # noqa: F811
    en = {"headers": {"Accept-Language": "en-US,en;q=0.9"}}
    client.post(FORM, valid(), **en)
    for url in (FORM, REVIEW, "/porachka/nope/"):
        body = client.get(url, **en).content.decode()
        assert 'lang="bg"' in body
    client.post("/porachka/izprati/", **en)
    body = client.get("/porachka/blagodarim/", **en).content.decode()
    assert 'lang="bg"' in body and re.search(r"\d{4}-\d{5}", body)
