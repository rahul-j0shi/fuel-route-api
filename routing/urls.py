from django.urls import re_path

from routing.apis import RoutePlanApi

urlpatterns = [
    # Works with or without a slash at the end.
    re_path(r"^route/?$", RoutePlanApi.as_view(), name="route-plan"),
]
