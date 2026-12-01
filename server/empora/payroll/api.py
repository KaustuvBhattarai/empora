"""
Payroll JSON API under /api/v1/payroll (the TS paths) for the React app, Bearer-token integrations and the printable
pages the web app opens directly (payslip, salary sheet, certificates). DRF views with the project defaults
(empora.core.api): the TS error shape and JsonRenderer, and SameOriginAuthentication (the session cookie the React app
sends with fetch(), checked against the Origin as the TS API did, or a Bearer token). HR-only routes declare
HasModule('payroll'); routes employees use themselves (payslips, tax savings, certificates) check access in the
service. Bodies are JSON only; rules and validation stay in the services.
"""
from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from empora.core.api import HasModule, IsSignedIn, SameOriginAuthentication
from empora.core.errors import BadRequestError

from . import (adjustments, attendance_deductions, backdated, bank_history, compliance, custom_fund, deemed_import, deferrals, deposits,
               donations, extra_hours, festival, leave_reports, medical, pay_lines, pay_trend, remote_area, report_scope, services,
               settlement_report, tax_savings, tax_summary, tax_working, transfer)
from . import cit_plans, expense_transfer, insurance
from . import loans as loan_service
from . import serializers as s
from .responses import csv_download, html_response, month_sheet_response, report_csv, sheet_response

NUL = 'text contains a character that is not allowed'
PAYROLL = [IsSignedIn, HasModule('payroll')]
SIGNED_IN = [IsSignedIn]
JSON = [JSONParser]
# The React app sends the session cookie with fetch() and an Origin header, never a CSRF token (as against the TS API).
AUTH = [SameOriginAuthentication]


class ReportFormatNegotiation(DefaultContentNegotiation):
    """`?format=json|csv|html` picks the report format (the TS query parameter), not a DRF renderer: answers are JSON
    unless the view returns a download itself."""

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


def report_format(view):
    """Marks a view whose `format` query parameter is the report format."""
    view.content_negotiation_class = ReportFormatNegotiation
    return view


def _body(request) -> dict:
    b = request.data
    if services.has_nul(b):
        raise BadRequestError(NUL)
    return b


def _query(request) -> dict:
    qd = request.query_params.dict()
    if services.has_nul(qd):
        raise BadRequestError(NUL)
    return qd


def _created(data) -> Response:
    return Response(data, status=status.HTTP_201_CREATED)


def report_response(r: dict):
    """A compliance report: CSV download, or {columns, rows} with whatever else the report adds (warnings, totals)."""
    return report_csv(r) if r['format'] == 'csv' else Response({k: v for k, v in r.items() if k not in ('format', 'filename', 'csv', 'csvRows')})


# ---------------------------------------------------------------- rules, components, structures, assignments

