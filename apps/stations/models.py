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


class StationLocation(models.Model):
    """A station has no location row until a source can identify it."""

    class Method(models.TextChoices):
        STORE = "store", "Store number, city and state"
        NAME = "name", "Unique name, city and state"

    station = models.OneToOneField(
        FuelStation, on_delete=models.CASCADE, related_name="location", primary_key=True
    )
    latitude = models.FloatField()
    longitude = models.FloatField()
    source = models.CharField(max_length=500)
    method = models.CharField(max_length=10, choices=Method)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(latitude__range=(-90, 90), longitude__range=(-180, 180)),
                name="valid_station_coordinates",
            ),
        ]
