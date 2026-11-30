"""
Overtime JSON API (the TS routes under /api/v1/ot), called by the React app (frontend/src/api/index.js `ot`) and by
Bearer-token clients. DRF views with SameOriginAuthentication (the session cookie checked against the Origin, as the
TS sameOriginGuard did, since the React app sends no CSRF token) and the project defaults: IsSignedIn, the TS error
shape and JsonRenderer. Roles and validation are checked by the services, with the TS messages.
"""
from __future__ import annotations

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import SameOriginAuthentication
from empora.core.validation import plain

from . import auto_rules, services, types
from .serializers import (OtApprovedLateOut, OtApproveSlipIn, OtAssignIn, OtBulkApproveSlipsIn, OtBulkRequestIn,
                          OtBulkResultsOut,
                          OtCompOffIn, OtCompOffOut, OtCreatedOut, OtOkOut, OtPolicyOut, OtRegisterQueryIn,
                          OtRejectSlipIn, OtRequestIn, OtRequestPatchIn, OtRequestsOut, OtRequestsQueryIn, OtSlipsOut,
                          OtSlipsQueryIn, OtUnapprovedOut, OtUnapprovedQueryIn)


def _query(request) -> dict:
    return request.query_params.dict()


class _OtView(APIView):
    """Cookie requests from the React app pass the Origin check; Bearer clients need none."""
    authentication_classes = [SameOriginAuthentication]


class RequestsView(_OtView):
    """/api/v1/ot/requests: list the requests in the user's scope, or ask for overtime pre-approval."""

    @extend_schema(parameters=[OtRequestsQueryIn], responses=OtRequestsOut)
    def get(self, request):
        return Response({'requests': plain(services.list_requests(request.user, _query(request)))})

    @extend_schema(request=OtRequestIn, responses={201: OtCreatedOut})
    def post(self, request):
        return Response(services.create_request(request.user, request.data), status=status.HTTP_201_CREATED)


class PolicyView(_OtView):
    """/api/v1/ot/policy: the overtime rules in force (caps from settings, pre-approval, past-dated window)."""

    @extend_schema(responses=OtPolicyOut)
    def get(self, request):
        return Response(services.get_policy(request.user))


class RequestsBulkView(_OtView):
    """/api/v1/ot/requests/bulk: the same pre-approval for several people of a crew, each filed or refused alone."""

    @extend_schema(request=OtBulkRequestIn, responses=OtBulkResultsOut)
    def post(self, request):
        return Response(services.create_requests(request.user, request.data))


class RequestsAssignView(_OtView):
    """/api/v1/ot/requests/assign: Rigo's Assign Overtime, approved at once without the chain (AT-17)."""

    @extend_schema(request=OtAssignIn, responses=OtBulkResultsOut)
    def post(self, request):
        return Response(services.assign_requests(request.user, request.data))


class TypesView(_OtView):
    """/api/v1/ot/types: the overtime types (Rigo's Overtime Types), active or archived; add one."""

    @extend_schema(parameters=[types.ListIn], responses=dict)
    def get(self, request):
        return Response(plain(types.list_types(request.user, _query(request))))

    @extend_schema(request=types.OtTypeIn, responses={201: OtCreatedOut})
    def post(self, request):
        return Response(types.create_type(request.user, request.data), status=status.HTTP_201_CREATED)


class TypeView(_OtView):
    """/api/v1/ot/types/<id>: change a type, or delete one no request uses."""

    @extend_schema(request=types.OtTypeIn, responses=OtOkOut)
    def put(self, request, id):
        return Response(types.update_type(request.user, id, request.data))

    @extend_schema(request=None, responses=OtOkOut)
    def delete(self, request, id):
        return Response(types.delete_type(request.user, id))


class TypeArchiveView(_OtView):
    @extend_schema(request=types.ArchiveIn, responses=OtOkOut)
    def post(self, request, id):
        return Response(types.archive_type(request.user, id, request.data))


class AutoRulesView(_OtView):
    """/api/v1/ot/auto-rules: Rigo's Automatic Overtime switch and Automatic Overtime Rules (PS-18)."""

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(auto_rules.get_rules(request.user))

    @extend_schema(request=auto_rules.RulesIn, responses=dict)
    def put(self, request):
        return Response(auto_rules.put_rules(request.user, request.data))


class RequestView(_OtView):
    """/api/v1/ot/requests/<id>: correct a pending request before anyone decides it."""

    @extend_schema(request=OtRequestPatchIn, responses=OtOkOut)
    def patch(self, request, id):
        return Response(services.update_request(request.user, id, request.data))


class RequestCancelView(_OtView):
    @extend_schema(request=None, responses=OtOkOut)
    def post(self, request, id):
        return Response(services.cancel_request(request.user, id))


class UnapprovedView(_OtView):
    """/api/v1/ot/unapproved: days whose overtime was set to zero for want of a pre-approval."""

    @extend_schema(parameters=[OtUnapprovedQueryIn], responses=OtUnapprovedOut)
    def get(self, request):
        return Response(plain(services.unapproved(request.user, _query(request))))


class SlipsView(_OtView):
    """/api/v1/ot/slips: overtime detected from punches (HR all, a manager their team, an employee their own)."""

    @extend_schema(parameters=[OtSlipsQueryIn], responses=OtSlipsOut)
    def get(self, request):
        return Response({'slips': plain(services.list_slips(request.user, _query(request)))})


class SlipApproveView(_OtView):
    @extend_schema(request=OtApproveSlipIn, responses=OtApprovedLateOut)
    def post(self, request, id):
        return Response(services.approve_slip(request.user, id, request.data or {}))


class SlipsBulkApproveView(_OtView):
    @extend_schema(request=OtBulkApproveSlipsIn, responses=OtBulkResultsOut)
    def post(self, request):
        return Response(services.bulk_approve_slips(request.user, request.data))


class SlipRejectView(_OtView):
    @extend_schema(request=OtRejectSlipIn, responses=OtOkOut)
    def post(self, request, id):
        return Response(services.reject_slip(request.user, id, request.data))


class SlipCompOffView(_OtView):
    @extend_schema(request=OtCompOffIn, responses=OtCompOffOut)
    def post(self, request, id):
        return Response(services.comp_off_slip(request.user, id, request.data or {}))


class SlipSubstituteLeaveView(_OtView):
    @extend_schema(request=None, responses=OtCompOffOut)
    def post(self, request, id):
        return Response(services.choose_substitute_leave(request.user, id))


class _JsonOnly(BaseContentNegotiation):
    """Always the JSON renderer: `?format=` is the register's own parameter (json or csv), not DRF's format
    override, and the CSV answer is built by the view."""

    def select_parser(self, request, parsers):
        return parsers[0]

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


class RegisterView(_OtView):
    """/api/v1/ot/register: the inspector-ready overtime register (JSON or CSV)."""
    content_negotiation_class = _JsonOnly

    @extend_schema(parameters=[OtRegisterQueryIn],
                   responses={200: OpenApiResponse(description='{"register": [...]} or text/csv')})
    def get(self, request):
        format_, data = services.register(request.user, _query(request))
        if format_ == 'csv':
            return HttpResponse(services.register_csv(data), content_type='text/csv; charset=utf-8')
        return Response({'register': plain(data)})
