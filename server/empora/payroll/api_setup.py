"""Payroll setup endpoints from the Rigo parity plan (docs/rigo-parity/08-payroll-setup.md): the children education
allowance rule (PS-24)."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from . import child_education
from .api import AUTH, JSON, PAYROLL, _body, _query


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
