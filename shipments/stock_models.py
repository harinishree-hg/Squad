from django.db import models


class StockReading(models.Model):
    branch = models.ForeignKey("shipments.Branch", on_delete=models.CASCADE)
    item = models.CharField(max_length=60)
    date = models.DateField()
    quantity = models.PositiveIntegerField()

    used_today = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["branch", "item", "date"], name="one_reading_per_day")]
