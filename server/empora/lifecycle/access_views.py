"""JSON API of the system access register (EV-28), /api/v1/access/... (empora/lifecycle/access.py)."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import IsSignedIn, SameOriginAuthentication

from . import access as acc
from .serializers import (AccessQuery, AccessRequestIn, AccessRevokeAllIn, AccessRoleIn, AccessSystemIn,
                          SystemAccessGroupIn)

OK = {'ok': True}


def _created(data) -> Response:
    return Response(data, status=status.HTTP_201_CREATED)


def _query(request) -> dict:
    return {k: v for k, v in request.query_params.dict().items() if v != ''}


class AccessView(APIView):
    """The session cookie with the Origin check, or a Bearer token. Core HR: no module switch."""
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [IsSignedIn]


class SystemsView(AccessView):
    @extend_schema(operation_id='access_systems', responses=dict)
    def get(self, request):
        return Response(acc.systems(request.user))

    @extend_schema(operation_id='access_system_add', request=AccessSystemIn, responses={201: dict})
    def post(self, request):
        return _created({'id': acc.save_system(request.user, None, request.data)})


class SystemView(AccessView):
    @extend_schema(operation_id='access_system_update', request=AccessSystemIn, responses=dict)
    def patch(self, request, id):
        acc.save_system(request.user, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='access_system_delete', request=None, responses=dict)
    def delete(self, request, id):
        acc.delete_system(request.user, id)
        return Response(OK)


class SystemHoldersView(AccessView):
    @extend_schema(operation_id='access_system_holders', responses=dict)
    def get(self, request, id):
        return Response(acc.system_holders(request.user, id))


class SystemRolesView(AccessView):
    @extend_schema(operation_id='access_role_add', request=AccessRoleIn, responses={201: dict})
    def post(self, request, id):
        return _created({'id': acc.save_role(request.user, id, None, request.data)})


class RoleView(AccessView):
    @extend_schema(operation_id='access_role_update', request=AccessRoleIn, responses=dict)
    def patch(self, request, id):
        acc.save_role(request.user, None, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='access_role_delete', request=None, responses=dict)
    def delete(self, request, id):
        acc.delete_role(request.user, id)
        return Response(OK)


class GroupsView(AccessView):
    @extend_schema(operation_id='access_group_add', request=SystemAccessGroupIn, responses={201: dict})
    def post(self, request):
        return _created({'id': acc.save_group(request.user, None, request.data)})


class GroupView(AccessView):
    @extend_schema(operation_id='access_group_update', request=SystemAccessGroupIn, responses=dict)
    def patch(self, request, id):
        acc.save_group(request.user, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='access_group_delete', request=None, responses=dict)
    def delete(self, request, id):
        acc.delete_group(request.user, id)
        return Response(OK)


class EmployeeAccessView(AccessView):
    @extend_schema(operation_id='access_employee', responses=dict)
    def get(self, request, employee_id):
        return Response(acc.employee_access(request.user, employee_id))


class EmployeeRevokeAllView(AccessView):
    @extend_schema(operation_id='access_employee_revoke_all', request=AccessRevokeAllIn, responses={201: dict})
    def post(self, request, employee_id):
        return _created(acc.revoke_all(request.user, employee_id, request.data))


class RequestsView(AccessView):
    @extend_schema(operation_id='access_requests', parameters=[AccessQuery], responses=dict)
    def get(self, request):
        return Response(acc.requests(request.user, _query(request)))

    @extend_schema(operation_id='access_request_add', request=AccessRequestIn, responses={201: dict})
    def post(self, request):
        return _created(acc.request_change(request.user, request.data))


class RequestCancelView(AccessView):
    @extend_schema(operation_id='access_request_cancel', request=None, responses=dict)
    def post(self, request, id):
        acc.cancel_request(request.user, id)
        return Response(OK)


class LogView(AccessView):
    @extend_schema(operation_id='access_log', parameters=[AccessQuery], responses=dict)
    def get(self, request):
        return Response(acc.change_log(request.user, _query(request)))
