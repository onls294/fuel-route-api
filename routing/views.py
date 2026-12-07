from django.views.generic import TemplateView
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RouteQuerySerializer
from .services.geocoding import GeocodingError
from .services.optimizer import RangeGapError
from .services.osrm import NoRouteFound, RoutingError
from .services.planner import plan_route


def error(code, message, http_status, **extra):
    return Response({'error': {'code': code, 'message': message, **extra}}, status=http_status)


class RouteView(APIView):
    """GET /api/v1/route/?start=Chicago, IL&finish=Houston, TX

    Route, cheapest fuel stops (500 mi range, 10 mpg, full tank at start) and total fuel cost.
    """

    def get(self, request):
        query = RouteQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return error('invalid_request', 'Both "start" and "finish" are required.',
                         status.HTTP_400_BAD_REQUEST, fields=query.errors)
        try:
            result = plan_route(query.validated_data['start'], query.validated_data['finish'])
        except GeocodingError as exc:
            code = 'location_not_found' if exc.status == 404 else 'invalid_location'
            return error(code, str(exc), exc.status)
        except NoRouteFound as exc:
            return error('no_route', str(exc), status.HTTP_422_UNPROCESSABLE_ENTITY)
        except RangeGapError as exc:
            return error('unreachable', str(exc), status.HTTP_422_UNPROCESSABLE_ENTITY,
                         at_mile=round(exc.at_mile, 1))
        except RoutingError as exc:
            http = status.HTTP_504_GATEWAY_TIMEOUT if exc.timeout else status.HTTP_502_BAD_GATEWAY
            return error('routing_unavailable', str(exc), http)
        result['map_url'] = request.build_absolute_uri('/map/') + '?' + request.GET.urlencode()
        return Response(result)


class MapView(TemplateView):
    """GET /map/?start=...&finish=... — draws the API result with Leaflet (same cached result)."""

    template_name = 'routing/map.html'
