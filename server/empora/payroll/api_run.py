"""
Pay run endpoints for the wizard's steps as Rigo shows them (docs/rigo-parity/07-payroll-processing.md): the review
views and each payslip's calculation (PP-7), the inputs grid with its upload and template (PP-8), the unpaid days and
overtime lists (PP-9), the approver's month-on-month summary (PP-10), per-step sign-off (PP-22), and unpublishing,
e-mailing and downloading the payslips (PP-16). Rules live in the domain modules.
"""
from __future__ import annotations

from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from empora.core.auth import company_id_of
from empora.core.errors import BadRequestError
from empora.core.validation import parse_uuid, plain, validate
from empora.reports.csv import csv_response

from . import addon, input_grid, payslip_mail, review, run_lists, run_steps, run_summary
from . import runs as svc
from .api import AUTH, JSON, PAYROLL, _body, _query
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


# ---------------------------------------------------------------- inputs grid and upload (PP-8)

class CellIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    code = serializers.RegexField(r'^[A-Z][A-Z0-9_]{0,31}$')
    amount = serializers.CharField(max_length=20, allow_null=True, allow_blank=True)


class CellsIn(serializers.Serializer):
    cells = CellIn(many=True, allow_empty=False, max_length=5000)


def _codes(request) -> list[str]:
    raw = _query(request).get('codes') or ''
    return [c.strip().upper() for c in str(raw).split(',') if c.strip()][:60]


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_inputs_grid(request, id):
    # GET /payroll/runs/:id/inputs/grid?codes=: employees by heads, with each input and its amount before.
    return Response(input_grid.grid(request.user, id, _codes(request)))


@extend_schema(request=CellsIn, responses=dict)
@api_view(['PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_inputs_cells(request, id):
    # PUT /payroll/runs/:id/inputs/cells {cells: [{employeeId, code, amount|null}]}: set or clear grid cells.
    b = plain(validate(CellsIn, _body(request)))
    return Response(input_grid.set_cells(request.user, id, b['cells']))


@extend_schema(request={'multipart/form-data': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes([MultiPartParser])
def run_inputs_import(request, id):
    # POST /payroll/runs/:id/inputs/import (multipart: file, dryRun): an .xlsx or .csv grid, all rows or none.
    f = request.FILES.get('file')
    if f is None:
        raise BadRequestError('attach the .xlsx or .csv file as "file"')
    dry = str(request.data.get('dryRun') or '').lower() in ('1', 'true', 'yes')
    return Response(input_grid.import_upload(request.user, id, f.name, f.read(), dry))


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_inputs_template(request, id):
    # GET /payroll/runs/:id/inputs/template?codes=: the upload template (CSV) for the chosen heads.
    cols, rows = input_grid.template_rows(request.user, id, _codes(request))
    return csv_response('pay-run-inputs', cols, rows)


# ---------------------------------------------------------------- leave, absence and overtime lists (PP-9)

def _state(request, allowed: tuple[str, ...]) -> str:
    v = str(_query(request).get('state') or allowed[0])
    if v not in allowed:
        raise BadRequestError(f"state must be one of {', '.join(allowed)}")
    return v


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_absence(request, id):
    # GET /payroll/runs/:id/absence?state=settled|pending: unpaid days per employee, or requests still waiting.
    cid, run = _run(request, id)
    return Response(run_lists.absence(cid, run, _state(request, ('settled', 'pending'))))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_absence_days(request, id, employee_id):
    # GET /payroll/runs/:id/absence/:employeeId: one employee's unpaid days, day by day.
    cid, run = _run(request, id)
    return Response(run_lists.absence_days(cid, run, str(parse_uuid(employee_id))))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_overtime(request, id):
    # GET /payroll/runs/:id/overtime?state=to_pay|posted|waiting.
    cid, run = _run(request, id)
    return Response(run_lists.overtime(cid, run, _state(request, ('to_pay', 'posted', 'waiting'))))


# ---------------------------------------------------------------- the approver's summary (PP-10)

@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_summary_view(request, id):
    # GET /payroll/runs/:id/summary: each head this month and last, and the counts with their people.
    cid, run = _run(request, id)
    return Response(run_summary.summary(cid, run))


# ---------------------------------------------------------------- per-step sign-off (PP-22)

@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_steps_view(request, id):
    # GET /payroll/runs/:id/steps: each step's sign-off (who and when), and whether the policy requires them.
    cid, run = _run(request, id)
    return Response({'steps': run_steps.steps_of(cid, run), 'required': svc.payroll_policy(cid)['stepSignOff']})


@extend_schema(request=None, responses=dict)
@api_view(['POST', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_step_done(request, id, step):
    # POST /payroll/runs/:id/steps/:step/done marks the step done; DELETE is "Needs another look".
    cid, run = _run(request, id)
    act = run_steps.sign if request.method == 'POST' else run_steps.unsign
    return Response({'steps': act(cid, run['id'], step, request.user.id), 'required': svc.payroll_policy(cid)['stepSignOff']})


# ---------------------------------------------------------------- payslips: unpublish, e-mail, bulk download (PP-16)

class UnpublishIn(serializers.Serializer):
    reason = serializers.CharField(min_length=5, max_length=500)


class EmailIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=5000)
    all = serializers.BooleanField(required=False)


class MailQueryIn(ReviewQueryIn):
    state = serializers.ChoiceField(payslip_mail.STATES, required=False)


@extend_schema(request=UnpublishIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_unpublish(request, id):
    # POST /payroll/runs/:id/unpublish {reason}: employees no longer see the run's payslips.
    cid, run = _run(request, id)
    b = plain(validate(UnpublishIn, _body(request)))
    return Response({'unpublished': payslip_mail.unpublish(cid, run['id'], request.user.id, b['reason'])})


@extend_schema(methods=['POST'], request=EmailIn, responses=dict)
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_payslips_email(request, id):
    # GET: the payslips with their e-mail state (Sent, Not sent, Failed), filtered. POST {employeeIds} or {all: true}:
    # HR's Send; nothing is e-mailed otherwise.
    cid, run = _run(request, id)
    if request.method == 'GET':
        return Response(payslip_mail.mail_list(cid, run, plain(validate(MailQueryIn, _query(request)))))
    b = plain(validate(EmailIn, _body(request)))
    if not b.get('all') and not b.get('employeeIds'):
        raise BadRequestError('choose the employees, or all')
    ids = None if b.get('all') else [str(e) for e in b['employeeIds']]
    return Response(payslip_mail.send(cid, run, request.user.id, ids))


@extend_schema(responses={(200, 'text/html'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def run_payslips_file(request, id):
    # GET /payroll/runs/:id/payslips.html?branchId=&orgUnitId=&jobLevel=: every payslip of the filter, one per page.
    cid, run = _run(request, id)
    name, html = payslip_mail.bulk_html(request.user, cid, run, plain(validate(ReviewQueryIn, _query(request))))
    res = HttpResponse(html, content_type='text/html; charset=utf-8')
    res['Content-Disposition'] = f'attachment; filename="{name}.html"'
    return res


@extend_schema(request=addon.AddOnPatchIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def run_add_on(request, id):
    # PATCH /payroll/runs/:id/add-on {name?, notes?, showOnPayslip?, taxRecovery?}: an add-on's settings before lock (PP-15).
    return Response(addon.update(request.user, id, _body(request)))
