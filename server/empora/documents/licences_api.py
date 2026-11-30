"""JSON API of professional licences (docs/rigo-parity CH-12): the licence list and the register; rules in licences.py."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import licences
from .api import AUTH, HR, SIGNED_IN


def _body(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


class LicenceTypesView(APIView):
    """GET /documents/licence-types -> {types}; POST (HR) -> 201 {id}."""
    authentication_classes = AUTH

    def get_permissions(self):
        return [p() if isinstance(p, type) else p for p in (SIGNED_IN if self.request.method == 'GET' else HR)]

    @extend_schema(operation_id='documents_licence_types', responses=dict)
    def get(self, request):
        return Response(licences.list_types(request.user))

    @extend_schema(operation_id='documents_licence_type_create', request=licences.LicenceTypeIn, responses={201: dict})
    def post(self, request):
        return Response(licences.save_type(request.user, _body(request)), status=status.HTTP_201_CREATED)


class LicenceTypeView(APIView):
    authentication_classes = AUTH

    def get_permissions(self):
        return [p() if isinstance(p, type) else p for p in HR]

    @extend_schema(operation_id='documents_licence_type_update', request=licences.LicenceTypeIn, responses=dict)
    def patch(self, request, type_id):
        return Response(licences.save_type(request.user, _body(request), type_id))


class LicencesView(APIView):
    """GET /documents/licences?employeeId=&typeId=&q=&expiring= -> {licences}; POST (HR) -> 201 {id}."""
    authentication_classes = AUTH

    def get_permissions(self):
        return [p() if isinstance(p, type) else p for p in (SIGNED_IN if self.request.method == 'GET' else HR)]

    @extend_schema(operation_id='documents_licences', parameters=[licences.LicencesQuery], responses=dict)
    def get(self, request):
        return Response(licences.list_licences(request.user, request.query_params.dict()))

    @extend_schema(operation_id='documents_licence_create', request=licences.LicenceIn, responses={201: dict})
    def post(self, request):
        return Response(licences.create_licence(request.user, _body(request)), status=status.HTTP_201_CREATED)


class LicenceView(APIView):
    authentication_classes = AUTH

    def get_permissions(self):
        return [p() if isinstance(p, type) else p for p in HR]

    @extend_schema(operation_id='documents_licence_update', request=licences.LicenceIn, responses=dict)
    def patch(self, request, licence_id):
        return Response(licences.update_licence(request.user, licence_id, _body(request)))

    @extend_schema(operation_id='documents_licence_delete', request=None, responses=dict)
    def delete(self, request, licence_id):
        return Response(licences.delete_licence(request.user, licence_id))
