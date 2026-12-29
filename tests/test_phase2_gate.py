"""Phase 2 gate: checks added by the phase-end tester (not yet committed).

Mutants of the Phase 2 code that the batch tests did not catch (rate-limit Retry-After and scopes,
site.toml whitespace and caching, ZIP control characters, privacy cookie names), plus security
basics: IDOR on photo and ZIP URLs, escaping of site.toml and customer data, rate-limit bypass
attempts, session rotation, QR content. `xfail(strict=True)` marks real bugs found at the gate:
the test starts failing (XPASS) the day the bug is fixed, then drop the marker.
"""

import re
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest
import qrcode
from django.contrib.auth.models import Permission, User
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from qrcode.image.svg import SvgPathFillImage

from orders.emails import send_order_emails
from orders.models import Order, Photo
from pages import site_config
from pages.ratelimit import over_limit
from tests import images
from tests.test_admin_orders import add_photo, make_order, staff  # noqa: F401  (fixture)
from tests.test_order_form import URL, valid  # noqa: F401  (fixture)
from tests.test_site_config import BASE, net, toml  # noqa: F401  (fixture)
from tests.test_zip import read, zip_url

pytestmark = pytest.mark.django_db
IZPRATI = "/porachka/izprati/"
LOGIN = "/admin/login/"
SCRIPT = "<script>alert('X')</script>"


# --- rate limit ---------------------------------------------------------------------------------


def test_retry_after_is_the_time_left_in_the_window(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    with mock.patch("pages.ratelimit.time.time", return_value=7200.0 + 100):
        client.post(URL)
        response = client.post(URL)
    assert response.status_code == 429 and response["Retry-After"] == "3500"


def test_scopes_have_separate_counters(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600), IZPRATI: ("send", 1, 3600)}
    client.post(URL)
    assert client.post(URL).status_code == 429
    assert client.post(IZPRATI).status_code != 429  # the upload counter is not the send counter


def test_two_paths_of_one_scope_share_the_counter(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 2, 3600), "/porachka/pregled/": ("upload", 2, 3600)}
    client.post(URL)
    client.post("/porachka/pregled/")
    assert client.post(URL).status_code == 429
    assert client.post("/porachka/pregled/").status_code == 429


def test_counter_expired_between_add_and_incr_still_counts():
    def expire_then_fail(key):
        cache.delete(key)  # the window ended after add() and before incr()
        raise ValueError(key)

    with mock.patch.object(cache, "incr", side_effect=expire_then_fail):
        assert over_limit("t", "1.1.1.1", 1, 60) is False  # re-added with 1
    assert over_limit("t", "1.1.1.1", 1, 60) is True  # 2 > 1: the re-added key really holds 1
    cache.clear()
    with mock.patch.object(cache, "incr", side_effect=expire_then_fail):
        assert over_limit("t", "1.1.1.1", 0, 60) is True  # 1 > 0


def test_real_defaults_n_passes_n_plus_one_is_429(client):
    """Default numbers: login 10, send 10, upload 30 (CSRF 403 means the limiter let it pass)."""
    for path, limit in ((LOGIN, 10), (IZPRATI, 10), (URL, 30)):
        cache.clear()
        strict = Client(enforce_csrf_checks=True)
        codes = [strict.post(path).status_code for _ in range(limit + 1)]
        assert codes == [403] * limit + [429], path
    assert Client().post(LOGIN).status_code == 200  # a new window (cleared): the form again


@pytest.mark.parametrize("header", ["X-Forwarded-For", "X-Real-IP", "Forwarded", "Client-IP"])
def test_spoofed_ip_headers_never_open_a_new_counter(client, settings, header):
    settings.RATE_LIMITS = {LOGIN: ("login", 1, 900)}
    client.post(LOGIN)
    for i in range(5):
        assert client.post(LOGIN, headers={header: f"10.1.1.{i}"}).status_code == 429


@pytest.mark.parametrize("path", ["/porachka%2F", "/%70orachka/"])  # `//porachka/` is checked live
def test_path_spellings_do_not_dodge_the_limit(client, settings, path):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    client.post(URL)
    assert client.post(path).status_code in (404, 429)  # never reaches the form


