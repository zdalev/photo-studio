import pytest
from django.core import mail

from tests.e2e.conftest import SHOTS, shot

pytestmark = pytest.mark.e2e


def test_home_mobile(page, live_server):
    page.goto(live_server.url + "/")
    assert page.get_attribute("html", "lang") == "bg"
    shot(page, "09-home-mobile")
    assert (SHOTS / "09-home-mobile.png").stat().st_size > 0


def _fill(page, photos):
    page.fill("#id_name", "Тест Тестов")
    page.fill("#id_email", "test@example.com")
    page.fill("#id_phone", "+359 88 123 4567")
    page.fill("#id_description", "Моля, обработка на снимките.")
    page.set_input_files("#id_photos", photos)


def test_order_form_and_errors(page, live_server, tmp_path, settings):
    settings.COMPANY_ALERT_EMAIL = ["studio@example.com"]
    from tests.images import make_image

    sample = tmp_path / "sample.jpg"
    sample.write_bytes(make_image("JPEG", size=(300, 200)))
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
    page.set_input_files("#id_photos", [str(sample), str(sample)])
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
