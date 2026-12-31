from django.contrib import admin
from django.urls import path

from apps.routes.maps import route_geojson, route_map
from apps.routes.views import planner, route_plan, route_preview

from .views import health

urlpatterns = [
    path("", planner, name="planner"),
    path("admin/", admin.site.urls),
    path("api/v1/health/", health, name="health"),
    path("api/v1/routes/preview/", route_preview, name="route-preview"),
    path("api/v1/routes/plan/", route_plan, name="route-plan"),
    path("maps/<uuid:map_id>/", route_map, name="route-map"),
    path("maps/<uuid:map_id>/route.geojson", route_geojson, name="route-geojson"),
]