def test_429_login_has_retry_after_and_nothing_logs_in(client, settings):
    User.objects.create_user("u", password="pw", is_staff=True)
    settings.RATE_LIMITS = {LOGIN: ("login", 1, 900)}
    client.post(LOGIN, {"username": "x", "password": "y"})
    response = client.post(LOGIN, {"username": "u", "password": "pw"})  # correct password
    assert response.status_code == 429 and 0 < int(response["Retry-After"]) <= 900
    assert "_auth_user_id" not in client.session


def test_nova_is_not_rate_limited_by_default(client, settings):
    assert "/porachka/nova/" not in settings.RATE_LIMITS  # it creates nothing
    assert [client.post("/porachka/nova/").status_code for _ in range(35)] == [302] * 35


# --- purge_orders ---------------------------------------------------------------------------------


def _old(status, **dates):
    order = Order.objects.create(name="P", email="p@example.com", phone="123456", status=status)
    Order.objects.filter(pk=order.pk).update(**dates)
    add_photo(order)
    return order


def test_purge_keeps_other_media_and_survives_a_missing_file_and_folder(settings):
    old = _old("draft", created_at=timezone.now() - timedelta(hours=30))
    keep = _old("draft", created_at=timezone.now())
    photo = old.photos.get()
    Path(default_storage.path(photo.file.name)).unlink()  # file already gone
    call_command("purge_orders", "--delete")
    assert (
        not Order.objects.filter(pk=old.pk).exists() and Order.objects.filter(pk=keep.pk).exists()
    )
    assert default_storage.exists(keep.photos.get().file.name)
    nofolder = _old("draft", created_at=timezone.now() - timedelta(hours=30))
    for photo in nofolder.photos.all():
        photo.file.delete(save=False)  # the order's folder is already empty or gone
    Path(default_storage.path(f"orders/{nofolder.pk}")).rmdir()
    call_command("purge_orders", "--delete")  # nothing left to do, no crash


def test_purge_ignores_new_orders_with_a_stale_created_at(settings):
    """An order sent today but started two days ago is not a draft: kept."""
    order = _old("new", created_at=timezone.now() - timedelta(days=2))
    call_command("purge_orders", "--delete")
    assert Order.objects.filter(pk=order.pk).exists()


def test_closed_order_deleted_through_history_admin_removes_folder(client):
    root = User.objects.create_superuser("root", password="pw")
    client.force_login(root)
    order = make_order("closed")
    add_photo(order)
    folder = Path(default_storage.path(f"orders/{order.pk}"))
    assert folder.is_dir()
    response = client.post(
        "/admin/orders/closedorder/",
        {"action": "delete_selected", "_selected_action": [order.pk], "post": "yes"},
    )
    assert response.status_code == 302 and not Order.objects.exists() and not folder.exists()


# --- ZIP ------------------------------------------------------------------------------------------


def test_control_characters_are_dropped_from_zip_names(client, staff):  # noqa: F811
    order = make_order()
    add_photo(order, name="a\x00b\x1fc\x7f.jpg")
    zf, _ = read(client.get(zip_url(order)))
    assert zf.namelist() == ["01_abc.jpg"]


def test_zip_of_an_order_without_photos_is_a_valid_empty_zip(client, staff):  # noqa: F811
    order = make_order()
    response = client.get(zip_url(order))
    zf, body = read(response)
    assert (
        response.status_code == 200
        and zf.namelist() == []
        and int(response["Content-Length"]) == len(body)
    )


def test_zip_with_unicode_and_long_names(client, staff):  # noqa: F811
    order = make_order()
    add_photo(order, name="Снимка №1 – Мария & Иван (копие).JPG")
    add_photo(order, name="д" * 200 + ".jpg")
    zf, _ = read(client.get(zip_url(order)))
    assert zf.namelist()[0] == "01_Снимка №1 – Мария & Иван (копие).JPG"
    assert zf.namelist()[1] == "02_" + "д" * 200 + ".jpg" and zf.testzip() is None


def test_a_draft_has_no_zip_even_for_a_superuser(client):
    client.force_login(User.objects.create_superuser("root", password="pw"))
    draft = make_order("draft")
    add_photo(draft)
    for model in ("openorder", "closedorder"):
        url = reverse(f"admin:orders_{model}_zip", args=[draft.pk])
        assert client.get(url).status_code == 404


