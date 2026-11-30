"""The TS /api/v1/reports routes (reports/routes.ts and catalog.ts) for the React app and Bearer-token clients: the
attendance reports, the People record reports and the ad-hoc report builder with saved reports. JSON `{columns, rows}`
by default, `?format=csv` for Excel. Every route needs HR or a manager (as the TS router did); the services narrow it
further (HR-only reports, the builder) and scope everything to the ACTIVE company."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import HasRole, SameOriginAuthentication
from empora.core.validation import validate

from . import service
from .csv import attendance_csv, send_table
from .people import REPEATABLE, people_filter_options, people_report, remind

FORMAT = OpenApiParameter('format', str, enum=['json', 'csv'], required=False)


class FormatIn(serializers.Serializer):
    format = serializers.ChoiceField(('json', 'csv'), required=False)


def _wants_csv(request) -> bool:
    return validate(FormatIn, {k: v for k, v in request.query_params.items() if k == 'format'}).get('format') == 'csv'


def _table(out):
    """A Table as JSON ({columns, rows}), or an HttpResponse (CSV) as is."""
    return Response(out.to_dict()) if hasattr(out, 'to_dict') else out


class _Api(APIView):
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [HasRole('hr', 'manager')]


class AttendanceReportView(_Api):
    @extend_schema(operation_id='reports_attendance', parameters=[FORMAT], responses=OpenApiTypes.OBJECT,
                   summary='daily, register, ot, late-early, leave-balances, headcount, exceptions-summary, devices, punch-audit, '
                           'attendance-matrix, attendance-periodic, attendance-deduction; '
                           'branchId and orgUnitId (with the units below it) narrow the people-based ones')
    def get(self, request, name):
        q = request.query_params.dict()
        t = service.attendance_report(request.user, name, q)
        if q.get('format') == 'csv':
            return attendance_csv(t)
        return Response(t.to_dict())


class PeopleReportView(_Api):
    @extend_schema(operation_id='reports_people', parameters=[FORMAT], responses=OpenApiTypes.OBJECT, summary='People record reports')
    def get(self, request, name):
        q = {**request.query_params.dict(), **{k: request.query_params.getlist(k) for k in REPEATABLE if k in request.query_params}}
        return _table(send_table(q.get('format'), people_report(request.user, name, q)))


class _BuilderApi(_Api):
    # The report builder: HR, and payroll admins for the datasets that name them (Pay master, RP-1). Managers pass here
    # and are refused by the service, as before.
    permission_classes = [HasRole('hr', 'manager', 'payroll_admin')]


class PeopleRemindView(_Api):
    @extend_schema(operation_id='reports_people_remind', request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
                   summary='Remind people of what is missing from their record or documents (HR; in the app, once in 20 hours)')
    def post(self, request):
        return Response(remind(request.user, request.data))


class DatasetsView(_BuilderApi):
    @extend_schema(operation_id='reports_adhoc_datasets', responses=OpenApiTypes.OBJECT, summary='Report builder datasets (HR)')
    def get(self, request):
        return Response(service.builder_datasets(request.user))


class OptionsView(_BuilderApi):
    @extend_schema(operation_id='reports_adhoc_options', responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter('dataset', str), OpenApiParameter('column', str)],
                   summary="A builder column's pick list (HR): at most 500 values of the active company")
    def get(self, request):
        return Response(service.builder_options(request.user, request.query_params.dict()))


class PeopleOptionsView(_Api):
    @extend_schema(operation_id='reports_people_options', responses=OpenApiTypes.OBJECT,
                   summary='The Level, Job title, Unit and Job status choices of the People reports')
    def get(self, request):
        return Response(people_filter_options(request.user))


class AdhocRunView(_BuilderApi):
    @extend_schema(operation_id='reports_adhoc_run', parameters=[FORMAT], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
                   summary='Run a report definition (HR): a preview of 100 rows, or CSV')
    def post(self, request):
        out = service.run_adhoc(request.user, request.data, csv=_wants_csv(request))
        return out if not isinstance(out, dict) else Response(out)


class SavedReportsView(_BuilderApi):
    @extend_schema(operation_id='reports_saved_list', responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({'reports': service.list_saved(request.user)})

    @extend_schema(operation_id='reports_saved_create', request=service.SavedReportIn, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        return Response({'report': service.create_saved(request.user, request.data)}, status=status.HTTP_201_CREATED)


class SavedReportView(_BuilderApi):
    @extend_schema(operation_id='reports_saved_update', request=service.SavedReportIn, responses=OpenApiTypes.OBJECT)
    def put(self, request, id):
        return Response({'report': service.update_saved(request.user, id, request.data)})

    @extend_schema(operation_id='reports_saved_delete', responses=OpenApiTypes.OBJECT)
    def delete(self, request, id):
        service.delete_saved(request.user, id)
        return Response({'ok': True})


class SavedReportRunView(_BuilderApi):
    @extend_schema(operation_id='reports_saved_run', parameters=[FORMAT], responses=OpenApiTypes.OBJECT)
    def get(self, request, id):
        out = service.run_saved(request.user, id, csv=_wants_csv(request))
        return out if not isinstance(out, dict) else Response(out)
