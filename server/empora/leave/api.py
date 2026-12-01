"""
Leave JSON API for Bearer-token clients (the TS routes under /api/v1/leave, same paths and shapes; docs/api.md). DRF
views with the project defaults (empora.core.api): EmporaAuthentication, IsSignedIn, the TS error shape and
JsonRenderer. Rules, scoping and validation stay in services.py; a balance shortfall answers {error, suggestion}.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import HasModule, HasRole, IsSignedIn
from empora.core.errors import BadRequestError
from empora.core.api import exception_handler as default_handler
from empora.core.errors import BadRequestError
from empora.core.validation import parse_uuid, plain, validate
from empora.files.store import stored_file_response

from . import balance_grid, encashment_lines, month_end, sandwich_exceptions, services
from .serializers import (
    AdjustIn, AssignIn, BalanceGridQueryIn, BalanceYearQueryIn, BalancesQueryIn, CancelIn, EditIn, EncashmentCancelIn,
    EncashmentQueryIn, LedgerQueryIn, MonthEndQueryIn, MonthEndSetIn, OrderIn, PreviewQueryIn, RequestIn, SandwichExceptionIn,
    SandwichExceptionQueryIn, TeamCalendarQueryIn, TypeIn,
    YearEndApplyIn, YearEndQueryIn,
)


def exception_handler(exc, context):
    """The project handler, plus the suggestion of a leave shortfall."""
    resp = default_handler(exc, context)
    if resp is not None and isinstance(exc, services.LeaveSuggestionError):
        resp.data['suggestion'] = exc.suggestion
    return resp


def _query(request) -> dict:
    return request.query_params.dict()


class LeaveApiView(APIView):
    permission_classes = [IsSignedIn]

    def get_exception_handler(self):
        return exception_handler


class TypesView(LeaveApiView):
    """GET /leave/types (everyone in the company); POST creates one (attendance area)."""

    def get_permissions(self):
        if self.request.method == 'POST':
            return [HasModule('attendance')()]
        return super().get_permissions()

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({'types': services.list_types(request.user, request.query_params.get('include'))})

    @extend_schema(request=TypeIn, responses={201: dict})
    def post(self, request):
        return Response({'id': services.create_type(request.user, request.data)}, status=status.HTTP_201_CREATED)


class EligibleTypesView(LeaveApiView):
    """GET /leave/eligible-types?employeeId=&on=: the leave types the person can be given (apply and assign forms)."""

    @extend_schema(responses=dict)
    def get(self, request):
        q = request.query_params
        return Response({'types': services.eligible_types(request.user, q.get('employeeId'), q.get('on'))})


class TypeView(LeaveApiView):
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=TypeIn, responses=dict)
    def patch(self, request, id):
        services.update_type(request.user, parse_uuid(id), request.data)
        return Response({'ok': True})


class TypesOrderView(LeaveApiView):
    permission_classes = [HasRole('hr')]

    @extend_schema(request=OrderIn, responses=dict)
    def post(self, request):
        b = plain(validate(OrderIn, request.data))
        services.reorder_types(request.user, b['ids'])
        return Response({'ok': True})


class BalancesView(LeaveApiView):
    @extend_schema(parameters=[BalancesQueryIn], responses=dict)
    def get(self, request):
        q = plain(validate(BalancesQueryIn, _query(request)))
        return Response(services.get_balances(request.user, q.get('employeeId'), q.get('asOf')))


class BalanceGridView(LeaveApiView):
    """GET /leave/balances/grid: employees by leave type (HR; branchId, orgUnitId, asOf; format=csv), LV-12."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(parameters=[BalanceGridQueryIn], responses=dict)
    def get(self, request):
        from empora.reports.csv import table_response
        q = plain(validate(BalanceGridQueryIn, _query(request)))
        table = balance_grid.grid(request.user, q)
        if q.get('format') == 'csv':
            return table_response(table)
        return Response(table.to_dict())


class BalanceYearView(LeaveApiView):
    """GET /leave/balances/year: one employee's balance per type for a leave year (LV-12)."""

    @extend_schema(parameters=[BalanceYearQueryIn], responses=dict)
    def get(self, request):
        q = plain(validate(BalanceYearQueryIn, _query(request)))
        return Response(balance_grid.year_summary(request.user, q.get('employeeId') or request.user.employee_id, q.get('leaveYear')))


class PreviewView(LeaveApiView):
    @extend_schema(parameters=[PreviewQueryIn], responses=dict)
    def get(self, request):
        return Response(services.preview(request.user, _query(request)))


class RequestsView(LeaveApiView):
    @extend_schema(responses=dict)
    def get(self, request):
        q = _query(request)
        if q.get('format') == 'csv':
            return services.requests_csv(request.user, q)
        if q.get('page') or q.get('stage') or q.get('sort'):
            return Response(services.request_page(request.user, q))
        return Response({'requests': services.list_requests(request.user, q)})

    @extend_schema(request=RequestIn, responses={201: dict})
    def post(self, request):
        return Response(services.create_request(request.user, request.data), status=status.HTTP_201_CREATED)


class AssignView(LeaveApiView):
    """POST /leave/requests/assign: HR assigns leave, approved at once (approveNow) or sent through the chain (LV-9)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=AssignIn, responses={201: dict})
    def post(self, request):
        return Response(services.assign_leave(request.user, request.data), status=status.HTTP_201_CREATED)


class EditView(LeaveApiView):
    """POST /leave/requests/<id>/edit: HR edits an approved request (cancel and replace, LV-10)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=EditIn, responses={201: dict})
    def post(self, request, id):
        return Response(services.edit_request(request.user, parse_uuid(id), request.data), status=status.HTTP_201_CREATED)


