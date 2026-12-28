from pathlib import Path

import pytest
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.storage import default_storage
from django.urls import reverse

from orders.models import Order, Photo, Service
from orders.signals import STAFF_GROUP
from tests import images

pytestmark = pytest.mark.django_db
OPEN = "/admin/orders/openorder/"
CLOSED = "/admin/orders/closedorder/"


def make_order(status="new", number=None, **kw):
    order = Order.objects.create(
        name=kw.pop("name", "Иван Петров"),
        email=kw.pop("email", "ivan@example.com"),
        phone=kw.pop("phone", "0888123456"),
        service=Service.objects.first(),
        status=status,
        **kw,
    )
    if status != "draft":
        order.number = number or f"2026-{order.pk:05d}"
        order.save(update_fields=["number"])
    return order


def add_photo(order, data=None, name="gora.jpg"):
    upload = images.scene(name=name) if data is None else images.upload(name, data)
    return Photo.objects.create(order=order, file=upload, original_name=name, size=upload.size)


@pytest.fixture
def staff(client):
    user = User.objects.create_user("w", password="pw", is_staff=True)
    user.groups.add(Group.objects.get(name=STAFF_GROUP))
    client.force_login(user)
    return user


@pytest.fixture
def superuser(client):
    user = User.objects.create_superuser("root", password="pw")
    client.force_login(user)
    return user


def change(client, order, url=OPEN, **data):
    """POST the change form like the browser does, including the inline's management form."""
    inline = {"photos-TOTAL_FORMS": "0", "photos-INITIAL_FORMS": "0"}
    return client.post(f"{url}{order.pk}/change/", {"internal_notes": "", **inline, **data})


def numbers(response):
    return {o.number for o in response.context["cl"].result_list}


def test_lists_split_open_closed_and_drafts(client, staff):
    new = make_order("new")
    ready = make_order("ready")
    closed = make_order("closed")
    make_order("draft")
    assert numbers(client.get(OPEN)) == {new.number, ready.number}
    assert numbers(client.get(CLOSED)) == {closed.number}


def test_status_filter_has_four_statuses_and_no_draft(client, staff):
    make_order("ready")
    body = client.get(OPEN).content.decode()
    for label in ("Нова", "В работа", "Готова", "Затворена"):
        assert f">{label}</a>" in body
    assert ">Чернова</a>" not in body
    assert numbers(client.get(OPEN + "?status=in_progress")) == set()


def test_search_by_number_email_phone(client, staff):
    order = make_order(email="rare@example.com", phone="0877999111")
    make_order(name="Друг")
    for term in (order.number, "rare@example", "0877999"):
        assert numbers(client.get(OPEN, {"q": term})) == {order.number}


def test_change_page_shows_data_and_is_bulgarian_for_english_browser(client, staff):
    order = make_order(description="Моля, обработка", internal_notes="тайна")
    body = client.get(
        f"{OPEN}{order.pk}/change/", headers={"accept-language": "en"}
    ).content.decode()
    assert 'lang="bg"' in body and "ivan@example.com" in body and "Моля, обработка" in body
    assert 'name="internal_notes"' in body and 'name="status"' in body
    assert 'name="email"' not in body  # customer data is read-only
    assert 'value="draft"' not in body


def test_set_ready_stays_open_and_notes_are_saved(client, staff):
    order = make_order()
    change(client, order, status="ready", internal_notes="звъннах")
    order.refresh_from_db()
    assert (order.status, order.internal_notes, order.closed_at) == ("ready", "звъннах", None)
    assert numbers(client.get(OPEN)) == {order.number}


def test_closing_by_form_and_by_action_sets_closed_at_and_moves_to_history(client, staff):
    by_form, by_action = make_order(), make_order()
    change(client, by_form, status="closed")
    client.post(OPEN, {"action": "close_selected", "_selected_action": [by_action.pk]})
    for order in (by_form, by_action):
        order.refresh_from_db()
        assert order.status == "closed" and order.closed_at is not None
    assert numbers(client.get(OPEN)) == set()
    assert numbers(client.get(CLOSED)) == {by_form.number, by_action.number}


def test_reopen_action_and_status_change_clear_closed_at(client, staff):
    by_action, by_form = make_order("closed"), make_order("closed")
    client.post(CLOSED, {"action": "reopen_selected", "_selected_action": [by_action.pk]})
    change(client, by_form, CLOSED, status="new")
    for order in (by_action, by_form):
        order.refresh_from_db()
        assert order.status in ("in_progress", "new") and order.closed_at is None
    assert len(numbers(client.get(OPEN))) == 2


def test_email_warning_when_a_flag_is_false(client, staff):
    make_order(confirmation_sent=True, alert_sent=False)
    assert "⚠ известие" in client.get(OPEN).content.decode()


def test_photo_count_column(client, staff):
    order = make_order()
    add_photo(order)
    add_photo(order, name="b.jpg")
    assert client.get(OPEN).context["cl"].result_list[0]._photos == 2


