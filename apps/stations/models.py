from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class FuelStation(models.Model):
    opis_id = models.PositiveIntegerField(
        primary_key=True, validators=[MinValueValidator(1)]
    )
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    retail_price = models.DecimalField(
        max_digits=10,
        decimal_places=8,
        validators=[MinValueValidator(Decimal("0.00000001"))],
        help_text="USD per gallon",
    )

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