class CancelView(LeaveApiView):
    @extend_schema(request=CancelIn, responses=dict)
    def post(self, request, id):
        services.cancel_request(request.user, parse_uuid(id), request.data or {})
        return Response({'ok': True})


class AttachmentView(LeaveApiView):
    """/api/v1/leave/requests/<id>/attachment: the request's certificate file (employee, manager, HR, approvers)."""

    @extend_schema(responses={(200, 'application/octet-stream'): bytes})
    def get(self, request, id):
        return stored_file_response(services.request_attachment(request.user, parse_uuid(id)),
                                    download=request.query_params.get('download') == '1')


class AccrualRunView(LeaveApiView):
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        return Response(services.run_accrual(request.user))


class YearEndView(LeaveApiView):
    """/api/v1/leave/year-end: GET the dry run of closing the leave year, POST to apply it (attendance area)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(parameters=[YearEndQueryIn], responses=dict)
    def get(self, request):
        return Response(services.year_end_preview(request.user, _query(request)))

    @extend_schema(request=YearEndApplyIn, responses=dict)
    def post(self, request):
        return Response(services.year_end_apply(request.user, request.data or {}))


class AdjustView(LeaveApiView):
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=AdjustIn, responses={201: dict, 202: dict})
    def post(self, request):
        r = services.adjust(request.user, request.data)
        # 202 while the entry waits for another HR user (four-eyes on, CH-23).
        return Response(r, status=status.HTTP_202_ACCEPTED if r.get('pending') else status.HTTP_201_CREATED)


class LedgerView(LeaveApiView):
    @extend_schema(parameters=[LedgerQueryIn], responses=dict)
    def get(self, request):
        q = plain(validate(LedgerQueryIn, _query(request)))
        if q.get('page') or q.get('leaveYear') or q.get('pageSize'):
            # With a running balance, a leave year and pages (LV-12); without them the old list of at most 500 lines.
            eid = q.get('employeeId') or request.user.employee_id
            if not eid:
                raise BadRequestError('employeeId required')
            return Response(balance_grid.log_page(request.user, eid, q.get('leaveTypeId'), q.get('leaveYear'),
                                                  q.get('page') or 1, q.get('pageSize') or 100))
        return Response({'ledger': services.ledger(request.user, q.get('employeeId'), q.get('leaveTypeId'))})


class SandwichExceptionsView(LeaveApiView):
    """/api/v1/leave/sandwich-exceptions (LV-1): GET the list, POST one (attendance area)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(parameters=[SandwichExceptionQueryIn], responses=dict)
    def get(self, request):
        return Response(sandwich_exceptions.list_exceptions(request.user, _query(request)))

    @extend_schema(request=SandwichExceptionIn, responses={201: dict})
    def post(self, request):
        return Response(sandwich_exceptions.create_exception(request.user, request.data), status=status.HTTP_201_CREATED)


class SandwichExceptionView(LeaveApiView):
    permission_classes = [HasModule('attendance')]

    @extend_schema(responses=dict)
    def delete(self, request, id):
        sandwich_exceptions.delete_exception(request.user, parse_uuid(id))
        return Response({'ok': True})


class EncashmentsView(LeaveApiView):
    """/api/v1/leave/encashments (LV-3): the year-end encashment lines (attendance area)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(parameters=[EncashmentQueryIn], responses=dict)
    def get(self, request):
        return Response(encashment_lines.list_lines(request.user, _query(request)))


class EncashmentCancelView(LeaveApiView):
    permission_classes = [HasModule('attendance')]

    @extend_schema(request=EncashmentCancelIn, responses=dict)
    def post(self, request, id):
        return Response(encashment_lines.cancel_line(request.user, parse_uuid(id), request.data))


class MonthEndView(LeaveApiView):
    """/api/v1/leave/adjustments (LV-6): GET the month-end grid (or ?format=csv), POST new closing balances."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(parameters=[MonthEndQueryIn], responses=dict)
    def get(self, request):
        r = month_end.month_end_grid(request.user, _query(request))
        if r['format'] == 'csv':
            from empora.reports.csv import csv_response
            return csv_response(r['filename'], r['columns'], r['rows'])
        return Response(r)

    @extend_schema(request=MonthEndSetIn, responses=dict)
    def post(self, request):
        return Response(month_end.set_closing_balances(request.user, request.data))


class BalanceImportView(LeaveApiView):
    """POST /api/v1/leave/adjustments/import (multipart: file, dryRun, reason): balances as of a date from a file."""
    permission_classes = [HasModule('attendance')]
    parser_classes = [MultiPartParser]

    @extend_schema(request={'multipart/form-data': dict}, responses=dict)
    def post(self, request):
        f = request.FILES.get('file')
        if f is None:
            raise BadRequestError('attach the .xlsx or .csv file as "file"')
        dry = str(request.data.get('dryRun') or request.query_params.get('dryRun') or '').lower() in ('1', 'true', 'yes')
        return Response(month_end.import_balances(request.user, f.name, f.read(), dry_run=dry,
                                                  default_reason=str(request.data.get('reason') or '')))


class TeamCalendarView(LeaveApiView):
    @extend_schema(parameters=[TeamCalendarQueryIn], responses=dict)
    def get(self, request):
        q = _query(request)
        return Response({'days': services.team_calendar(request.user, q.get('from'), q.get('to'))})
