"""The TS /api/v1/attendance routes (apps/api/src/modules/attendance/routes.ts) as DRF views for the React app and
Bearer-token clients. The rules (roles, manager scope, the ACTIVE company) are the functions in api.py, which the
pages call too; cookie requests are checked by Origin like the TS API."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import SameOriginAuthentication

from . import api, check, overnight


class _Api(APIView):
    authentication_classes = [SameOriginAuthentication]


class RecomputeView(_Api):
    @extend_schema(operation_id='attendance_recompute', request=api.RecomputeIn, responses=OpenApiTypes.OBJECT,
                   summary='Recompute one day now')
    def post(self, request):
        return Response(api.recompute(request.user, request.data))


class RecomputeRangeView(_Api):
    @extend_schema(operation_id='attendance_recompute_range', request=api.RecomputeRangeIn, responses=OpenApiTypes.OBJECT,
                   summary='Recompute a range (small ranges at once, larger ones in the worker)')
    def post(self, request):
        return Response(api.recompute_range(request.user, request.data))


class RecomputeDaysView(_Api):
    @extend_schema(operation_id='attendance_recompute_days', request=api.RecomputeDaysIn, responses=OpenApiTypes.OBJECT,
                   summary='Recompute chosen days in one request (small batches at once, larger ones in the worker)')
    def post(self, request):
        return Response(api.recompute_days(request.user, request.data))


class DaysView(_Api):
    """One employee's days with RigoHR's counts and type filter (Employee Attendance Check), or its CSV."""
    @extend_schema(operation_id='attendance_days', parameters=[check.DaysQueryIn], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        q = request.query_params.dict()
        if q.get('format') == 'csv':
            return check.check_csv(request.user, q)
        return Response(check.check(request.user, q))


class PunchesView(_Api):
    @extend_schema(operation_id='attendance_punches', parameters=[api.EmployeeRangeIn], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({'punches': api.punches(request.user, request.query_params.dict())})


class PunchVoidView(_Api):
    @extend_schema(operation_id='attendance_punch_void', request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
                   summary='Remove a wrong punch (RigoHR Delete attendance), with a reason')
    def post(self, request, punch_id):
        from .void import void_punch
        status, body = void_punch(request.user, punch_id, request.data)
        return Response(body, status=status)


class ExceptionsView(_Api):
    @extend_schema(operation_id='attendance_exceptions', parameters=[api.ExceptionsIn], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(api.exceptions(request.user, request.query_params.dict()))


class TodayView(_Api):
    @extend_schema(operation_id='attendance_today', parameters=[api.TodayIn], responses=OpenApiTypes.OBJECT, summary='Team Today')
    def get(self, request):
        return Response(api.today(request.user, request.query_params.dict()))


# ---------------------------------------------------------------- remote work and flexi settlement (AT-22)

def _obj(operation_id, summary):
    return extend_schema(operation_id=operation_id, request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT, summary=summary)


class RemoteCategoriesView(_Api):
    @_obj('attendance_remote_categories', 'Remote and hybrid categories (RigoHR Remote work settings)')
    def get(self, request):
        from .remote import categories
        return Response(categories(request.user))

    @_obj('attendance_remote_category_create', 'Add a remote category')
    def post(self, request):
        from .remote import create_category
        return Response(create_category(request.user, request.data), status=201)


class RemoteCategoryView(_Api):
    @_obj('attendance_remote_category_update', 'Change a remote category')
    def patch(self, request, category_id):
        from .remote import update_category
        return Response(update_category(request.user, category_id, request.data))

    @_obj('attendance_remote_category_delete', 'Remove an unused remote category')
    def delete(self, request, category_id):
        from .remote import delete_category
        return Response(delete_category(request.user, category_id))


class RemoteAssignmentsView(_Api):
    @_obj('attendance_remote_assignments', 'Who is in which remote category, with history (RigoHR Remote employees)')
    def get(self, request):
        from .remote import assignments
        return Response(assignments(request.user, request.query_params.dict()))

    @_obj('attendance_remote_assign', 'Put people in a remote category from a date')
    def post(self, request):
        from .remote import assign
        return Response(assign(request.user, request.data), status=201)


class RemoteAssignmentView(_Api):
    @_obj('attendance_remote_unassign', 'End a remote category assignment (or remove one that has not started)')
    def delete(self, request, assignment_id):
        from .remote import remove_assignment
        return Response(remove_assignment(request.user, assignment_id))


class RemoteRequestsView(_Api):
    @_obj('attendance_remote_requests', 'Work-from-home requests with category and the over-the-limit flag')
    def get(self, request):
        from .remote import requests
        return Response(requests(request.user, request.query_params.dict()))


class RemoteMeView(_Api):
    @_obj('attendance_remote_me', "A person's remote category on a day and the requests used against its limits")
    def get(self, request):
        from .remote import me
        return Response(me(request.user, request.query_params.dict()))


class FlexiSettlementView(_Api):
    @_obj('attendance_flexi_settlement', 'Calculate the flexi settlement of a BS month')
    def get(self, request):
        from .flexi import calculate
        return Response(calculate(request.user, request.query_params.dict()))

    @_obj('attendance_flexi_settlement_post', 'Post the flexi settlement of a BS month (once per person)')
    def post(self, request):
        from .flexi import post
        return Response(post(request.user, request.data), status=201)


class FlexiSettlementHistoryView(_Api):
    @_obj('attendance_flexi_settlement_history', 'Posted and reversed flexi settlements of a BS month')
    def get(self, request):
        from .flexi import history
        return Response(history(request.user, request.query_params.dict()))


class FlexiSettlementReverseView(_Api):
    @_obj('attendance_flexi_settlement_reverse', 'Reverse a posted flexi settlement, with a reason')
    def post(self, request, settlement_id):
        from .flexi import reverse
        return Response(reverse(request.user, settlement_id, request.data))


class OvernightView(_Api):
    """RigoHR's Overnight Attendance Check: the punches of the day before, the day and the day after."""
    @extend_schema(operation_id='attendance_overnight', parameters=[overnight.OvernightIn], responses=OpenApiTypes.OBJECT,
                   summary='Overnight attendance check')
    def get(self, request):
        return Response(overnight.check(request.user, request.query_params.dict()))


