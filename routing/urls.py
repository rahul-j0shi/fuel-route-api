from django.urls import path

from routing.apis import RoutePlanApi

urlpatterns = [
    path("route", RoutePlanApi.as_view(), name="route-plan"),
]
