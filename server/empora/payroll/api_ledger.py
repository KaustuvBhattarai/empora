"""
JSON API for loan and advance schemes and their schedules (PS-10) and for the payroll voucher setting, voucher and
salary journal (PS-11, PR-5), under /api/v1/payroll. Same conventions as api.py: payroll roles only, JSON bodies,
rules and validation in the services (loans.py, voucher.py).
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import loans, sst_split as sst, voucher
from .api import AUTH, JSON, PAYROLL, _body, _created, _query, report_format
from .responses import csv_download


def _is_text(request) -> bool:
    return (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain')


def _csv_text(request) -> str | None:
    """CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    if _is_text(request):
        return request.body.decode('utf-8', errors='replace')         # text/csv is not one of DRF's parsers
    b = _body(request)
    t = b.get('csv') if isinstance(b, dict) else None
    return t if isinstance(t, str) else None


def _dry_run(request) -> bool:
    q = request.query_params.get('dryRun')
    if q is not None:
        return q.lower() in ('1', 'true', 'yes')
    if _is_text(request):
        return False
    b = request.data if isinstance(request.data, dict) else {}
    return b.get('dryRun') is True


# ---------------------------------------------------------------- loans and advances

@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=loans.SchemeIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loan_schemes(request):
    if request.method == 'POST':
        return _created(loans.create_scheme(request.user, _body(request)))
    return Response(loans.list_schemes(request.user, _query(request)))


@extend_schema(request=loans.SchemePatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loan_scheme(request, id):
    return Response(loans.update_scheme(request.user, id, _body(request)))


@extend_schema(request=loans.LoanPlanIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loan_preview(request):
    """Calculate: the monthly amount and the schedule of a loan or advance before it is saved."""
    return Response(loans.preview_loan(request.user, _body(request)))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def loan_import(request):
    """Rigo's Loan and Advances register as CSV; ?dryRun=1 (or {"dryRun": true}) shows what would be loaded."""
    return Response(loans.import_loans(request.user, _csv_text(request), dry_run=_dry_run(request)))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def loan_schedule(request, id):
    return Response(loans.loan_schedule(request.user, id))


# ---------------------------------------------------------------- voucher setting

@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=voucher.AccountIn, responses={201: dict})
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def gl_accounts(request):
    if request.method == 'POST':
        return _created(voucher.create_account(request.user, _body(request)))
    return Response(voucher.list_accounts(request.user))


@extend_schema(methods=['PATCH'], request=voucher.AccountPatchIn, responses=dict)
@extend_schema(methods=['DELETE'], request=None, responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def gl_account(request, id):
    if request.method == 'DELETE':
        return Response(voucher.delete_account(request.user, id))
    return Response(voucher.update_account(request.user, id, _body(request)))


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['POST'], request=None, responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def sst_split(request):
    """SST on its own payslip line (PR-2): whether it is, and the payroll admin's opt-in (idempotent, audited)."""
    if request.method == 'POST':
        return Response(sst.enable_sst_split(request.user))
    return Response(sst.sst_split(request.user))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def gl_rigo_setting(request):
    """Rigo's voucher setting at Hulas: its accounts and the head associations that apply here."""
    return Response(voucher.apply_rigo_setting(request.user))


@extend_schema(methods=['GET'], responses=dict)
@extend_schema(methods=['PUT'], request=voucher.MappingsIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def gl_mappings(request):
    if request.method == 'PUT':
        return Response(voucher.put_mappings(request.user, _body(request)))
    return Response(voucher.list_mappings(request.user))


@extend_schema(methods=['GET'], parameters=[voucher.LedgerQueryIn], responses=dict)
@extend_schema(methods=['PUT'], request=voucher.LedgerCodeIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_ledger_codes(request):
    if request.method == 'PUT':
        return Response(voucher.put_ledger_code(request.user, _body(request)))
    return Response(voucher.list_ledger_codes(request.user, _query(request)))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def employee_ledger_codes_import(request):
    """CSV: employee code, ledger code (and optionally account code). All rows or none."""
    return Response(voucher.import_ledger_codes(request.user, _csv_text(request)))


# ---------------------------------------------------------------- the voucher and the salary journal

def _journal_response(request, r: dict):
    if r.get('csv') is not None:
        return csv_download(r['filename'], r['csv'])
    return Response(r)


@extend_schema(parameters=[voucher.JournalQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def run_voucher(request, id):
    """One locked run's voucher; ?format=csv downloads it (refused while a head with an amount has no account)."""
    return _journal_response(request, voucher.journal(request.user, {**_query(request), 'runId': id}))


@extend_schema(parameters=[voucher.JournalQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@report_format
def report_journal(request):
    """The salary journal of a locked run (?runId=) or of every locked run of a BS month (?bsYear=&bsMonth=)."""
    return _journal_response(request, voucher.journal(request.user, _query(request)))