def test_view_permission_is_per_model(client):
    """A user who may only view the history sees closed ZIPs and photos, not open ones."""
    user = User.objects.create_user("h", password="pw", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="view_closedorder"))
    client.force_login(user)
    open_, closed = make_order(), make_order("closed")
    add_photo(open_), add_photo(closed)
    assert client.get(zip_url(open_)).status_code == 403
    assert client.get(zip_url(closed, "closedorder")).status_code == 200
    photo = open_.photos.get()
    for name in ("thumb", "download"):
        url = reverse(f"admin:orders_openorder_{name}", args=[open_.pk, photo.pk])
        assert client.get(url).status_code == 403


def test_photo_of_another_order_is_not_served_through_a_foreign_order_id(client, staff):  # noqa: F811
    one, two = make_order(), make_order()
    add_photo(one)
    photo = add_photo(two)
    url = reverse("admin:orders_openorder_download", args=[one.pk, photo.pk])
    assert client.get(url).status_code == 404


def test_zip_post_is_not_a_download(client, staff):  # noqa: F811
    order = make_order()
    add_photo(order)
    assert client.get(zip_url(order)).status_code == 200  # GET only matters; POST is also safe
    assert client.post(zip_url(order)).status_code in (200, 403, 405)


def test_zip_with_a_photo_missing_on_disk_still_works(client, staff):  # noqa: F811
    client.raise_request_exception = False
    order = make_order()
    add_photo(order, name="a.jpg")
    add_photo(order, name="b.jpg")
    Path(default_storage.path(order.photos.first().file.name)).unlink()
    assert client.get(zip_url(order)).status_code == 200


# --- IDOR on the customer side ---


def test_thumbnails_and_removal_only_for_the_owner_session(client, valid):  # noqa: F811
    client.post(URL, valid())
    mine = Photo.objects.get()
    other = Client()
    other.post(URL, valid(photos=[images.jpeg("o.jpg")]))
    theirs = Photo.objects.exclude(pk=mine.pk).get()
    for who, photo, code in ((client, mine, 200), (client, theirs, 404), (other, mine, 404)):
        assert who.get(f"/porachka/snimka/{photo.pk}/").status_code == code
    assert Client().get(f"/porachka/snimka/{mine.pk}/").status_code == 404
    assert other.post(f"/porachka/snimka/{mine.pk}/premahni/").status_code == 404
    assert Photo.objects.filter(pk=mine.pk).exists()


def test_customer_cannot_reach_admin_photo_or_zip_urls(client, valid):  # noqa: F811
    client.post(URL, valid())
    photo = Photo.objects.get()
    for url in (
        reverse("admin:orders_openorder_thumb", args=[photo.order_id, photo.pk]),
        reverse("admin:orders_openorder_zip", args=[photo.order_id]),
    ):
        response = client.get(url)
        assert response.status_code == 302 and "/admin/login/" in response["Location"]


# --- escaping -------------------------------------------------------------------------------------


def evil_site(toml):  # noqa: F811
    return toml(
        f'name = "{SCRIPT}"\nphone = "<img src=x onerror=alert(1)>"\nemail = "a@b.c"\n'
        'address = "<b>ADDR</b>"\nhours = ["<i>H</i>"]\nmap_url = "https://m.example/x"\n',
        net("evil", 'https://x.example/?q=1&a=\\"onmouseover=\\"alert(1)', f"<u>{SCRIPT}</u>"),
    )


@pytest.mark.parametrize(
    "url", ["/", "/kontakti/", "/socialni-mrezhi/", "/poveritelnost/", URL, "/zz/"]
)
def test_site_toml_values_are_escaped_on_every_page(client, toml, url):  # noqa: F811
    evil_site(toml)
    body = client.get(url).content.decode()
    for raw in (SCRIPT, "<img src=x", "<b>ADDR", "<i>H</i>", "<u>", '"onmouseover="'):
        assert raw not in body, (url, raw)


def test_site_toml_values_are_escaped_in_the_emails(client, toml, valid, settings):  # noqa: F811
    evil_site(toml)
    settings.COMPANY_ALERT_EMAIL = ["boss@example.com"]
    client.post(URL, valid())
    order = Order.objects.get()
    order.submit()
    mail.outbox.clear()
    send_order_emails(order)
    html = mail.outbox[0].alternatives[0][0]
    assert "<script>" not in html and "<img src=x" not in html and "&lt;script&gt;" in html


