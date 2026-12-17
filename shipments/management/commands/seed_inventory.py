from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from shipments.models import Branch
from shipments.stock_models import StockReading


class Command(BaseCommand):
    help = "Add SAMPLE stock history for the demo"

    def handle(self, *args, **options):
        today = timezone.localdate()
        for n, branch in enumerate(Branch.objects.all()):
            for item, start, per_day in [("A4 Paper", 400, 25 + 30 * (n % 2)), ("Toner", 60, 2 + n % 3)]:
                for ago in range(7, -1, -1):
                    StockReading.objects.get_or_create(
                        branch=branch, item=item, date=today - timedelta(days=ago),
                        defaults={"quantity": max(0, start - per_day * (7 - ago))})
        self.stdout.write(f"Sample data ready for {Branch.objects.count()} branches.")
