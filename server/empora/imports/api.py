"""
HR data import API (docs/rigo-parity EV-1): GET kinds and templates, POST a sheet (multipart: kind, options as JSON,
file), GET the job with its rows, POST apply or cancel. Roles and company scoping are in service.py.
"""
from __future__ import annotations

import json

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import SameOriginAuthentication
from empora.core.errors import BadRequestError

from . import service


class ApiView(APIView):
    authentication_classes = [SameOriginAuthentication]


def _options(raw) -> dict:
    if raw in (None, ''):
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        raise BadRequestError('options must be a JSON object')
    if not isinstance(v, dict):
        raise BadRequestError('options must be a JSON object')
    return v


class KindsView(ApiView):
    @extend_schema(operation_id='imports_kinds', responses=dict)
    def get(self, request):
        """The import kinds this user may run, each with its open job (if any)."""
        return Response(service.list_kinds(request.user))


class SelectiveFieldsView(ApiView):
    @extend_schema(operation_id='imports_selective_fields', parameters=[OpenApiParameter('category', str)], responses=dict)
    def get(self, request):
        """The fields of a Selective Data Import category (personal, accounts) or the pay heads (fixed_income)."""
        return Response(service.selective_fields(request.user, request.query_params.get('category') or ''))


class TemplateView(ApiView):
    @extend_schema(operation_id='imports_template', responses={200: bytes})
    def get(self, request, kind):
        """?dateSystem=ad|bs, ?employees=active|retired (basic), ?category=&fields=a,b (selective), ?branchId=&orgUnitId=
        &level=&categoryId=&heads= (pay), ?format=csv for the data sheet alone."""
        name, body, ctype = service.template(request.user, kind, request.query_params.dict())
        resp = HttpResponse(body, content_type=ctype)
        resp['Content-Disposition'] = f'attachment; filename="{name}"'
        resp['Cache-Control'] = 'no-store'
        return resp


class JobsView(ApiView):
    parser_classes = [MultiPartParser, JSONParser]

    @extend_schema(operation_id='imports_list', parameters=[OpenApiParameter('kind', str, required=False)], responses=dict)
    def get(self, request):
        return Response(service.list_jobs(request.user, request.query_params.get('kind') or None))

    @extend_schema(operation_id='imports_upload', request=dict, responses={201: dict})
    def post(self, request):
        """multipart/form-data: kind, options (a JSON object), file (CSV or .xlsx, up to 5 MB). The rows are checked at
        once; the answer is the job with its rows."""
        out = service.upload(request.user, request.data.get('kind'), _options(request.data.get('options')),
                             request.FILES.get('file'))
        return Response(out, status=status.HTTP_201_CREATED)


class JobView(ApiView):
    @extend_schema(operation_id='imports_get', parameters=[OpenApiParameter('rows', str, enum=['all', 'ok', 'issues', 'unchanged'],
                                                                            required=False)], responses=dict)
    def get(self, request, id):
        return Response(service.get_job(request.user, id, request.query_params.get('rows') or 'all'))


class ApplyView(ApiView):
    @extend_schema(operation_id='imports_apply', request=None, responses=dict)
    def post(self, request, id):
        """Import the valid rows, or send the job for its second approval."""
        return Response(service.apply(request.user, id))


class CancelView(ApiView):
    @extend_schema(operation_id='imports_cancel', request=None, responses=dict)
    def post(self, request, id):
        return Response(service.cancel(request.user, id))
