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

from . import backdated, cit_plans, compliance, insurance, report_scope, services, tax_savings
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
    """A compliance report: CSV download, or {columns, rows} with whatever else the report adds (warnings, totals)."""
    return report_csv(r) if r['format'] == 'csv' else Response({k: v for k, v in r.items() if k not in ('format', 'filename', 'csv')})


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


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def period_next(request):
    # The month "Start next month" opens, and whether the period before it is closed (PP-2).
    return Response(services.next_period(request.user))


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


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_input_heads(request, id):
    return Response(services.input_heads(request.user, id, _query(request).get('employeeId')))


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
def opening_balances(request):
    if request.method == 'PUT':
        return Response(compliance.put_opening(request.user, _body(request)))
    return Response(compliance.list_openings(request.user, _query(request)))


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
    return Response(compliance.import_openings(request.user, text))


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


@extend_schema(parameters=[s.TaxDepositQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_tax_deposit(request):
    return report_response(compliance.tax_deposit(request.user, _query(request)))


@extend_schema(parameters=[s.FundDepositQueryIn], responses=dict)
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
