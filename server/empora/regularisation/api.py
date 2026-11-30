"""
Attendance-correction JSON API (the TS routes under /api/v1/regularisation) and the offline clock-in flush the page
script posts to. DRF views with the project defaults (empora.core.api): IsSignedIn, the TS error shape and
JsonRenderer. The /api/v1 views authenticate with SameOriginAuthentication (the React app sends the cookie with an
Origin check, never a CSRF token); the page script's offline flush keeps EmporaAuthentication (cookie with CSRF, or
Bearer). Rules and validation stay in services.py.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import SameOriginAuthentication

from . import services
from .serializers import (AssignTimeIn, CorrectionCancelOut, CorrectionCreatedOut, CorrectionIn, CorrectionListOut,
                          CorrectionQueryIn, OfflineClockIn, RecordedQueryIn)


class RequestsView(APIView):
    """/api/v1/regularisation: list (own, team or all; with ?page= or ?stage=, HR's Time Requests one page at a time;
    ?format=csv, its download) and file a correction or a time request (`lines`)."""
    authentication_classes = [SameOriginAuthentication]     # the React app's cookie requests: Origin check, as in TS

    @extend_schema(parameters=[CorrectionQueryIn], responses=CorrectionListOut)
    def get(self, request):
        q = request.query_params.dict()
        if q.get('format') == 'csv':
            return services.requests_csv(request.user, q)
        if q.get('page') or q.get('stage'):
            return Response(services.request_page(request.user, q))
        return Response({'requests': services.list_requests(request.user, q)})

    # A body with `lines` is a time request (TimeRequestIn); without, one correction (CorrectionIn).
    @extend_schema(request=CorrectionIn, responses={201: CorrectionCreatedOut})
    def post(self, request):
        return Response(services.create_request(request.user, request.data), status=status.HTTP_201_CREATED)


class RecordedView(APIView):
    """/api/v1/regularisation/recorded?employeeId=&from=&to=: what the device recorded on each day, for the time request
    and Assign Time forms (oneself, one's team, or anyone for HR)."""
    authentication_classes = [SameOriginAuthentication]

    @extend_schema(parameters=[RecordedQueryIn], responses=dict)
    def get(self, request):
        return Response(services.recorded_for(request.user, request.query_params.dict()))


class AssignView(APIView):
    """/api/v1/regularisation/assign: HR's Assign Time, approved without the approval chain (202 when it waits for a
    second HR user)."""
    authentication_classes = [SameOriginAuthentication]

    @extend_schema(request=AssignTimeIn, responses={201: CorrectionCreatedOut, 202: dict})
    def post(self, request):
        code, body = services.assign_time(request.user, request.data)
        return Response(body, status=code)


class CancelView(APIView):
    """/api/v1/regularisation/<id>/cancel: withdraw a pending correction."""
    authentication_classes = [SameOriginAuthentication]

    @extend_schema(request=None, responses=CorrectionCancelOut)
    def post(self, request, id):
        return Response(services.cancel_request(request.user, id))


class OfflineFlushView(APIView):
    """/_/regularisation/offline (app.js data-offline-flush-url): one clock-in queued while offline. 201 when filed,
    4xx {"error"} to drop it with that message."""

    @extend_schema(request=OfflineClockIn, responses={201: CorrectionCreatedOut})
    def post(self, request):
        return Response(services.flush_offline_punch(request.user, request.data), status=status.HTTP_201_CREATED)
