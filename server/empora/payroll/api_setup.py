"""Payroll setup endpoints from the Rigo parity plan (docs/rigo-parity/08-payroll-setup.md): the children education
allowance rule (PS-24) and the defined pay matrix (PS-25); and project pay distribution (PR-26,
docs/rigo-parity/09-payroll-reports.md)."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import child_education, pay_matrix, project_pay
from .api import AUTH, JSON, PAYROLL, _body, _query, report_response


@extend_schema(request=child_education.RuleIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def child_education_rule(request):
    if request.method == 'PUT':
        return Response(child_education.put_rule(request.user, _body(request)))
    return Response(child_education.get_rule(request.user))


@extend_schema(parameters=[child_education.EligibleQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def child_education_eligible(request):
    return Response(child_education.eligible(request.user, _query(request)))


@extend_schema(methods=['GET'], parameters=[pay_matrix.MatrixQueryIn], responses=dict)
@extend_schema(methods=['PUT'], request=pay_matrix.VersionIn, responses=dict)
@extend_schema(methods=['DELETE'], parameters=[pay_matrix.VersionRefIn], responses=dict)
@api_view(['GET', 'PUT', 'DELETE'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def pay_matrix_root(request):
    if request.method == 'PUT':
        return Response(pay_matrix.put_version(request.user, _body(request)))
    if request.method == 'DELETE':
        return Response(pay_matrix.delete_version(request.user, _query(request)))
    return Response(pay_matrix.matrix(request.user, _query(request)))


@extend_schema(methods=['GET'], parameters=[project_pay.AllocationQueryIn], responses=dict)
@extend_schema(methods=['PUT'], request=project_pay.AllocationIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
@parser_classes(JSON)
def project_allocations(request):
    if request.method == 'PUT':
        return Response(project_pay.set_allocation(request.user, _body(request)))
    return Response(project_pay.allocations(request.user, _query(request)))


@extend_schema(parameters=[project_pay.ReportQueryIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes(PAYROLL)
def project_pay_report(request):
    return report_response(project_pay.report(request.user, _query(request)))