class MovePunchView(_Api):
    @extend_schema(operation_id='attendance_punch_move', request=overnight.MoveIn, responses=OpenApiTypes.OBJECT,
                   summary='Assign a punch to its day or the day before, as a check-in or a check-out')
    def post(self, request, punch_id):
        return Response(overnight.move(request.user, punch_id, request.data))


class WeeklyOffCompanyView(_Api):
    @_obj('attendance_weekly_off_company', "The company's weekly off rule and its history")
    def get(self, request):
        from .weekly_off_setup import company_rules
        return Response(company_rules(request.user))

    @_obj('attendance_weekly_off_company_set', "Set the company's weekly off from a date")
    def post(self, request):
        from .weekly_off_setup import set_company_rule
        return Response(set_company_rule(request.user, request.data), status=201)


class WeeklyOffCompanyRuleView(_Api):
    @_obj('attendance_weekly_off_company_delete', 'Remove a company weekly off rule that has not started')
    def delete(self, request, rule_id):
        from .weekly_off_setup import delete_company_rule
        return Response(delete_company_rule(request.user, rule_id))


class WeeklyOffEmployeesView(_Api):
    @_obj('attendance_weekly_off_employees', 'People with their own weekly off, or its CSV (format=csv)')
    def get(self, request):
        from django.http import HttpResponse

        from .weekly_off_setup import employee_rules, employee_rules_csv
        q = request.query_params.dict()
        if q.get('format') == 'csv':
            name, text = employee_rules_csv(request.user, q)
            res = HttpResponse('\ufeff' + text, content_type='text/csv; charset=utf-8')
            res['Content-Disposition'] = f'attachment; filename="{name}"'
            return res
        return Response(employee_rules(request.user, q))

    @_obj('attendance_weekly_off_employee_set', "Change one person's weekly off from a date")
    def post(self, request):
        from .weekly_off_setup import set_employee_rule
        return Response(set_employee_rule(request.user, request.data), status=201)


class WeeklyOffEmployeeRuleView(_Api):
    @_obj('attendance_weekly_off_employee_delete', "Remove one of a person's weekly off rules")
    def delete(self, request, rule_id):
        from .weekly_off_setup import delete_employee_rule
        return Response(delete_employee_rule(request.user, rule_id))


class WeeklyOffEmployeesImportView(_Api):
    @_obj('attendance_weekly_off_employees_import', 'Import weekly off rules for many people')
    def post(self, request):
        from .weekly_off_setup import import_employee_rules
        return Response(import_employee_rules(request.user, request.data))