@extend_schema(methods=['GET'], parameters=[s.RulesQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=s.RuleIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def rules(request):
    """Statutory rule versions (shared by every company); only an administrator adds one."""
    if request.method == 'POST':
        return _created(services.create_rule(request.user, _body(request)))
    return Response(services.list_rules(request.user, _query(request)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def rule_approve(request, id):
    return Response(services.approve_rule(request.user, id))


@extend_schema(methods=['POST'], request=s.ComponentIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def components(request):
    if request.method == 'POST':
        return _created(services.create_component(request.user, _body(request)))
    return Response(services.list_components(request.user, _query(request)))


@extend_schema(request=s.ComponentPatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def component(request, code):
    if '\x00' in code:
        raise BadRequestError(NUL)
    return Response(services.update_component(request.user, code, _body(request)))


@extend_schema(methods=['POST'], request=s.StructureIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def structures(request):
    if request.method == 'POST':
        return _created(services.create_structure(request.user, _body(request)))
    return Response(services.list_structures(request.user))


@extend_schema(request=s.StructurePatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def structure(request, id):
    return Response(services.update_structure(request.user, id, _body(request)))


@extend_schema(request=s.StructureVersionIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def structure_versions(request, id):
    return _created(services.add_structure_version(request.user, id, _body(request)))


@extend_schema(methods=['GET'], parameters=[s.EmployeeQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=s.AssignmentIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def assignments(request):
    if request.method == 'POST':
        r = services.create_assignment(request.user, _body(request))
        # With maker-checker on, the salary waits for a second HR user: 202 with the request id.
        return Response(r, status=202) if r.get('pending') else _created(r)
    return Response(services.list_assignments(request.user, _query(request)))


@extend_schema(parameters=[s.EmployeeQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def assignment_history(request):
    # One person's salary history: in force, replaced versions, and each change with its (decrypted) amounts.
    return Response(services.assignment_history(request.user, _query(request)))


@extend_schema(responses={200: str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def assignments_csv(request):
    """The current salaries in the pay import's layout (docs/rigo-parity PS-7); the import's template filters apply."""
    from empora.imports.service import export_pay_csv
    name, body = export_pay_csv(request.user, _query(request))
    return csv_download(name, body)


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def assignments_import(request):
    """Many salaries at once (PS-7): CSV as a text/csv body or JSON {"csv": "..."}; ?dryRun=true checks only, ?reason=."""
    from empora.imports.service import import_pay_csv
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8-sig', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) else None
        text = text if isinstance(text, str) else None
    code, body = import_pay_csv(request.user, text, _query(request))
    return Response(body, status=code)


# ---------------------------------------------------------------- declarations, loans, tax savings

@extend_schema(methods=['GET'], parameters=[s.DeclarationQueryIn], responses=dict)
@extend_schema(methods=['PUT'], request=s.DeclarationIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def declarations(request):
    """Everyone's own declaration (sent to HR as a request); HR's entries for others are recorded as verified."""
    if request.method == 'PUT':
        return Response(services.put_declaration(request.user, _body(request)))
    return Response(services.get_declaration(request.user, _query(request)))


@extend_schema(request=s.DeclarationVerifyIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def declaration_verify(request, employee_id):
    return Response(services.verify_declaration(request.user, employee_id, _body(request)))


@extend_schema(methods=['GET'], parameters=[s.EmployeeQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=loan_service.LoanPlanIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loans(request):
    if request.method == 'POST':
        return _created(services.create_loan(request.user, _body(request)))
    return Response(services.list_loans(request.user, _query(request)))


@extend_schema(request=loan_service.LoanPatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loan(request, id):
    return Response(services.update_loan(request.user, id, _body(request)))


@extend_schema(methods=['GET'], parameters=[s.SavingsQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=s.SavingsIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def tax_savings_root(request):
    if request.method == 'POST':
        return _created(tax_savings.submit_savings(request.user, _body(request)))
    return Response(tax_savings.get_savings(request.user, _query(request)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def tax_savings_cancel(request, id):
    return Response(tax_savings.cancel_savings(request.user, id))


@extend_schema(request=s.EstimateIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def tax_savings_estimate(request):
    return Response(tax_savings.estimate(request.user, _body(request)))


@extend_schema(responses={200: bytes})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def tax_savings_file(request, id, file_id):
    from empora.files.store import stored_file_response
    f = tax_savings.proof_file(request.user, id, file_id)
    return stored_file_response(f, download=request.query_params.get('download') == '1')


# ---------------------------------------------------------------- periods and runs

@extend_schema(methods=['POST'], request=s.PeriodIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def periods(request):
    if request.method == 'POST':
        return _created(services.create_period(request.user, _body(request)))
    return Response(services.list_periods(request.user))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def period_next(request):
    # The month "Start next month" opens, and whether the period before it is closed (PP-2).
    return Response(services.next_period(request.user))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_pay_events(request, id):
    # The period's pay changes, Approved and Pending (PP-1).
    return Response(services.run_pay_events(request.user, id))


@extend_schema(methods=['POST'], request=s.RunIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict, operation_id='api_v1_payroll_runs_list')
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def runs(request):
    if request.method == 'POST':
        return _created(services.create_run(request.user, _body(request)))
    return Response(services.list_runs(request.user))


@extend_schema(request=s.BonusRunIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def bonus_run(request):
    return _created(services.create_bonus_run(request.user, _body(request)))


# ---------------------------------------------------------------- festival allowance rules (PS-4)

@extend_schema(methods=['GET'], responses=dict, operation_id='api_v1_payroll_festival_rules_list')
@extend_schema(methods=['POST'], request=festival.FestivalRuleIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def festival_rules(request):
    if request.method == 'POST':
        return _created(festival.create_rule(request.user, _body(request)))
    return Response(festival.list_rules(request.user))


@extend_schema(request=festival.FestivalRulePatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def festival_rule(request, id):
    return Response(festival.update_rule(request.user, id, _body(request)))


@extend_schema(parameters=[festival.EstimateQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def festival_estimate(request, id):
    r = festival.estimate(request.user, id, _query(request))
    return report_csv(r) if r['format'] == 'csv' else Response(r)


@extend_schema(request=festival.FestivalRunIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def festival_run(request, id):
    return _created(festival.create_festival_run(request.user, id, _body(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run(request, id):
    return Response(services.run_detail(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_preflight(request, id):
    return Response(services.run_preflight(request.user, id))


@extend_schema(request=dict, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_leave_encashment(request, id):
    """Year-end leave encashment in a regular run (LV-3): GET what waits, POST {include} to pay it in this run."""
    from empora.leave import encashment_lines
    if request.method == 'POST':
        return Response(encashment_lines.set_included(request.user, id, request.data))
    return Response(encashment_lines.run_view(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_lock_attendance(request, id):
    # {cutoff}: RigoHR's "Check for ABS / UPL till" (AT-4); an empty body locks the whole period, as before.
    return Response(services.run_lock_attendance(request.user, id, _body(request) if request.data else None))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def run_attendance_grid(request, id):
    """Salary attendance (AT-4): day codes, totals and status per employee; ?format=csv to download."""
    q = _query(request)
    if q.get('format') == 'csv':
        return csv_download(*services.run_attendance_grid_csv(request.user, id, q))
    return Response(services.run_attendance_grid(request.user, id, q))


@extend_schema(request=dict, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_reopen_attendance(request, id, employee_id):
    """Re-open one employee's attendance in a run that is not locked (AT-4): {reason}."""
    return Response(services.run_reopen_attendance(request.user, id, employee_id, _body(request)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_missing_days(request, id):
    return Response(services.run_missing_days(request.user, id))


@extend_schema(methods=['POST'], request=s.InputsIn, responses={201: dict})
@extend_schema(methods=['GET', 'DELETE'], responses=dict)
@api_view(['GET', 'POST', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_inputs(request, id):
    if request.method == 'POST':
        return _created(services.add_inputs(request.user, id, _body(request)))
    if request.method == 'DELETE':       # ?code=: every input on one head (PP-8, Rigo's Delete Adjustments)
        from .input_grid import clear_head
        return Response(clear_head(request.user, id, str(_query(request).get('code') or '').upper()))
    return Response(services.list_inputs(request.user, id))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_deemed_import(request, id):
    """Rigo's Deemed Income Import (PS-20): CSV as a text/csv body, or JSON {"csv": "..."}; all rows or none."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) else None
        text = text if isinstance(text, str) else None
    return Response(deemed_import.import_deemed(request.user, id, text))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_input_heads(request, id):
    return Response(services.input_heads(request.user, id, _query(request).get('employeeId')))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_tax(request, id):
    """Rigo's Tax Adjustment step (PP-12): SST, TDS, adjustments and the adjusted tax per payslip."""
    return Response(services.run_tax(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_tax_adjustments(request, id):
    """Removes every tax adjustment of the run (Rigo's 'Delete Everyone's Tax Adjustment')."""
    return Response(services.remove_tax_adjustments(request.user, id))


@extend_schema(methods=['PATCH'], request=s.InputPatchIn, responses=dict)
@extend_schema(methods=['DELETE'], responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_input(request, id, input_id):
    """Correct or remove a one-time input before the run is approved."""
    if request.method == 'DELETE':
        return Response(services.delete_input(request.user, id, input_id))
    return Response(services.update_input(request.user, id, input_id, _body(request)))


@extend_schema(request=s.ComputeIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_compute(request, id):
    return Response(services.compute(request.user, id, _body(request)))


@extend_schema(request=s.ReviewIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_review(request, id):
    return Response(services.review(request.user, id, _body(request)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_approve(request, id):
    return Response(services.approve(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_lock(request, id):
    return Response(services.lock(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_publish(request, id):
    return Response(services.publish(request.user, id))


@extend_schema(request=s.ReasonIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_reject(request, id):
    """The approver sends a reviewed run back to the preparers, with a reason."""
    return Response(services.reject(request.user, id, _body(request)))


@extend_schema(request=s.ReasonIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_reopen(request, id):
    """An approved run that is not locked goes back to computed (the approval is withdrawn), with a reason."""
    return Response(services.reopen(request.user, id, _body(request)))


@extend_schema(request=s.ReasonIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_cancel(request, id):
    """Withdraw a run before it is locked, with a reason."""
    return Response(services.cancel(request.user, id, _body(request)))


@extend_schema(request=s.MarkIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_mark_disbursed(request, id):
    """Record that the locked run's net pay was transferred."""
    return Response(services.mark(request.user, id, 'disbursed', _body(request)))


@extend_schema(request=s.MarkIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_mark_filed(request, id):
    """Record that the paid run's TDS and contributions were filed."""
    return Response(services.mark(request.user, id, 'filed', _body(request)))


@extend_schema(request=s.HoldIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_holds(request, id):
    return _created(compliance.hold_pay(request.user, id, _body(request)))


@extend_schema(responses={200: str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_ssf_sheet(request, id):
    name, text = services.ssf_sheet(request.user, id)
    return csv_download(name, text)


@extend_schema(parameters=[s.SheetQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def run_salary_sheet(request, id):
    out = sheet_response(*services.salary_sheet_for(request.user, id, _query(request)))
    return Response(out) if isinstance(out, dict) else out


# ---------------------------------------------------------------- payslips

@extend_schema(parameters=[s.PayslipsQueryIn], responses=dict, operation_id='api_v1_payroll_payslips_list')
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def payslips(request):
    return Response(services.list_payslips(request.user, _query(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def payslip(request, id):
    return Response(services.payslip_detail(request.user, id))


@extend_schema(responses={200: str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def payslip_html(request, id):
    return html_response(services.payslip_html(request.user, id))


# ---------------------------------------------------------------- compliance

@extend_schema(methods=['GET'], parameters=[s.OpeningsQueryIn], responses=dict)
@extend_schema(methods=['PUT'], request=s.OpeningIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
@report_format
def opening_balances(request):
    if request.method == 'PUT':
        return Response(compliance.put_opening(request.user, _body(request)))
    r = compliance.list_openings(request.user, _query(request))
    # ?format=csv: the download, in the columns the import takes (PS-5).
    return report_csv(r) if r.get('format') == 'csv' else Response(r)


@extend_schema(request=None, responses=dict)
@api_view(['DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def opening_balance(request, id):
    return Response(compliance.delete_opening(request.user, id))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def opening_import(request):
    """CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) else None   # a JSON list or string is "no CSV", not a crash
        text = text if isinstance(text, str) else None
    # Rigo's file has no fiscal year column: ?fiscalYearStart= gives it.
    fy = str(_query(request).get('fiscalYearStart') or '')
    # ?dryRun=1: the rows and errors by row, nothing saved (AD-3).
    dry = str(_query(request).get('dryRun') or '') in ('1', 'true')
    return Response(compliance.import_openings(request.user, text, int(fy) if fy.isdigit() else None, dry_run=dry))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def optimum_me(request):
    return Response(compliance.optimum_me(request.user))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def optimum_all(request):
    return Response(compliance.optimum_all(request.user, request.query_params.dict()))


@extend_schema(request=s.ApplyCitIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def optimum_apply(request):
    return Response(compliance.apply_cit(request.user, _body(request)))


@extend_schema(methods=['GET'], parameters=[s.HoldsQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=deferrals.DeferIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def holds(request):
    """Held pay; POST defers a month's pay (Rigo's Defer Payment, PP-23)."""
    if request.method == 'POST':
        return Response(deferrals.defer_pay(request.user, _body(request)), status=201)
    return Response(compliance.list_holds(request.user, _query(request)))


@extend_schema(request=s.ReleaseIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def hold_release(request, id):
    return Response(compliance.release_hold(request.user, id, _body(request)))


@extend_schema(request=dict, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def hold_cancel(request, id):
    return Response(compliance.cancel_hold(request.user, id, _body(request)))


@extend_schema(parameters=[s.CertificateQueryIn], responses={200: str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def certificate(request, employee):
    return html_response(compliance.certificate(request.user, employee, _query(request)))


@extend_schema(request=s.LetterSettingsIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def letter_settings(request):
    """Letter settings of the salary and tax certificates (PS-15)."""
    if request.method == 'PUT':
        return Response(compliance.put_letter_settings(request.user, request.data))
    return Response(compliance.get_letter_settings(request.user))


@extend_schema(parameters=[s.AnnualQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_annual_tax(request):
    return report_response(compliance.annual_tax(request.user, _query(request)))


@extend_schema(parameters=[s.SalarySheetQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_salary_sheet(request):
    out = month_sheet_response(*services.month_sheet_for(request.user, _query(request)))
    return Response(out) if isinstance(out, dict) else out


@extend_schema(parameters=[s.PaySummaryQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_pay_summary(request):
    return report_response(pay_lines.pay_summary(request.user, _query(request)))


@extend_schema(parameters=[s.ConsolidatedQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_consolidated(request):
    return report_response(pay_lines.consolidated(request.user, _query(request)))


@extend_schema(parameters=[s.TaxSummaryQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_tax_summary(request):
    return report_response(tax_summary.tax_summary(request.user, _query(request)))


@extend_schema(parameters=[s.RetirementStatementQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_retirement_statement(request):
    return report_response(tax_summary.retirement_statement(request.user, _query(request)))


@extend_schema(parameters=[s.MonthQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_attendance_deductions(request):
    return report_response(attendance_deductions.attendance_deductions(request.user, _query(request)))


@extend_schema(parameters=[s.CustomFundQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_custom_fund(request):
    return report_response(custom_fund.custom_fund(request.user, _query(request)))


@extend_schema(parameters=[s.ExtraHoursQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_extra_hours(request):
    return report_response(extra_hours.extra_hours(request.user, _query(request)))


@extend_schema(parameters=[remote_area.RemoteAreaQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_remote_area(request):
    return report_response(remote_area.remote_area_report(request.user, _query(request)))


@extend_schema(methods=['GET'], parameters=[remote_area.PostingsQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=remote_area.PostingIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def remote_area_postings(request):
    """Remote-area postings (PR-23): each stint with its class and place."""
    if request.method == 'POST':
        return _created(remote_area.create_posting(request.user, _body(request)))
    return Response(remote_area.list_postings(request.user, _query(request)))


@extend_schema(methods=['PATCH'], request=remote_area.PostingIn, responses=dict)
@extend_schema(methods=['DELETE'], responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def remote_area_posting(request, id):
    if request.method == 'DELETE':
        return Response(remote_area.delete_posting(request.user, id))
    return Response(remote_area.update_posting(request.user, id, _body(request)))


@extend_schema(parameters=[s.AdjustmentsQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_adjustments(request):
    return report_response(adjustments.adjustments(request.user, _query(request)))


@extend_schema(parameters=[s.AbstractQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_abstract(request):
    a = pay_lines.abstract(request.user, _query(request))
    if a['format'] == 'csv':
        return csv_download(f"{a['filename']}.csv", pay_lines.abstract_csv(a))
    return Response({k: v for k, v in a.items() if k != 'format'})


@extend_schema(parameters=[s.TaxDepositQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_tax_deposit(request):
    return report_response(deposits.tax_deposit(request.user, _query(request)))


@extend_schema(parameters=[s.FundDepositQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_retirement_deposit(request):
    return report_response(deposits.retirement_deposit(request.user, _query(request)))


@extend_schema(parameters=[s.VarianceRangeQueryIn, OpenApiParameter('runId', str, description='one regular run against the previous one')],
               responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_pay_variance(request):
    r = compliance.pay_variance(request.user, _query(request))
    if 'previous' not in r:
        return report_response(r)
    if r['format'] == 'json':
        return Response({'previous': r['previous'], 'rows': r['rows']})
    return report_csv(r)


@extend_schema(methods=['GET'], parameters=[medical.MedicalQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=medical.MedicalExpenseIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def medical_expenses(request):
    """Rigo's Medical Tax Credit register (PR-21): the year's expenses, or a new one."""
    if request.method == 'POST':
        return Response(medical.add_expense(request.user, request.data), status=201)
    return Response(medical.list_expenses(request.user, _query(request)))


@extend_schema(methods=['PATCH'], request=medical.MedicalExpensePatchIn, responses=dict)
@extend_schema(methods=['DELETE'], responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def medical_expense(request, id):
    if request.method == 'DELETE':
        return Response(medical.delete_expense(request.user, id))
    return Response(medical.update_expense(request.user, id, request.data))


@extend_schema(request=medical.MedicalOpeningIn, responses=dict)
@api_view(['PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def medical_credit_opening(request):
    """The unused medical tax credit an employee brings into a fiscal year (PR-21)."""
    return Response(medical.set_opening(request.user, request.data))


@extend_schema(parameters=[medical.MedicalQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def report_medical_credit(request):
    """Rigo's Medical Tax Credit Details (PR-21): opening, expenses, credit, usable and carry-forward."""
    return Response(medical.report(request.user, _query(request)))


@extend_schema(methods=['GET'], parameters=[donations.DonationQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=donations.DonationIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def donation_list(request):
    """Rigo's Charity and Donation (PP-20): the year's donations, or HR's Add Donation (approved at once)."""
    if request.method == 'POST':
        return Response(donations.add_donation(request.user, request.data), status=201)
    return Response(donations.list_donations(request.user, _query(request)))


@extend_schema(request=donations.DonationDecisionIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def donation_decide(request, id):
    return Response(donations.decide_donation(request.user, id, request.data))


@extend_schema(methods=['GET'], parameters=[donations.DonationQueryIn], responses=dict)
@extend_schema(methods=['POST'], request=donations.DonationIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_donations(request):
    """An employee's own donations; a new one waits in the approvals inbox (object type donation_entry)."""
    if request.method == 'POST':
        return Response(donations.request_donation(request.user, request.data), status=201)
    return Response(donations.my_donations(request.user, _query(request)))


@extend_schema(request=None, responses=dict)
@api_view(['DELETE'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_donation(request, id):
    """Withdraw a donation HR has not decided yet."""
    return Response(donations.withdraw_donation(request.user, id))


@extend_schema(parameters=[tax_working.EmployeeTaxQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def report_employee_tax(request):
    """Rigo's Employee Tax Summary (PR-14): one month's tax worked out line by line."""
    return Response(tax_working.employee_tax(request.user, _query(request)))


@extend_schema(parameters=[tax_working.EmployeeAnnualTaxQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def report_employee_annual_tax(request):
    """Rigo's Employee Annual Tax Details (PR-14): the fiscal year by month, Actual or Forecast."""
    return Response(tax_working.employee_annual_tax(request.user, _query(request)))


@extend_schema(parameters=[s.AnnualQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_fixed_tax(request):
    return report_response(compliance.fixed_tax(request.user, _query(request)))


@extend_schema(parameters=[s.PayTrendQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_pay_trend(request):
    return report_response(pay_trend.pay_trend(request.user, _query(request)))


@extend_schema(parameters=[leave_reports.LiabilityQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_leave_liability(request):
    r = compliance.leave_liability(request.user, _query(request))
    if r['format'] == 'json':
        return Response({k: r[k] for k in ('asOf', 'divisor', 'total', 'totalYearEnd', 'byDepartment', 'columns', 'rows')})
    return report_csv(r)


@extend_schema(parameters=[settlement_report.SettlementsQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_settlements(request):
    """RigoHR's Retirement Settlement Sheet (PR-8)."""
    r = settlement_report.settlement_sheet(request.user, _query(request))
    if r['format'] == 'json':
        return Response({k: r[k] for k in ('from', 'to', 'totals', 'columns', 'rows')})
    return report_csv(r)


@extend_schema(parameters=[leave_reports.EncashmentsQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_leave_encashments(request):
    """RigoHR's Leave Encashment Details (PR-6)."""
    r = leave_reports.leave_encashments(request.user, _query(request))
    if r['format'] == 'json':
        return Response({k: r[k] for k in ('from', 'to', 'total', 'columns', 'rows')})
    return report_csv(r)


@extend_schema(parameters=[s.NoShiftQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_no_shift(request):
    r = services.no_shift_report(request.user, _query(request))
    if r['format'] == 'json':
        return Response({k: r[k] for k in ('period', 'salaried', 'totals', 'rows')})
    return report_csv(r)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def compliance_years(request):
    return Response(compliance.compliance_years(request.user))


# ---------------------------------------------------------------- shared report filters, backdated changes (PR-11, PR-12)

@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def report_periods(request):
    """The BS months and fiscal years that have locked payslips, for the report pickers."""
    return Response(report_scope.report_periods(request.user))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def report_filter_options(request):
    return Response(report_scope.filter_options(request.user))


@extend_schema(parameters=[s.MonthQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_backdated_changes(request):
    return report_response(backdated.backdated_changes(request.user, _query(request)))


# ---------------------------------------------------------------- salary transfer sheet and bank files (PR-4)

@extend_schema(parameters=[s.TransferQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def run_transfer(request, id):
    r = transfer.transfer_sheet(request.user, id, _query(request))
    if r['format'] == 'csv':
        return csv_download(r['filename'], r['csv'])
    return report_response(r)


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=s.BankFileIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_bank_files(request, id):
    """The bank files stored for a run; POST makes (or finds) the file of one bank and stores it."""
    if request.method == 'POST':
        out, created = transfer.create_bank_file(request.user, id, _body(request))
        return Response(out, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
    return Response(transfer.list_bank_files(request.user, id))


@extend_schema(methods=['GET'], responses={200: str})
@extend_schema(methods=['PATCH'], request=s.BankStatusIn, responses=dict)
@api_view(['GET', 'PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def bank_file(request, id):
    """A stored bank file, downloaded again exactly as it was made; PATCH records the bank's answer (PP-26)."""
    if request.method == 'PATCH':
        return Response(bank_history.set_transfer_status(request.user, id, _body(request)))
    name, text = transfer.bank_file_download(request.user, id)
    return csv_download(name, text)


@extend_schema(parameters=[s.BankHistoryQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def bank_files(request):
    """Bank transfer history: every transfer batch with its status (PP-26)."""
    return Response(bank_history.transfer_history(request.user, _query(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def expense_transfer_sheet(request):
    """Approved expense claims waiting to be paid, by bank (PP-26)."""
    return Response(expense_transfer.expense_transfer(request.user, _query(request)))


@extend_schema(request=s.BankFileIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def expense_bank_files(request):
    """The bank file of one bank for the approved expense claims waiting to be paid; they are paid by it (PP-26)."""
    return Response(expense_transfer.create_expense_bank_file(request.user, _body(request)), status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------- CIT plans and requests (PP-18)

@extend_schema(parameters=[cit_plans.PlansQuery], request=cit_plans.PlanIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def cit_plans_view(request):
    if request.method == 'PUT':
        return Response(cit_plans.put_plan(request.user, _body(request)))
    q = request.query_params.dict()
    out = cit_plans.list_plans(request.user, q)
    if q.get('format') == 'csv':
        from empora.reports.csv import csv_response
        return csv_response(f"cit-plans-{out['fiscalYearStart']}", out['columns'], out['plans'])
    return Response(out)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def cit_plan_view(request, id):
    return Response(cit_plans.get_plan(request.user, id))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def cit_plans_import(request):
    """CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) and isinstance(b.get('csv'), str) else ''
    return Response(cit_plans.import_plans(request.user, text))


@extend_schema(request=cit_plans.ApplyManyIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def optimum_apply_many(request):
    return Response(cit_plans.apply_optimum_many(request.user, _body(request)))


@extend_schema(request=cit_plans.RequestIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def my_cit_requests(request):
    if request.method == 'POST':
        return Response(cit_plans.create_request(request.user, _body(request)), status=status.HTTP_201_CREATED)
    return Response(cit_plans.my_requests(request.user))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_cit_request_cancel(request, id):
    return Response(cit_plans.cancel_request(request.user, id))


# ---------------------------------------------------------------- insurance policies (PP-19)


# ---------------------------------------------------------------- insurance policies (PP-19)

def _csv_text(request) -> str:
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        return request.body.decode('utf-8', errors='replace')
    b = _body(request)
    return b.get('csv') if isinstance(b, dict) and isinstance(b.get('csv'), str) else ''


@extend_schema(parameters=[insurance.ListQuery], request=insurance.PolicyIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def insurance_policies(request):
    if request.method == 'POST':
        return Response(insurance.create_policy(request.user, _body(request)), status=status.HTTP_201_CREATED)
    q = request.query_params.dict()
    out = insurance.list_policies(request.user, q)
    if q.get('format') == 'csv':
        from empora.reports.csv import csv_response
        return csv_response(f"insurance-{out['fiscalYearStart']}", out['columns'], out['policies'])
    return Response(out)


@extend_schema(request=insurance.PolicyIn, responses=dict)
@api_view(['GET', 'PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def insurance_policy(request, id):
    if request.method == 'PATCH':
        return Response(insurance.update_policy(request.user, id, _body(request)))
    return Response(insurance.get_policy(request.user, id))


@extend_schema(request=insurance.RenewIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def insurance_policy_renew(request, id):
    return Response(insurance.renew_policy(request.user, id, _body(request)), status=status.HTTP_201_CREATED)


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def insurance_policies_import(request):
    """CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    return Response(insurance.import_policies(request.user, _csv_text(request)))


@extend_schema(responses={(200, 'application/octet-stream'): bytes})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def insurance_policy_document(request, id):
    from empora.files.store import stored_file_response
    return stored_file_response(insurance.document(request.user, id), download=request.GET.get('download') == '1')


@extend_schema(request=insurance.RequestIn, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
@parser_classes(JSON)
def my_insurance_policies(request):
    if request.method == 'POST':
        return Response(insurance.request_policy(request.user, _body(request)), status=status.HTTP_201_CREATED)
    return Response(insurance.my_policies(request.user))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_insurance_policy_cancel(request, id):
    return Response(insurance.cancel_request(request.user, id))