def test_customer_data_is_escaped_in_alert_html_admin_and_review(client, staff):  # noqa: F811
    order = make_order(name=SCRIPT, description="<img src=x onerror=alert(1)>")
    add_photo(order, name="<img src=x onerror=alert(2)>.jpg")
    mail.outbox.clear()
    send_order_emails(order)
    for message in mail.outbox:
        assert "<script>" not in message.alternatives[0][0]
        assert "<img src=x" not in message.alternatives[0][0]
    for url in ("/admin/orders/openorder/", f"/admin/orders/openorder/{order.pk}/change/"):
        body = client.get(url).content.decode()
        assert "<script>alert" not in body and "<img src=x" not in body, url


def test_qr_of_a_hostile_url_is_only_modules_and_matches_the_library(client, toml):  # noqa: F811
    url = 'https://x.example/</svg><script>alert(1)</script>?"a=b'
    toml(BASE, net("evil", url.replace('"', '\\"')))  # TOML escape
    response = client.get("/qr/evil.svg")
    svg = response.content.decode()
    assert "<script" not in svg and response["X-Content-Type-Options"] == "nosniff"
    assert response.content == qrcode.make(url, image_factory=SvgPathFillImage).to_string()
    assert client.get("/qr/evil.svg/../x.svg").status_code == 404


# --- site.toml ------------------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["name", "phone", "email", "address", "map_url"])
def test_whitespace_only_required_field_is_refused(toml, field):  # noqa: F811
    text = re.sub(rf'^{field} = ".*"$', f'{field} = "   "', BASE, flags=re.M)
    path = toml(text)
    with pytest.raises(ImproperlyConfigured, match=field):
        site_config.load(path)


def test_empty_hours_list_and_wrong_url_schemes_are_refused(toml):  # noqa: F811
    with pytest.raises(ImproperlyConfigured, match="hours"):
        site_config.load(toml(BASE.replace('hours = ["Пон: 10-18"]', "hours = []")))
    for bad in (
        "ftp://x.example",
        "JAVASCRIPT:alert(1)",
        "//x.example",
        "httpx://x",
        "data:text/html,x",
    ):
        with pytest.raises(ImproperlyConfigured, match="map_url"):
            site_config.load(toml(BASE.replace("https://maps.example.com/x", bad)))
        with pytest.raises(ImproperlyConfigured, match="mastodon"):
            site_config.load(toml(BASE, net(url=bad)))


def test_social_label_must_not_be_empty(toml):  # noqa: F811
    with pytest.raises(ImproperlyConfigured, match="label"):
        site_config.load(toml(BASE, net(label=" ")))


def test_site_toml_is_read_once_per_path(toml):  # noqa: F811
    path = toml()
    first = site_config.load(path)
    path.write_text("broken = (")  # edits need a restart (decision P1)
    assert site_config.load(path) is first


def test_app_start_refuses_a_broken_file(toml, settings):  # noqa: F811
    from django.apps import apps

    toml("name = 1")
    with pytest.raises(ImproperlyConfigured):
        apps.get_app_config("pages").ready()


def test_page_still_renders_with_the_minimum_config(client, toml):  # noqa: F811
    toml()  # no [[social]] at all
    for url in ("/", "/kontakti/", "/socialni-mrezhi/", "/poveritelnost/"):
        assert client.get(url).status_code == 200
    assert 'class="social-buttons"' not in client.get("/").content.decode()


# --- privacy page, cookies, sessions --------------------------------------------------------------


def test_privacy_page_follows_the_cookie_names_and_site_data(client, settings, toml):  # noqa: F811
    settings.SESSION_COOKIE_NAME = "my_session"
    settings.CSRF_COOKIE_NAME = "my_csrf"
    settings.DRAFT_RETENTION_HOURS = 7
    settings.CLOSED_ORDER_RETENTION_DAYS = 33
    body = client.get("/poveritelnost/").content.decode()
    assert "my_session" in body and "my_csrf" in body
    assert "след 7 часа" in body and "33 дни след затварянето" in body
    assert "t@example.com" not in body  # the default test file is not loaded in this test
    toml()
    assert "t@example.com" in client.get("/poveritelnost/").content.decode()


def test_cookie_flags(client, valid):  # noqa: F811
    response = client.post(URL, valid())
    session = response.cookies["sessionid"]
    assert session["httponly"] and session["samesite"] == "Lax"
    assert client.get(URL).cookies["csrftoken"]["samesite"] == "Lax"


