from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from orders.models import Order


class Command(BaseCommand):
    help = "Delete drafts older than DRAFT_RETENTION_HOURS. Dry run unless --delete is given."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete", action="store_true", help="really delete (default: dry run)"
        )

    def handle(self, *args, delete=False, **options):
        cutoff = timezone.now() - timedelta(hours=settings.DRAFT_RETENTION_HOURS)
        drafts = Order.objects.filter(status=Order.Status.DRAFT, created_at__lt=cutoff)
        count = drafts.count()
        if delete:
            # one by one: Order.delete() -> Photo cascade -> post_delete removes files
            for order in drafts:
                order.delete()
        self.stdout.write(f"{'Deleted' if delete else 'Would delete'} {count} old drafts.")
