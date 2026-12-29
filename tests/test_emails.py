import logging

import pytest
from django.urls import reverse

from orders.models import Order
from pages.site_config import load
from tests import images
from tests.test_order_form import valid  # noqa: F401  (fixture)
from tests.test_review import FORM


@pytest.fixture
def draft(client, valid, settings):  # noqa: F811
    settings.COMPANY_ALERT_EMAIL = ["a@studio.example", "b@studio.example"]
    client.post(FORM, valid(photos=[images.jpeg(), images.jpeg()]))
    return Order.objects.get()


def _send(client, capture):
    with capture(execute=True):
        return client.post("/porachka/izprati/")


@pytest.mark.django_db
def test_send_makes_both_emails(
    client, draft, mailoutbox, django_capture_on_commit_callbacks, settings
):
    assert _send(client, django_capture_on_commit_callbacks).status_code == 302
    order = Order.objects.get()
    customer, alert = mailoutbox
    assert customer.to == ["test@example.com"] and order.number in customer.subject
    site = load(settings.SITE_CONFIG_PATH)
    assert customer.reply_to == [site["email"]]
    for body in (customer.body, customer.alternatives[0][0]):
        assert site["phone"] in body and site["email"] in body and site["name"] in body
    assert alert.to == ["a@studio.example", "b@studio.example"]
    assert alert.reply_to == ["test@example.com"]
    assert order.number in alert.subject and "Тест Тестов" in alert.body
    assert (
        "Снимки: 2" in alert.body
        and reverse("admin:orders_openorder_change", args=[order.pk]) in alert.body
    )
    for msg in mailoutbox:
        assert msg.alternatives[0][1] == "text/html" and not msg.attachments
        assert order.number in msg.body and order.number in msg.alternatives[0][0]
    assert order.confirmation_sent and order.alert_sent and order.status == "new"


@pytest.mark.django_db
def test_customer_email_skips_service_line_without_service(
    client, draft, mailoutbox, django_capture_on_commit_callbacks
):
    Order.objects.update(service=None)
    _send(client, django_capture_on_commit_callbacks)
    customer = mailoutbox[0]
    assert "Услуга" not in customer.body and "Услуга" not in customer.alternatives[0][0]
    assert "nowrap" in customer.alternatives[0][0]


@pytest.mark.django_db
def test_no_email_for_a_draft_or_refused_send(client, draft, mailoutbox):
    Order.objects.get().photos.all().delete()
    client.post("/porachka/izprati/")  # refused: no photos
    assert mailoutbox == [] and Order.objects.get().status == "draft"


@pytest.mark.django_db
def test_failed_send_keeps_order_and_logs_no_personal_data(
    client, draft, settings, caplog, django_capture_on_commit_callbacks
):
    settings.MAILERS = {"default": {"BACKEND": "tests.test_emails.Broken"}}
    with caplog.at_level(logging.ERROR):
        _send(client, django_capture_on_commit_callbacks)
    order = Order.objects.get()
    assert order.status == "new" and not order.confirmation_sent and not order.alert_sent
    assert client.get("/porachka/blagodarim/").status_code == 200
    assert order.number in caplog.text and "email failed" in caplog.text
    assert "test@example.com" not in caplog.text and "123456" not in caplog.text


from django.core.mail.backends.base import BaseEmailBackend  # noqa: E402


class Broken(BaseEmailBackend):
    def send_messages(self, email_messages):
        raise OSError("refused test@example.com")


@pytest.mark.django_db
def test_send_never_calls_getfqdn(
    client, draft, mailoutbox, monkeypatch, django_capture_on_commit_callbacks
):
    import socket

    from django.core.mail.utils import DNS_NAME

    def boom():
        raise AssertionError("getfqdn called")

    monkeypatch.setattr(socket, "getfqdn", boom)
    monkeypatch.delattr(DNS_NAME, "_fqdn", raising=False)
    _send(client, django_capture_on_commit_callbacks)
    assert len(mailoutbox) == 2
    for msg in mailoutbox:
        assert msg.extra_headers["Message-ID"].endswith("@localhost>")
