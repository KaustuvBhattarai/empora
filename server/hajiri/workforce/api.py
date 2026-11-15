"""
Workforce JSON API under /api/v1/workforce (docs/industrial-baseline.md). DRF views with the project defaults
(hajiri.core.api); every rule, role check and validation stays in the service modules, so the pages and the API
answer the same way. Ids of another company are not found.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from hajiri.core.api import SameOriginAuthentication

from . import org, placement
from .serializers import CostCentreIn, PlacementIn

OK = {'ok': True}


def _created(data) -> Response:
    return Response(data, status=status.HTTP_201_CREATED)


class ApiView(APIView):
    authentication_classes = [SameOriginAuthentication]


# ---------------------------------------------------------------- cost centres

class CostCentresView(ApiView):
    @extend_schema(operation_id='workforce_cost_centres', responses=dict)
    def get(self, request):
        return Response({'costCentres': org.list_cost_centres(request.user)})

    @extend_schema(operation_id='workforce_cost_centre_create', request=CostCentreIn, responses={201: dict})
    def post(self, request):
        return _created({'costCentre': org.create_cost_centre(request.user, request.data)})


class CostCentreView(ApiView):
    @extend_schema(operation_id='workforce_cost_centre_update', request=CostCentreIn, responses=dict)
    def patch(self, request, id):
        return Response({'costCentre': org.update_cost_centre(request.user, id, request.data)})

    @extend_schema(operation_id='workforce_cost_centre_delete', responses=dict)
    def delete(self, request, id):
        org.delete_cost_centre(request.user, id)
        return Response(OK)


# ---------------------------------------------------------------- one person's placement

class PlacementView(ApiView):
    @extend_schema(operation_id='workforce_placement', responses=dict)
    def get(self, request, id):
        return Response(placement.placement(request.user, id))

    @extend_schema(operation_id='workforce_placement_set', request=PlacementIn, responses=dict)
    def put(self, request, id):
        return Response(placement.set_placement(request.user, id, request.data))
