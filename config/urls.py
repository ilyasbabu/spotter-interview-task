from django.contrib import admin
from django.urls import path

from apps.routes.views import route_plan, route_preview

from .views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health, name="health"),
    path("api/v1/routes/preview/", route_preview, name="route-preview"),
    path("api/v1/routes/plan/", route_plan, name="route-plan"),
]
