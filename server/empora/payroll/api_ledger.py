"""
JSON API for loan and advance schemes and their schedules (PS-10), under /api/v1/payroll. Same conventions as
api.py: payroll roles only, JSON bodies, rules and validation in the services (loans.py).
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import loans
from .api import AUTH, JSON, PAYROLL, _body, _created, _query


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
