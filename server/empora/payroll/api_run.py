"""
Pay run endpoints for the wizard's steps as Rigo shows them (docs/rigo-parity/07-payroll-processing.md): the review
views and each payslip's calculation (PP-7). Rules live in the domain modules.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from empora.core.auth import company_id_of
from empora.core.validation import parse_uuid, plain, validate
from empora.reports.csv import csv_response

from . import review
from . import runs as svc
from .api import AUTH, PAYROLL, _query
from .services import require_payroll


class ReviewQueryIn(serializers.Serializer):
    view = serializers.ChoiceField(review.VIEWS, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    workerCategoryId = serializers.UUIDField(required=False)
    jobLevel = serializers.CharField(max_length=40, required=False)
    population = serializers.ChoiceField(('all', 'active', 'retired'), required=False)
    flag = serializers.CharField(max_length=80, required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


def _run(request, id_) -> tuple[str, dict]:
    require_payroll(request.user)
    cid = company_id_of(request.user)
    run = svc.get_run(cid, parse_uuid(id_))
    run['period_end_ad'] = svc.get_period(cid, run['period_id'])['end_ad']
    return cid, run


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_review(request, id):
    # GET /payroll/runs/:id/payslips: one view of the run's payslips, filtered, with flags in words (?format=csv).
    cid, run = _run(request, id)
    qy = plain(validate(ReviewQueryIn, _query(request)))
    out = review.review(cid, run, qy)
    if qy.get('format') == 'csv':
        cols, rows = review.csv_table(out)
        return csv_response(f"pay-run-{out['view']}", cols, rows)
    return Response(out)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_calculation(request, id, payslip_id):
    # GET /payroll/runs/:id/payslips/:payslipId/calculation: Rigo's Pay Calculation for one payslip.
    cid, run = _run(request, id)
    return Response(review.calculation(cid, run, parse_uuid(payslip_id)))
