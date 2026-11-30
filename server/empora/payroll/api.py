"""
Payroll JSON API under /api/v1/payroll (the TS paths) for the React app, Bearer-token integrations and the printable
pages the web app opens directly (payslip, salary sheet, certificates). DRF views with the project defaults
(empora.core.api): the TS error shape and JsonRenderer, and SameOriginAuthentication (the session cookie the React app
sends with fetch(), checked against the Origin as the TS API did, or a Bearer token). HR-only routes declare
HasModule('payroll'); routes employees use themselves (payslips, tax savings, certificates) check access in the
service. Bodies are JSON only; rules and validation stay in the services.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from empora.core.api import HasModule, IsSignedIn, SameOriginAuthentication
from empora.core.errors import BadRequestError

from . import compliance, deemed_import, donations, festival, medical, services, tax_savings, tax_working
from . import serializers as s
from .responses import csv_download, html_response, report_csv, sheet_response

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
    """A compliance report: CSV download, or {columns, rows}."""
    return report_csv(r) if r['format'] == 'csv' else Response({'columns': r['columns'], 'rows': r['rows']})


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
    return Response(services.list_components(request.user))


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
@extend_schema(methods=['POST'], request=s.LoanIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loans(request):
    if request.method == 'POST':
        return _created(services.create_loan(request.user, _body(request)))
    return Response(services.list_loans(request.user, _query(request)))


@extend_schema(request=s.LoanPatchIn, responses=dict)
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


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_lock_attendance(request, id):
    return Response(services.run_lock_attendance(request.user, id))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_missing_days(request, id):
    return Response(services.run_missing_days(request.user, id))


@extend_schema(methods=['POST'], request=s.InputsIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_inputs(request, id):
    if request.method == 'POST':
        return _created(services.add_inputs(request.user, id, _body(request)))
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
    return Response(compliance.import_openings(request.user, text, int(fy) if fy.isdigit() else None))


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
    return Response(compliance.optimum_all(request.user))


@extend_schema(request=s.ApplyCitIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def optimum_apply(request):
    return Response(compliance.apply_cit(request.user, _body(request)))


@extend_schema(parameters=[s.HoldsQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def holds(request):
    return Response(compliance.list_holds(request.user, _query(request)))


@extend_schema(request=s.ReleaseIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def hold_release(request, id):
    return Response(compliance.release_hold(request.user, id, _body(request)))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def hold_cancel(request, id):
    return Response(compliance.cancel_hold(request.user, id))


@extend_schema(parameters=[s.CertificateQueryIn], responses={200: str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def certificate(request, employee):
    return html_response(compliance.certificate(request.user, employee, _query(request)))


@extend_schema(parameters=[s.AnnualQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_annual_tax(request):
    return report_response(compliance.annual_tax(request.user, _query(request)))


@extend_schema(parameters=[s.MonthQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_tax_deposit(request):
    return report_response(compliance.tax_deposit(request.user, _query(request)))


@extend_schema(parameters=[s.MonthQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_retirement_deposit(request):
    return report_response(compliance.retirement_deposit(request.user, _query(request)))


@extend_schema(parameters=[s.VarianceQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_pay_variance(request):
    r = compliance.pay_variance(request.user, _query(request))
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


@extend_schema(parameters=[s.LiabilityQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_leave_liability(request):
    r = compliance.leave_liability(request.user, _query(request))
    if r['format'] == 'json':
        return Response({'asOf': r['asOf'], 'divisor': r['divisor'], 'total': r['total'], 'byDepartment': r['byDepartment'], 'rows': r['rows']})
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
