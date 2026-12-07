from django.urls import path

from routing.views import MapView, RouteView

urlpatterns = [
    path('api/v1/route/', RouteView.as_view(), name='route'),
    path('map/', MapView.as_view(), name='map'),
]
