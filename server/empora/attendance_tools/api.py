"""JSON endpoints of the attendance tools under /api/v1/attendance-tools (the TS paths): DRF views with the project
defaults (IsSignedIn, the TS error shape) and SameOriginAuthentication (the React app's session cookie with an Origin
check, or a Bearer token). The pages call the same service functions."""
from __future__ import annotations

from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.response import Response

from empora.core.api import HasModule, SameOriginAuthentication
from empora.files.parsers import json_parser

from . import history_import, late_penalty, rules
from . import manual_month as manual_month_service
from . import serializers as s
from . import services

# The React app sends the session cookie with fetch() and an Origin check, never a CSRF token (as against the TS API).
AUTH = [SameOriginAuthentication]
UPLOAD_BODY_MAX = 2_000_000          # a CSV of up to 2,000 rows inside the JSON body


@extend_schema(request=s.ExtrasPolicyIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
def policy(request):
    if request.method == 'PUT':
        return Response(services.put_policy(request.user, request.data))
    return Response(services.get_policy(request.user))


@extend_schema(parameters=[s.MonthIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def penalties(request):
    return Response(services.penalties(request.user, request.query_params.dict()))


@extend_schema(parameters=[s.MonthPartialIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def penalties_me(request):
    return Response(services.my_penalties(request.user, request.query_params.dict()))


@extend_schema(request=s.ApplyPenaltiesIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def penalties_apply(request):
    return Response(services.apply(request.user, request.data))


@extend_schema(request=s.ReverseIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def penalty_reverse(request, id):
    return Response(services.reverse(request.user, id, request.data))


@extend_schema(parameters=[s.IssueRangeIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def issues(request):
    return Response(services.issues(request.user, request.query_params.dict()))


@extend_schema(parameters=[s.IssueMonthIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def issues_summary(request):
    return Response(services.issue_summary(request.user, request.query_params.dict()))


@extend_schema(request=s.EmployeeNudgeIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def nudge(request):
    return Response(services.nudge(request.user, request.data))


@extend_schema(request=s.NudgeAllIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def nudge_all(request):
    """Remind all: everyone with days to fix, or the approvers of waiting leave or time requests (PS-14)."""
    return Response(services.nudge_all(request.user, request.data))


def template_response() -> HttpResponse:
    res = HttpResponse('﻿' + services.UPLOAD_TEMPLATE, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = 'attachment; filename="attendance-upload-template.csv"'
    return res


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([HasModule('attendance')])
def upload_template(request):
    return template_response()


@extend_schema(request=s.AttendanceUploadIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def upload_check(request):
    return Response(services.upload_check(request.user, request.data))


@extend_schema(request=s.ImportIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def upload_import(request):
    # 202 when the upload passes the daily limits and waits for a second HR user (SEC-C-03).
    body = services.upload_import(request.user, request.data)
    return Response(body, status=202 if body.get('pending') else 201)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def change_requests(request):
    from .second_approval import change_requests as list_changes
    return Response(list_changes(request.user, request.query_params.dict()))


@extend_schema(request=None, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def change_request_cancel(request, id):
    from .second_approval import cancel
    return Response(cancel(request.user, id))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def uploads(request):
    return Response(services.uploads(request.user))


@extend_schema(parameters=[s.WhosOutIn], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def whos_out(request):
    return Response(services.whos_out_for(request.user, request.query_params.dict()))


# ---------------------------------------------------------------- late penalty calculation (AT-3)

@extend_schema(request=late_penalty.MonthIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
def penalties_calculate(request):
    return Response(late_penalty.calculate(request.user, request.data))


@extend_schema(request=late_penalty.EditLineIn, responses=dict)
@api_view(['PATCH'])
@authentication_classes(AUTH)
def penalty_line(request, id):
    return Response(late_penalty.edit_line(request.user, id, request.data))


@extend_schema(parameters=[late_penalty.ReportIn], responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
def penalties_export(request):
    name, text = late_penalty.export_csv(request.user, request.query_params.dict())
    res = HttpResponse('\ufeff' + text, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = f'attachment; filename="{name}"'
    return res


# ---------------------------------------------------------------- per-employee attendance rules (AT-10)

@extend_schema(parameters=[rules.RulesQuery], responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def rules_list(request):
    return Response(rules.list_rules(request.user, request.query_params.dict()))


@extend_schema(request=rules.RuleIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
def rule(request, employee_id):
    if request.method == 'PUT':
        return Response(rules.put_rule(request.user, employee_id, request.data))
    return Response(rules.get_rule(request.user, employee_id))


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([HasModule('attendance')])
def rules_template(request):
    res = HttpResponse('\ufeff' + rules.RULES_TEMPLATE, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = 'attachment; filename="attendance-rules-template.csv"'
    return res


@extend_schema(request=rules.RulesCsvIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def rules_check(request):
    return Response(rules.rules_check(request.user, request.data))


@extend_schema(request=rules.RulesImportIn, responses={200: dict, 202: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def rules_import(request):
    # 202 when the file passes the daily limits and waits for a second HR user (SEC-C-03).
    body = rules.rules_import(request.user, request.data)
    return Response(body, status=202 if body.get('pending') else 200)


# ---------------------------------------------------------------- manual attendance record (AT-21)

@extend_schema(parameters=[manual_month_service.MonthQuery], request=manual_month_service.RecordIn, responses=dict)
@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
def manual_month(request):
    if request.method == 'PUT':
        return Response(manual_month_service.save_record(request.user, request.data))
    return Response(manual_month_service.list_month(request.user, request.query_params.dict()))


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([HasModule('attendance')])
def manual_month_template(request):
    res = HttpResponse('\ufeff' + manual_month_service.MANUAL_TEMPLATE, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = 'attachment; filename="manual-attendance-template.csv"'
    return res


@extend_schema(request=manual_month_service.CsvIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def manual_month_check(request):
    return Response(manual_month_service.csv_check(request.user, request.data))


@extend_schema(request=manual_month_service.CsvIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(UPLOAD_BODY_MAX)])
def manual_month_import(request):
    return Response(manual_month_service.csv_import(request.user, request.data))


# ---------------------------------------------------------------- attendance history import (Rigo day codes)

HISTORY_BODY_MAX = 4_000_000


@extend_schema(responses={(200, 'text/csv'): str})
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([HasModule('attendance')])
def history_template(request):
    res = HttpResponse('\ufeff' + history_import.TEMPLATE, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = 'attachment; filename="attendance-history-template.csv"'
    return res


@extend_schema(request=history_import.CheckIn, responses=dict)
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(HISTORY_BODY_MAX)])
def history_check(request):
    return Response(history_import.history_check(request.user, request.data))


@extend_schema(request=history_import.ImportIn, responses={201: dict})
@api_view(['POST'])
@authentication_classes(AUTH)
@parser_classes([json_parser(HISTORY_BODY_MAX)])
def history_apply(request):
    return Response(history_import.history_import(request.user, request.data), status=201)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def history_batches(request):
    return Response(history_import.batches(request.user))
