import pytest
from django.core import mail

from tests.e2e.conftest import SHOTS, shot

pytestmark = pytest.mark.e2e


@pytest.fixture
def services(db):
    """e2e tests are transactional, so the seeded services are gone: make our own."""
    from orders.models import Service

    Service.objects.all().delete()
    for i, name in enumerate(
        ["Фотосесия", "Обработка на снимки", "Печат на снимки", "Календари", "Карикатури"]
    ):
        Service.objects.create(name=name, description="Кратко описание на услугата.", position=i)


@pytest.mark.django_db(transaction=True)
def test_home_mobile(page, live_server, services):
    page.goto(live_server.url + "/")
    assert page.get_attribute("html", "lang") == "bg"
    shot(page, "09-home-mobile")
    assert (SHOTS / "09-home-mobile.png").stat().st_size > 0


@pytest.mark.django_db(transaction=True)
def test_home_desktop(desktop_page, live_server, services):
    desktop_page.goto(live_server.url + "/")
    shot(desktop_page, "09b-home-desktop")


def test_contacts(page, live_server):
    page.goto(live_server.url + "/kontakti/")
    assert page.is_visible("a[href^='tel:']") and page.is_visible("a[href^='mailto:']")
    shot(page, "10-contacts", full=True)


def test_privacy(page, live_server):
    page.goto(live_server.url + "/poveritelnost/")
    assert page.is_visible(".placeholder") and page.is_visible("code:has-text('csrftoken')")
    shot(page, "11-privacy", full=True)


def test_social_qr_hidden_on_phone_visible_on_desktop(page, desktop_page, live_server):
    page.goto(live_server.url + "/socialni-mrezhi/")
    assert page.is_visible(".social-card .button") and not page.is_visible(".qr")
    shot(page, "08b-footer-mobile", full=True)
    desktop_page.goto(live_server.url + "/socialni-mrezhi/")
    assert desktop_page.is_visible(".qr")
    assert desktop_page.evaluate("document.querySelector('.qr').naturalWidth") > 0
    shot(desktop_page, "08-social-qr-desktop", full=True)


def _fill(page, photos):
    page.fill("#id_name", "Тест Тестов")
    page.fill("#id_email", "test@example.com")
    page.fill("#id_phone", "+359 88 123 4567")
    page.fill("#id_description", "Моля, обработка на снимките.")
    page.set_input_files("#id_photos", photos)


def test_order_form_and_errors(page, live_server, tmp_path, settings):
    settings.COMPANY_ALERT_EMAIL = ["studio@example.com"]
    from tests.images import scene

    sample = tmp_path / "sample.jpg"
    sample.write_bytes(scene(0, (900, 600)).read())
    second = tmp_path / "second.jpg"
    second.write_bytes(scene(1, (900, 600)).read())
    page.goto(live_server.url + "/porachka/")
    _fill(page, str(sample))
    shot(page, "01-order-form", full=True)
    # no consent: the form comes back with Bulgarian errors
    page.click("#submit-button")
    page.wait_for_selector(".field-error")
    assert "Без съгласие" in page.inner_text("body")
    shot(page, "01b-order-form-errors", full=True)
    # the Bulgarian button opens the file chooser; keyboard focus lands on the real input
    assert page.is_visible(".file-button") and "Избери снимки" in page.inner_text(".file-button")
    with page.expect_file_chooser():
        page.click(".file-button")
    page.set_input_files("#id_photos", [str(sample), str(second)])
    assert "2 избрани снимки" in page.inner_text(".file-status")
    page.check("#id_privacy")
    page.click("#submit-button")
    page.wait_for_url("**/porachka/pregled/")
    page.wait_for_selector(".thumbs img")
    assert page.evaluate("document.images.length") >= 3  # logo + 2 thumbnails
    shot(page, "02-review", full=True)
    page.click("text=Премахни >> nth=0")
    assert len(page.query_selector_all(".thumbs li")) == 1
    page.click(".send-form .button")
    page.wait_for_url("**/porachka/blagodarim/")
    assert "Номерът" in page.inner_text("body")
    shot(page, "02b-thank-you", full=True)
    # the two emails, rendered from their HTML part (locmem outbox, same process)
    customer, alert = mail.outbox
    for msg, name in ((customer, "03-email-customer"), (alert, "04-email-company")):
        page.set_content(msg.alternatives[0][0])
        shot(page, name, full=True)


