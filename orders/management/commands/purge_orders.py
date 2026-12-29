from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from orders.models import Order


def _check_only(qs, status):
    """Self-check: a filter that would select orders of another status must never delete."""
    if qs.exclude(status=status).exists():
        raise CommandError(
            "Вътрешна грешка: филтърът избира поръчки с друг статус. Нищо не е изтрито."
        )


class Command(BaseCommand):
    help = (
        "Изтрива чернови, по-стари от DRAFT_RETENTION_HOURS, и затворени поръчки, по-стари от "
        "CLOSED_ORDER_RETENTION_DAYS. Без --delete само показва. Не се пуска по график."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete", action="store_true", help="наистина изтрива (по подразбиране само показва)"
        )

    def handle(self, *args, delete=False, **options):
        now = timezone.now()
        drafts = Order.objects.filter(
            status=Order.Status.DRAFT,
            created_at__lt=now - timedelta(hours=settings.DRAFT_RETENTION_HOURS),
        )
        closed = Order.objects.filter(
            status=Order.Status.CLOSED,
            closed_at__lt=now - timedelta(days=settings.CLOSED_ORDER_RETENTION_DAYS),
        )
        _check_only(drafts, Order.Status.DRAFT)
        _check_only(closed, Order.Status.CLOSED)
        # evaluated once, before deleting: counts and numbers only, never names or contacts
        draft_count = drafts.count()
        numbers = sorted(closed.values_list("number", flat=True))
        verb = "Изтрити" if delete else "Биха се изтрили"
        if delete:
            # one by one: Order.delete() -> Photo cascade -> post_delete removes files and folder
            for order in [*drafts, *closed]:
                order.delete()
        self.stdout.write(f"{verb} стари чернови: {draft_count}.")
        listed = f" Номера: {', '.join(numbers)}." if numbers else ""
        self.stdout.write(f"{verb} стари затворени поръчки: {len(numbers)}.{listed}")
