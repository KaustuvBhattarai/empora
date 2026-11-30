"""
Payroll endpoints for the records Rigo keeps beside the salary structure (docs/rigo-parity/07-payroll-processing.md):
Additional SSF (PP-3) for HR, the employee's own Additional SSF requests, an employee's Accounts & Tax (PS-13), and
children's education fees (PP-4) for HR and the employee. Rules live in the domain modules.
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from empora.core.audit import audit
from empora.core.auth import company_id_of
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee
from empora.reports.csv import csv_response

from . import education_fee, pay_profile, ssf_additional
from .api import AUTH, JSON, PAYROLL, SIGNED_IN, _body, _created, _query


class _Month(serializers.Serializer):
    fromBsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    fromBsMonth = serializers.IntegerField(min_value=1, max_value=12)


class SsfAdditionalIn(_Month):
    employeeId = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)


class SsfAdditionalPatchIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)


class SsfRequestIn(_Month):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)


class SsfListQueryIn(serializers.Serializer):
    has = serializers.ChoiceField(('yes', 'no'), required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)


def _employee_in_company(cid: str, employee_id: str) -> None:
    if not Employee.objects.for_company(cid).filter(pk=employee_id).exists():
        raise NotFoundError('employee not found')


@extend_schema(methods=['POST'], request=SsfAdditionalIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict, operation_id='api_v1_payroll_ssf_additional_list')
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def ssf_additional_root(request):
    # Rigo's Additional SSF list: SSF contributors with Basic, SSF (11%), additional amount, total and state.
    cid = company_id_of(request.user)
    if request.method == 'GET':
        q = plain(validate(SsfListQueryIn, _query(request)))
        return Response({'rows': ssf_additional.listing(cid, has=q.get('has'), branch_id=q.get('branchId'),
                                                         org_unit_id=q.get('orgUnitId'))})
    b = plain(validate(SsfAdditionalIn, _body(request)))
    _employee_in_company(cid, b['employeeId'])
    if Employee.objects.for_company(cid).filter(pk=b['employeeId']).values_list('regime', flat=True).first() != Employee.Regime.SSF:
        raise BadRequestError('additional SSF is for SSF contributors only')
    with transaction.atomic():
        rid = ssf_additional.set_amount(cid, b['employeeId'], b['amount'], b['fromBsYear'], b['fromBsMonth'],
                                        actor_id=request.user.id, note=b.get('note') or None)
    return _created({'id': rid})


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def ssf_additional_csv(request):
    # Rigo's Export: the list (with its filters) as a CSV, which is also the import template.
    cid = company_id_of(request.user)
    q = plain(validate(SsfListQueryIn, _query(request)))
    rows = ssf_additional.listing(cid, has=q.get('has'), branch_id=q.get('branchId'), org_unit_id=q.get('orgUnitId'))
    return csv_response('additional-ssf', ssf_additional.CSV_COLUMNS, ssf_additional.csv_rows(rows))


@extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def ssf_additional_import(request):
    # Rigo's Import: CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}.
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        text = request.body.decode('utf-8', errors='replace')
    else:
        b = _body(request)
        text = b.get('csv') if isinstance(b, dict) else None
        text = text if isinstance(text, str) else None
    return Response(ssf_additional.import_csv(company_id_of(request.user), text, request.user.id))


@extend_schema(methods=['PATCH'], request=SsfAdditionalPatchIn, responses=dict)
@extend_schema(methods=['DELETE'], request=_Month, responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def ssf_additional_item(request, id):
    # PATCH changes the amount or note; DELETE stops it from a month (?fromBsYear=&fromBsMonth=, default this month).
    cid = company_id_of(request.user)
    rid = str(parse_uuid(id))
    with transaction.atomic():
        if request.method == 'PATCH':
            b = plain(validate(SsfAdditionalPatchIn, _body(request)))
            ssf_additional.update_row(cid, rid, amount=b.get('amount'), note=b.get('note'), actor_id=request.user.id)
        else:
            q = _query(request)
            y, m = ssf_additional.current_month()
            if q.get('fromBsYear') or q.get('fromBsMonth'):
                mo = plain(validate(_Month, q))
                y, m = mo['fromBsYear'], mo['fromBsMonth']
            ssf_additional.stop_row(cid, rid, y, m, request.user.id)
    return Response({'ok': True})


@extend_schema(methods=['POST'], request=SsfRequestIn, responses={201: dict})
@extend_schema(methods=['GET'], responses=dict, operation_id='api_v1_me_ssf_requests_list')
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_ssf_requests(request):
    # The employee's own additional SSF: this month's amount, and requests to start, change or stop it.
    user = request.user
    if not user.employee_id:
        raise BadRequestError('this account is not linked to an employee')
    cid = company_id_of(user)
    if request.method == 'GET':
        return Response(ssf_additional.my_requests(cid, user.employee_id))
    b = plain(validate(SsfRequestIn, _body(request)))
    out = ssf_additional.submit(cid, user.employee_id, user.id, b['amount'], b['fromBsYear'], b['fromBsMonth'], b.get('note') or None)
    audit('submit', 'ssf_additional_request', actor_id=user.id, row_id=out['id'], after={'amount': out['amount']})
    return _created(out)


@extend_schema(methods=['PUT'], request=pay_profile.AccountsTaxIn, responses=dict)
@extend_schema(methods=['GET'], responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def accounts_tax(request, id):
    # Rigo's Accounts & Tax for one employee (PS-13): every field Rigo shows, blank flags kept blank.
    cid = company_id_of(request.user)
    eid = str(parse_uuid(id))
    if request.method == 'GET':
        return Response(pay_profile.get(cid, eid))
    return Response(pay_profile.save(request.user, cid, eid, _body(request)))


# ---------------------------------------------------------------- children's education fees (PP-4)

class _FeePaymentIn(serializers.Serializer):
    paidOn = serializers.DateField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0.01'))


class EducationFeeIn(serializers.Serializer):
    familyId = serializers.UUIDField()
    fiscalYearStart = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    payments = _FeePaymentIn(many=True, allow_empty=False)
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, allow_null=True)
    proofFileIds = serializers.ListField(child=serializers.UUIDField(), max_length=10, allow_empty=False)


class EducationFeeAssignIn(EducationFeeIn):
    employeeId = serializers.UUIDField()


class EducationFeePatchIn(serializers.Serializer):
    payments = _FeePaymentIn(many=True, allow_empty=False, required=False)
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, allow_null=True)


class EducationFeeQueryIn(serializers.Serializer):
    fy = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    state = serializers.CharField(max_length=20, required=False, allow_blank=True)
    employeeId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)


@extend_schema(methods=['POST'], request=EducationFeeAssignIn, responses={201: dict})
@extend_schema(methods=['GET'], parameters=[EducationFeeQueryIn], responses=dict)
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def education_fees_root(request):
    # Rigo's Children Education Fee: the year's entries (GET), and HR's entry for an employee, Assigned (POST).
    cid = company_id_of(request.user)
    if request.method == 'GET':
        q = plain(validate(EducationFeeQueryIn, _query(request)))
        return Response({'rows': education_fee.listing(cid, fy=q.get('fy'), state=q.get('state') or None, employee_id=q.get('employeeId'),
                                                       branch_id=q.get('branchId'), org_unit_id=q.get('orgUnitId'))})
    b = plain(validate(EducationFeeAssignIn, _body(request)))
    return _created(education_fee.assign(cid, request.user.id, b))


@extend_schema(methods=['PATCH'], request=EducationFeePatchIn, responses=dict)
@extend_schema(methods=['DELETE'], responses=dict)
@api_view(['PATCH', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def education_fee_item(request, id):
    cid = company_id_of(request.user)
    eid = str(parse_uuid(id))
    if request.method == 'DELETE':
        return Response(education_fee.cancel(cid, eid, request.user.id))
    b = plain(validate(EducationFeePatchIn, _body(request)))
    return Response(education_fee.update(cid, eid, request.user.id, b))


@extend_schema(parameters=[EducationFeeQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def education_fees_summary(request):
    # Rigo's Children Education Fee Summary: per employee, entries, paid and the eligible deduction.
    q = plain(validate(EducationFeeQueryIn, _query(request)))
    return Response(education_fee.summary_listing(company_id_of(request.user), q.get('fy')))


@extend_schema(parameters=[EducationFeeQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def education_fee_children(request):
    # The sons and daughters in an employee's family record (the only choices for an entry).
    q = plain(validate(EducationFeeQueryIn, _query(request)))
    if not q.get('employeeId'):
        raise BadRequestError('employeeId required')
    return Response({'children': education_fee.children(company_id_of(request.user), q['employeeId'])})


@extend_schema(methods=['POST'], request=EducationFeeIn, responses={201: dict})
@extend_schema(methods=['GET'], parameters=[EducationFeeQueryIn], responses=dict, operation_id='api_v1_me_education_fees_list')
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_education_fees(request):
    # The employee's own children education fees: the year's entries and children (GET), a new request (POST).
    user = request.user
    if not user.employee_id:
        raise BadRequestError('this account is not linked to an employee')
    cid = company_id_of(user)
    if request.method == 'GET':
        q = plain(validate(EducationFeeQueryIn, _query(request)))
        return Response(education_fee.mine(cid, user.employee_id, q.get('fy')))
    b = plain(validate(EducationFeeIn, _body(request)))
    return _created(education_fee.submit(cid, user.employee_id, user.id, b))


@extend_schema(responses=dict)
@api_view(['DELETE'])
@authentication_classes(AUTH)
@permission_classes(SIGNED_IN)
def my_education_fee_item(request, id):
    # Withdraw one's own request while it waits.
    user = request.user
    if not user.employee_id:
        raise BadRequestError('this account is not linked to an employee')
    return Response(education_fee.cancel(company_id_of(user), str(parse_uuid(id)), user.id, own_employee_id=user.employee_id))