def test_blocked_cookies_message(page, live_server, tmp_path):
    from tests.images import make_image

    sample = tmp_path / "sample.jpg"
    sample.write_bytes(make_image("JPEG"))
    page.goto(live_server.url + "/porachka/")
    _fill(page, str(sample))
    page.check("#id_privacy")
    page.context.clear_cookies()
    page.click("#submit-button")
    page.wait_for_selector("text=разрешете бисквитките")


@pytest.mark.django_db(transaction=True)
def test_admin_screens(desktop_page, live_server, settings):
    from django.contrib.auth.models import Group, User
    from django.utils import timezone

    from orders.models import Order, Photo, Service
    from orders.signals import STAFF_GROUP
    from tests.images import scene

    user = User.objects.create_user("studio", password="studio-pass", is_staff=True)
    user.groups.add(Group.objects.get(name=STAFF_GROUP))
    service = Service.objects.first() or Service.objects.create(name="Фотосесия")
    people = [
        ("Мария Георгиева", "0888 111 222", "new", 2),
        ("Георги Димитров", "0899 333 444", "in_progress", 1),
        ("Елена Иванова", "0877 555 666", "ready", 3),
        ("Петър Стоянов", "0888 777 888", "closed", 1),
        ("Анна Колева", "0899 000 111", "closed", 2),
    ]
    orders = []
    for i, (name, phone, status, count) in enumerate(people):
        order = Order.objects.create(
            name=name,
            email=f"client{i}@example.com",
            phone=phone,
            service=service,
            description="Моля, обработка и печат на снимките.",
            status="draft",
            privacy_accepted_at=timezone.now(),
            confirmation_sent=True,
            alert_sent=i != 1,  # one order shows the email warning
        )
        order.submit()
        if status != "new":
            order.status = status
            order.save(update_fields=["status"])
        if status == "closed":
            order.close()
        for n in range(count):
            data = scene(i + n, (900, 600), f"IMG_{i}{n}.jpg")
            Photo.objects.create(order=order, file=data, original_name=data.name, size=data.size)
        orders.append(order)

    page = desktop_page
    page.goto(live_server.url + "/admin/", wait_until="networkidle")
    assert page.get_attribute("html", "lang") == "bg"
    shot(page, "05-admin-login")
    page.fill("#id_username", "studio")
    page.fill("#id_password", "studio-pass")
    page.click("input[type=submit]")
    page.goto(live_server.url + "/admin/orders/openorder/")
    assert "Мария Георгиева" in page.inner_text("#result_list") or "2026" in page.inner_text("body")
    assert "Петър Стоянов" not in page.inner_text("body")
    shot(page, "06-admin-open-orders", full=True)
    # the results table must not scroll sideways at 1280 px
    assert page.evaluate(
        "(() => { const e = document.querySelector('#changelist .results');"
        " return e.scrollWidth <= e.clientWidth })()"
    )
    page.goto(f"{live_server.url}/admin/orders/openorder/{orders[2].pk}/change/")
    page.wait_for_selector(".inline-group img")
    assert "Свали всички снимки (ZIP)" in page.inner_text("body")
    shot(page, "06b-admin-order-detail", full=True)
    page.goto(live_server.url + "/admin/orders/closedorder/")
    assert "Петър Стоянов" in page.inner_text("#result_list")
    shot(page, "07-admin-history", full=True)
