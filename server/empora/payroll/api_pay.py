"""
JSON API for pay on the employee record (PS-8), under /api/v1/payroll. Same conventions as api.py: payroll roles
only, JSON bodies, rules and validation in the services.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import overview, pay_changes, pay_heads, pay_stops
from .api import AUTH, JSON, PAYROLL, _body, _query, report_format, report_response


# ---------------------------------------------------------------- pay on the employee record (PS-8)

def _done(r: dict) -> Response:
    """202 while the change waits for another HR user (as POST /assignments)."""
    return Response(r, status=202 if r.get('pending') else 200)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def employee_pay(request, id):
    """Rigo's Pay & Benefits: incomes and deductions with type, source, rate, amount and state."""
    return Response(pay_heads.employee_pay(request.user, id))


@extend_schema(request=pay_heads.ReviseIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_pay_revise(request, id):
    """Add Pay: one head's new amount from a date, with the event reason and a note."""
    return _done(pay_heads.revise_head(request.user, id, _body(request)))


@extend_schema(request=pay_heads.AssignIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_pay_assign(request, id):
    """Assign Income or Assign Deduction: heads given to this person alone, with no amount yet."""
    return Response(pay_heads.assign_heads(request.user, id, _body(request)), status=201)


@extend_schema(request=pay_heads.DisableIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_pay_disable(request, id):
    """Disable a head from a BS month (Basic cannot be disabled)."""
    return _done(pay_heads.disable_head(request.user, id, _body(request)))


@extend_schema(request=pay_heads.RemoveIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_pay_remove(request, id):
    """Delete a head assigned to this person alone that was never given an amount."""
    return Response(pay_heads.remove_head(request.user, id, _body(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def employee_pay_history(request, id):
    """Income Change History of one head (?code=): date, event reason, before and after."""
    return Response(pay_heads.head_history(request.user, id, _query(request)))


# ---------------------------------------------------------------- standing stops of pay (PP-5)

@extend_schema(request=pay_stops.StopIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_stops_view(request):
    """GET ?tab=stopped|history|cancelled: Rigo's Current, History and Cancelled stops. POST: Stop Pay."""
    if request.method == 'GET':
        return Response(pay_stops.list_stops(request.user, _query(request)))
    r = pay_stops.create_stop(request.user, _body(request))
    return Response(r, status=202 if r['pending'] else 201)


@extend_schema(request=pay_stops.ResumeIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_stop_resume(request, id):
    """Resume Payment from a date."""
    return Response(pay_stops.resume_stop(request.user, id, _body(request)))


@extend_schema(request=pay_stops.CancelIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_stop_cancel(request, id):
    """Cancel a stop (a reason is required)."""
    return Response(pay_stops.cancel_stop(request.user, id, _body(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def payroll_overview(request):
    """The payroll overview dashboard (PP-6)."""
    return Response(overview.payroll_overview(request.user))


@extend_schema(parameters=[pay_changes.PayChangesQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def pay_changes_view(request):
    """The pay change register (PP-13); format=csv downloads it."""
    r = pay_changes.list_changes(request.user, _query(request))
    if r['format'] == 'csv':
        return report_response(r)
    return Response({k: v for k, v in r.items() if k != 'format'})


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def pay_change_detail(request, id):
    return Response(pay_changes.change_detail(request.user, id))


@extend_schema(request=pay_changes.CancelIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_change_cancel(request, id):
    """Pay Change - Cancellation: withdraw an approved change whose month is not locked."""
    return _done(pay_changes.cancel_change(request.user, id, _body(request)))
