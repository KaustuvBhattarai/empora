"""
JSON API for pay on the employee record (PS-8), under /api/v1/payroll. Same conventions as api.py: payroll roles
only, JSON bodies, rules and validation in the services.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import advances, arrears, overview, pay_batches, pay_changes, pay_heads, pay_stops, reset_rules
from .api import AUTH, JSON, PAYROLL, SIGNED_IN, _body, _query, report_format, report_response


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


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=pay_batches.AssignBulkIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_assign_bulk(request):
    """Rigo's "Assign this income to similar other employees, too" (PS-9): GET the choices, POST to Check (dryRun) or save."""
    if request.method == 'GET':
        return Response(pay_batches.similar_options(request.user))
    return _done(pay_batches.assign_bulk(request.user, _body(request)))


# ---------------------------------------------------------------- mass increment (PP-14)

@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=pay_batches.BatchIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_change_batches(request):
    """Mass increments in progress (drafts and waiting), or a new draft."""
    if request.method == 'GET':
        return Response(pay_batches.list_batches(request.user))
    return Response(pay_batches.create_batch(request.user, _body(request)), status=201)


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['PATCH'], request=pay_batches.BatchIn, responses=dict)
@api_view(['GET', 'PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
@report_format
def pay_change_batch(request, id):
    """A mass increment (format=csv downloads its rows), or Save draft."""
    if request.method == 'PATCH':
        return Response(pay_batches.update_batch(request.user, str(id), _body(request)))
    if request.query_params.get('format') == 'csv':
        return report_response(pay_batches.rows_csv(request.user, str(id)))
    return Response(pay_batches.get_batch(request.user, str(id)))


@extend_schema(request=pay_batches.BatchIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_change_batch_find(request, id):
    return Response(pay_batches.find_rows(request.user, str(id), _body(request)))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_change_batch_import(request, id):
    """The downloaded file with After filled: a text/csv body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) and isinstance(b.get('csv'), str) else None
    r = pay_batches.import_rows(request.user, str(id), text)
    return Response(r, status=200 if r['ok'] else 422)


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def pay_change_batch_submit(request, id):
    return _done(pay_batches.submit_batch(request.user, str(id)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def pay_change_batch_cancel(request, id):
    return Response(pay_batches.cancel_batch(request.user, str(id)))


# ---------------------------------------------------------------- arrear review (PP-21)

@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def run_arrears(request, id):
    """Rigo's Arrear Review of a regular run; format=csv downloads it."""
    r = arrears.review(request.user, str(id), request.query_params.get('format'))
    if r['format'] == 'csv':
        return report_response(r)
    return Response({k: v for k, v in r.items() if k != 'format'})


@extend_schema(request=arrears.OverrideIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_arrears_override(request, id, employee_id):
    """HR's arrears for one employee ({amount, reason}), or {amount: null} to restore the calculated arrears."""
    return Response(arrears.set_override(request.user, str(id), str(employee_id), _body(request)))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_arrears_import(request, id):
    """"Employee code, Amount, Reason" as a text/csv body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) and isinstance(b.get('csv'), str) else None
    r = arrears.import_overrides(request.user, str(id), text)
    return Response(r, status=200 if r['ok'] else 422)


# ---------------------------------------------------------------- salary advances (PS-19) and the reset income rule (PS-26)

@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['PUT'], request=advances.RuleIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def advance_rule(request):
    """Rigo's Salary Advance Rule."""
    if request.method == 'PUT':
        return Response(advances.put_rule(request.user, _body(request)))
    return Response(advances.get_rule(request.user))


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=advances.RequestIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def my_advance_requests(request):
    """The employee's advance requests and what they may request; POST requests one (Rigo's Advance request)."""
    if request.method == 'POST':
        return Response(advances.create_request(request.user, _body(request)), status=201)
    return Response(advances.my_requests(request.user))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_advance_request_cancel(request, id):
    return Response(advances.cancel_request(request.user, id))


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['PUT'], request=reset_rules.RulesIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def reset_rules_view(request):
    """Rigo's Reset Income Rule."""
    if request.method == 'PUT':
        return Response(reset_rules.put_rules(request.user, _body(request)))
    return Response(reset_rules.get_rules(request.user))