def test_staff_cannot_delete_superuser_can_and_files_go(client, staff):
    order = make_order()
    photo = add_photo(order)
    names = [photo.file.name, photo.thumbnail_name]
    client.get(reverse("admin:orders_openorder_thumb", args=[order.pk, photo.pk]))
    assert default_storage.exists(photo.thumbnail_name)
    assert client.get(f"{OPEN}{order.pk}/delete/").status_code == 403
    assert (
        "delete_selected"
        not in client.get(OPEN).context["action_form"].fields["action"].choices.__str__()
    )
    client.force_login(User.objects.create_superuser("root", password="pw"))
    confirm = client.get(f"{OPEN}{order.pk}/delete/")
    assert confirm.status_code == 200 and Order.objects.filter(pk=order.pk).exists()
    client.post(f"{OPEN}{order.pk}/delete/", {"post": "yes"})
    assert not Order.objects.filter(pk=order.pk).exists()
    assert not any(default_storage.exists(n) for n in names)


def test_photo_views_for_group_member_return_original_bytes(client, staff):
    order = make_order()
    data = images.make_image("JPEG", size=(900, 700))
    photo = add_photo(order, data)
    download = client.get(reverse("admin:orders_openorder_download", args=[order.pk, photo.pk]))
    assert download.status_code == 200 and b"".join(download.streaming_content) == data
    assert "attachment" in download["Content-Disposition"]
    thumb = client.get(reverse("admin:orders_openorder_thumb", args=[order.pk, photo.pk]))
    assert thumb.status_code == 200 and thumb["Content-Type"].startswith("image/jpeg")
    body = client.get(f"{OPEN}{order.pk}/change/").content.decode()
    assert "Свали" in body and f"/{photo.pk}/svali/" in body


def test_closed_order_photo_links_use_history_admin(client, staff):
    order = make_order("closed")
    photo = add_photo(order)
    body = client.get(f"{CLOSED}{order.pk}/change/").content.decode()
    assert f"{CLOSED}{order.pk}/snimka/{photo.pk}/" in body
    # an open-orders URL does not serve a closed order's photo
    url = reverse("admin:orders_openorder_thumb", args=[order.pk, photo.pk])
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("name", ["thumb", "download"])
def test_photo_views_access_rules(client, name):
    order = make_order()
    photo = add_photo(order)
    url = reverse(f"admin:orders_openorder_{name}", args=[order.pk, photo.pk])
    r = client.get(url)  # anonymous
    assert r.status_code == 302 and "/admin/login/" in r["Location"]
    User.objects.create_user("c", password="pw")
    client.login(username="c", password="pw")  # customer, not staff
    r = client.get(url)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]
    client.force_login(User.objects.create_user("s", password="pw", is_staff=True))
    assert client.get(url).status_code == 403


def test_staff_user_without_group_gets_403_on_lists(client):
    client.force_login(User.objects.create_user("s", password="pw", is_staff=True))
    assert client.get(OPEN).status_code == 403 and client.get(CLOSED).status_code == 403


def test_internal_notes_never_leave_the_admin(client, settings, django_capture_on_commit_callbacks):
    from orders.emails import send_order_emails

    order = make_order(internal_notes="СЕКРЕТНО-ТЕКСТ")
    add_photo(order)
    send_order_emails(order)
    for msg in mail.outbox:
        assert "СЕКРЕТНО-ТЕКСТ" not in msg.body + msg.alternatives[0][0]
    for url in ("/", "/porachka/", "/poveritelnost/"):
        assert "СЕКРЕТНО-ТЕКСТ" not in client.get(url).content.decode()


def test_admin_lists_have_no_visible_english(client, staff):
    order = make_order()
    add_photo(order)
    make_order("closed")  # actions show only when the list has rows
    for url in (OPEN, CLOSED, f"{OPEN}{order.pk}/change/"):
        body = client.get(url, headers={"accept-language": "en"}).content.decode()
        for text in ("Select an option", ">Run<", "Clear selection", ">Filter<", "Action:"):
            assert text not in body
        assert "Изпълни" in body or "/change/" in url


def test_deletion_on_request_removes_files_folder_and_logs_only_number(client, superuser):
    order = make_order(email="rare.person@example.com", name="Редко Име")
    photo = add_photo(order)
    folder = Path(default_storage.path(f"orders/{order.pk}"))
    assert folder.is_dir()
    found = client.get(OPEN, {"q": "rare.person@example.com"})
    assert [o.pk for o in found.context["cl"].result_list] == [order.pk]
    client.post(
        OPEN,
        {"action": "delete_selected", "_selected_action": [order.pk], "post": "yes"},
    )
    assert not Order.objects.filter(pk=order.pk).exists()
    assert not default_storage.exists(photo.file.name) and not folder.exists()
    entry = LogEntry.objects.get(action_flag=DELETION)
    assert entry.object_repr == order.number
    assert "rare.person" not in entry.change_message and "Редко" not in entry.object_repr
