"""The company-wide change log (docs/rigo-parity/10-admin.md AD-8): GET /api/v1/audit/changes, a page as JSON or, with
format=csv, every selected row as CSV. HR and administrators (the service checks)."""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from empora.core.api import IsSignedIn, SameOriginAuthentication

from . import service


@extend_schema(parameters=[service.ChangesQueryIn], responses=OpenApiTypes.OBJECT,
               summary='Change log: sign-ins, employee records or settings (HR)')
@api_view(['GET'])
@authentication_classes([SameOriginAuthentication])
@permission_classes([IsSignedIn])
def changes(request):
    query = {k: v for k, v in request.query_params.items() if k != 'format'}
    if request.query_params.get('format') == 'csv':
        return service.changes_csv(request.user, query)
    return Response(service.changes(request.user, query))
