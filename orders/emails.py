import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


def _send(order, template, subject, to, flag, reply_to, **extra):
    """Send one text+HTML email. A failure is logged (no customer data) and never raised."""
    if not to:
        return
    ctx = {"order": order, "photo_count": order.photos.count(), **extra}
    try:
        msg = EmailMultiAlternatives(
            subject,
            render_to_string(f"emails/{template}.txt", ctx),
            to=to,
            reply_to=reply_to or None,
        )
        msg.attach_alternative(render_to_string(f"emails/{template}.html", ctx), "text/html")
        msg.send()
    except Exception as exc:  # the message may hold an address, so log only the type
        logger.error("order %s: %s email failed (%s)", order.number, template, type(exc).__name__)
        return
    type(order).objects.filter(pk=order.pk).update(**{flag: True})


def send_order_emails(order):
    """Confirmation to the customer and alert to the company (wording is temporary)."""
    _send(
        order,
        "confirmation",
        f"Получихме вашата поръчка {order.number}",
        [order.email],
        "confirmation_sent",
        settings.COMPANY_ALERT_EMAIL,
        company_email=", ".join(settings.COMPANY_ALERT_EMAIL),
    )
    admin_url = settings.SITE_URL + reverse("admin:orders_openorder_change", args=[order.pk])
    _send(
        order,
        "alert",
        f"Нова поръчка {order.number}",
        settings.COMPANY_ALERT_EMAIL,
        "alert_sent",
        [order.email],  # replying to the alert answers the customer
        admin_url=admin_url,
    )
