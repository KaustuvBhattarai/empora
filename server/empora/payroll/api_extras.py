"""
Payroll endpoints for the records Rigo keeps beside the salary structure (docs/rigo-parity/07-payroll-processing.md):
Additional SSF (PP-3) for HR, the employee's own Additional SSF requests, and an employee's Accounts & Tax (PS-13).
Rules live in the domain modules.
"""
from __future__ import annotations

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from empora.core.audit import audit
from empora.core.auth import company_id_of
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee

from . import pay_profile, ssf_additional
from .api import AUTH, PAYROLL, SIGNED_IN, _body, _created, _query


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
    return Response(pay_profile.save(cid, eid, _body(request), request.user.id))
