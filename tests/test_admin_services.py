import pytest
from django.contrib.auth.models import Group, User

from orders.models import Service
from orders.signals import STAFF_GROUP

pytestmark = pytest.mark.django_db
URL = "/admin/orders/service/"


def staff(in_group=True):
    u = User.objects.create_user("w", password="pw", is_staff=True)
    if in_group:
        u.groups.add(Group.objects.get(name=STAFF_GROUP))
    return u


def test_anonymous_redirected_to_login(client):
    r = client.get(URL)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]


def test_non_staff_redirected_to_login(client):
    User.objects.create_user("c", password="pw")
    client.login(username="c", password="pw")
    r = client.get(URL)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]


def test_staff_without_permissions_forbidden(client):
    client.force_login(staff(in_group=False))
    assert client.get(URL).status_code == 403


def test_group_member_opens_services_and_edits(client):
    client.force_login(staff())
    r = client.get(URL)
    assert r.status_code == 200 and "Фотосесия" in r.content.decode()
    assert "Фото студио - администрация" in r.content.decode()
    assert client.get(URL + "add/").status_code == 200
    s = Service.objects.get(name="Календар")
    assert client.get(f"{URL}{s.pk}/delete/").status_code == 403
