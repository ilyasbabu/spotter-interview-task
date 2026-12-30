from rest_framework import serializers

from .locations import City, Point, city_name, state_code


class CoordinatesSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)


class LocationField(serializers.Field):
    def to_internal_value(self, value):
        if isinstance(value, str):
            parts = value.split(",")
            if len(parts) == 2 and len(value) <= 120:
                city = city_name(parts[0])
                state = state_code(parts[1].strip())
                if state and city and any(char.isalpha() for char in city):
                    return City(city, state)
        elif isinstance(value, dict):
            coords = CoordinatesSerializer(data=value)
            coords.is_valid(raise_exception=True)
            point = Point(**coords.validated_data)
            lon, lat = point
            # Reject obvious errors locally. The directions response checks borders.
            if (
                (24 <= lat <= 50 and -125 <= lon <= -66)
                or (18 <= lat <= 23 and -161 <= lon <= -154)
                or (51 <= lat <= 72 and (lon <= -129 or lon >= 172))
            ):
                return point
        raise serializers.ValidationError(
            'Use a US location such as "Chicago, IL" or a latitude/longitude object.'
        )


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()

    def validate(self, attrs):
        if attrs["start"] == attrs["finish"]:
            raise serializers.ValidationError("Start and finish must be different.")
        return attrs
