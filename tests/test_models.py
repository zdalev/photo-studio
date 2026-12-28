import pytest
from django.contrib.auth.models import Group, Permission, User
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db.models import ProtectedError
from django.utils import timezone

from orders.models import Order, Photo, Service
from orders.signals import STAFF_GROUP

pytestmark = pytest.mark.django_db


def make_order(**kw):
    return Order.objects.create(
        name="Тест Тестов", email="t@example.com", phone="+359 88 123", **kw
    )


def make_photo(order, name="a.JPG"):
    return Photo.objects.create(
        order=order, file=ContentFile(b"x", name=name), original_name=name, size=1
    )


def test_status_choices():
    assert [label for _, label in Order.Status.choices] == [
        "Чернова",
        "Нова",
        "В работа",
        "Готова",
        "Затворена",
    ]


def test_services_seeded():
    assert Service.objects.count() == 5


def test_submit_sets_number_status_and_time():
    a, b = make_order(), make_order()
    a.submit()
    b.submit()
    assert a.status == "new" and a.submitted_at
    assert a.number == f"{timezone.localtime().year}-{a.pk:05d}"
    assert a.number != b.number


@pytest.mark.parametrize("status", ["new", "in_progress", "ready"])
def test_close_and_reopen(status):
    o = make_order(status=status)
    o.close()
    o.refresh_from_db()
    assert o.status == "closed" and o.closed_at
    o.reopen()
    o.refresh_from_db()
    assert o.status == "in_progress" and o.closed_at is None


def test_photo_name_is_random_not_customer_name():
    p = make_photo(make_order(), "my holiday.JPG")
    assert "holiday" not in p.file.name
    assert p.file.name.startswith(f"orders/{p.order_id}/") and p.file.name.endswith(".jpg")


def test_order_delete_removes_files(settings):
    p = make_photo(make_order())
    path = p.file.path
    thumb = settings.MEDIA_ROOT / p.thumbnail_name
    thumb.parent.mkdir(parents=True)
    thumb.write_bytes(b"t")
    p.order.delete()
    assert not __import__("os").path.exists(path) and not thumb.exists()


def test_queryset_delete_removes_files():
    p = make_photo(make_order())
    path = p.file.path
    Order.objects.all().delete()
    assert not __import__("os").path.exists(path)


def test_used_service_cannot_be_deleted():
    s = Service.objects.first()
    make_order(service=s)
    with pytest.raises(ProtectedError):
        s.delete()


EXPECTED = {
    "view_openorder",
    "change_openorder",
    "view_closedorder",
    "change_closedorder",
    "view_service",
    "add_service",
    "change_service",
}


def group_perms():
    return set(Group.objects.get(name=STAFF_GROUP).permissions.values_list("codename", flat=True))


def test_staff_group_has_exact_permissions():
    assert group_perms() == EXPECTED


@pytest.mark.django_db(transaction=True)
def test_staff_group_after_flush_and_rerun():
    call_command("flush", interactive=False)
    assert group_perms() == EXPECTED
    call_command("migrate", verbosity=0)  # idempotent
    assert Group.objects.filter(name=STAFF_GROUP).count() == 1
    assert group_perms() == EXPECTED


def test_unused_permission_check():
    # the group never gets delete rights
    assert not Permission.objects.filter(group__name=STAFF_GROUP, codename__startswith="delete")
    assert User.objects.count() == 0
