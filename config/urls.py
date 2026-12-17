from django.urls import path
from django.views.generic import RedirectView

from routing.views import MapView, RouteView

urlpatterns = [
    path('', RedirectView.as_view(url='/map/?start=New+York,+NY&finish=Los+Angeles,+CA')),
    path('api/v1/route/', RouteView.as_view(), name='route'),
    path('map/', MapView.as_view(), name='map'),
]