def test_login_rotates_the_session_key(client):
    User.objects.create_user("u", password="pw", is_staff=True)
    session = client.session
    session["x"] = 1
    session.save()
    before = client.session.session_key
    assert client.login(username="u", password="pw")
    assert client.session.session_key != before


def test_honeypot_creates_nothing(client, valid):  # noqa: F811
    response = client.post(URL, valid(website="http://spam.example"))
    assert response.status_code == 200 and not Order.objects.exists()


# --- emails ---------------------------------------------------------------------------------------


def test_each_email_has_its_own_message_id(settings):
    settings.COMPANY_ALERT_EMAIL = ["boss@example.com"]
    order = make_order()
    mail.outbox.clear()
    with mock.patch("socket.getfqdn", side_effect=AssertionError("slow DNS lookup")):
        send_order_emails(order)
    ids = [m.message()["Message-ID"] for m in mail.outbox]
    assert len(ids) == 2 and len(set(ids)) == 2 and all(i.endswith("@localhost>") for i in ids)


def test_alert_goes_to_nobody_when_no_alert_address(settings):
    settings.COMPANY_ALERT_EMAIL = []
    order = make_order()
    mail.outbox.clear()
    send_order_emails(order)
    assert [m.to for m in mail.outbox] == [["ivan@example.com"]]


def test_plain_text_email_does_not_show_html_entities():
    order = make_order(name="O'Brien & <Co>", description='say "hi"')
    mail.outbox.clear()
    settings_alerts = ["boss@example.com"]
    with mock.patch("django.conf.settings.COMPANY_ALERT_EMAIL", settings_alerts):
        send_order_emails(order)
    body = next(m.body for m in mail.outbox if m.to == settings_alerts)
    assert "O'Brien & <Co>" in body and 'say "hi"' in body


# --- second round: mutants that survived the first run ---


class FakeClock:
    """Replaces only `time` inside pages.ratelimit, so the cache keeps its real clock: the window
    key itself must change, not just the cache expiry."""

    def __init__(self, now):
        self.now = now

    def time(self):
        return self.now


def test_new_window_gets_a_new_key_even_when_the_cache_does_not_expire(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    clock = FakeClock(7200.0 + 100)
    with mock.patch("pages.ratelimit.time", clock):
        client.post(URL)
        limited = client.post(URL)
        assert limited.status_code == 429 and limited["Retry-After"] == "3500"
        clock.now = 7200.0 + 3600 + 1
        assert client.post(URL).status_code == 200  # a new window: the counter starts again


def test_draft_created_exactly_at_the_cutoff_is_kept(settings, monkeypatch):
    settings.DRAFT_RETENTION_HOURS = 24
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    edge = _old("draft", created_at=now - timedelta(hours=24))
    older = _old("draft", created_at=now - timedelta(hours=24, seconds=1))
    call_command("purge_orders", "--delete")
    assert (
        Order.objects.filter(pk=edge.pk).exists() and not Order.objects.filter(pk=older.pk).exists()
    )


def test_deleting_an_order_logs_only_its_number(caplog):
    order = make_order(name="Тайно Име", email="secret@example.com")
    with caplog.at_level("INFO", logger="orders.signals"):
        order.delete()
    assert [r.getMessage() for r in caplog.records] == [f"Изтрита поръчка {order.number}"]


def test_zip_temp_file_goes_to_the_configured_folder(client, staff, settings, tmp_path):  # noqa: F811
    settings.FILE_UPLOAD_TEMP_DIR = tmp_path
    order = make_order()
    add_photo(order)
    import tempfile

    with mock.patch("orders.admin.tempfile.TemporaryFile", wraps=tempfile.TemporaryFile) as spy:
        read(client.get(zip_url(order)))
    spy.assert_called_once_with(dir=tmp_path)


def test_new_order_forgets_the_draft_in_the_session(client, valid):  # noqa: F811
    client.post(URL, valid())
    assert "draft_id" in client.session
    client.post("/porachka/nova/")
    assert "draft_id" not in client.session


def test_default_scopes_upload_shared_send_and_login_separate(settings):
    limits = settings.RATE_LIMITS
    assert limits["/porachka/"][0] == limits["/porachka/pregled/"][0]
    assert len({limits["/porachka/"][0], limits[IZPRATI][0], limits[LOGIN][0]}) == 3
