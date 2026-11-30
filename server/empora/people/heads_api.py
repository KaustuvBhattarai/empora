"""JSON API of branch and department head appointments (docs/rigo-parity CH-8), HR only; rules in heads.py."""
from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response

from empora.files.store import stored_file_response

from . import heads
from .api import ApiView
from .serializers import HeadCompleteIn, HeadIn, HeadsQuery


def _body(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


class HeadsView(ApiView):
    """GET /people/heads?scope=&view=current|history&q=&branchId=&orgUnitId=&kind= -> {heads}; POST -> 201 {id, status}."""

    @extend_schema(operation_id='people_heads', parameters=[HeadsQuery], responses=dict)
    def get(self, request):
        return Response(heads.list_heads(request.user, request.query_params.dict()))

    @extend_schema(operation_id='people_head_create', request=HeadIn, responses={201: dict})
    def post(self, request):
        return Response(heads.create_head(request.user, _body(request)), status=status.HTTP_201_CREATED)


class HeadView(ApiView):
    """PATCH /people/heads/:id -> {ok}; DELETE -> {ok}: while the request waits for approval."""

    @extend_schema(operation_id='people_head_update', request=HeadIn, responses=dict)
    def patch(self, request, id):
        return Response(heads.update_head(request.user, id, _body(request)))

    @extend_schema(operation_id='people_head_delete', request=None, responses=dict)
    def delete(self, request, id):
        return Response(heads.delete_head(request.user, id))


class HeadCompleteView(ApiView):
    @extend_schema(operation_id='people_head_complete', request=HeadCompleteIn, responses=dict)
    def post(self, request, id):
        return Response(heads.complete_head(request.user, id, _body(request)))


class HeadFileView(ApiView):
    @extend_schema(operation_id='people_head_file', parameters=[OpenApiParameter('download', str, required=False)],
                   responses={(200, 'application/octet-stream'): bytes})
    def get(self, request, id):
        return stored_file_response(heads.head_file(request.user, id), download=request.query_params.get('download') == '1')
