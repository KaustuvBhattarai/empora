"""
People JSON API (the routes of apps/api/src/modules/people/routes.ts under /api/v1/people), used by the React app and
Bearer-token clients: directory, summary, org chart and structure for everyone; structure edits, policy, profile
edits, career events and change requests for HR; the employee's own change requests and photo. DRF views with the
project defaults (empora.core.api); every rule, role check and validation stays in service.py, so the pages and the
API answer the same way. Ids are parsed by the service (a malformed id is the TS 400 "Invalid UUID"); ids of another
company are not found.
"""
from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import SameOriginAuthentication
from empora.files.store import stored_file_response

from . import change_register
from . import events as events_mod
from . import job_descriptions as jd
from . import mass_events
from . import service as svc
from .record_reports import RecordReportQuery
from .serializers import (EventReasonIn, EventTypeIn, AvatarIn, BranchIn, ChangeHistoryQueryIn, ChangeIn, ChangeRequestsQueryIn, DesignationIn, DirectoryQuery,
                          EventsQueryIn, MyTeamQuery, PolicyIn, UnitIn)

OK = {'ok': True}
_REVEAL = OpenApiParameter('reveal', str, required=False, description="'1' shows encrypted numbers in full (HR, audited)")


def _created(data) -> Response:
    return Response(data, status=status.HTTP_201_CREATED)


class ApiView(APIView):
    """The session cookie with the TS Origin check (the React app sends no CSRF token) or a Bearer token."""
    authentication_classes = [SameOriginAuthentication]


# ---------------------------------------------------------------- everyone

class DirectoryView(ApiView):
    @extend_schema(operation_id='people_directory', parameters=[DirectoryQuery], responses=dict)
    def get(self, request):
        """Active people: ?search=&orgUnitId=&branchId=&joinedWithin=&limit=&offset=, with `total` (all that match)
        and `more` (another page follows)."""
        return Response(svc.directory_page(request.user, request.query_params.dict()))


class MyTeamView(ApiView):
    @extend_schema(operation_id='people_my_team', parameters=[MyTeamQuery], responses=dict)
    def get(self, request):
        """The people the signed-in manager manages: ?view=direct|branch|department&q=, with the count of each view
        and their own manager's card (CH-16)."""
        from .team import my_team
        return Response(my_team(request.user, request.query_params.dict()))


class ReportingView(ApiView):
    @extend_schema(operation_id='people_reporting', responses=dict)
    def get(self, request):
        """Managers and reporting (CH-7): ?tab=with|without|managers&q=&branchId=&orgUnitId=&managerId=, with the count
        of each tab. HR."""
        from .reporting import listing
        return Response(listing(request.user, request.query_params.dict()))


class ReportingBulkView(ApiView):
    @extend_schema(operation_id='people_reporting_bulk', request=dict, responses=dict)
    def post(self, request):
        """{employeeIds, managerId or null, effectiveDate, note}: 202 {pending, requestId} while it waits for a second
        HR user (maker-checker on), else 200 {applied}."""
        from .reporting import bulk
        code, body = bulk(request.user, request.data)
        return Response(body, status=code)


class ReportingReplaceView(ApiView):
    @extend_schema(operation_id='people_reporting_replace', request=dict, responses=dict)
    def post(self, request):
        """{fromManagerId, toManagerId, effectiveDate, note}: everyone reporting to one manager moves to another."""
        from .reporting import replace
        code, body = replace(request.user, request.data)
        return Response(body, status=code)


class ReportingUploadView(ApiView):
    @extend_schema(operation_id='people_reporting_upload', request=dict, responses=dict)
    def post(self, request):
        """{csv, check}: employee_code, manager_code, effective_from. A file with any problem writes nothing (400 with
        the rows); check=true only checks."""
        from .reporting import upload
        code, body = upload(request.user, request.data)
        return Response(body, status=code)


class SummaryView(ApiView):
    @extend_schema(operation_id='people_summary', responses=dict)
    def get(self, request):
        return Response(svc.summary(request.user))


class OrgChartView(ApiView):
    @extend_schema(operation_id='people_org_chart', responses=dict)
    def get(self, request):
        # ?rootId= gives one level around that person (the record's org-tree overlay, CH-5).
        if request.query_params.get('rootId'):
            return Response(svc.org_chart_around(request.user, request.query_params['rootId']))
        return Response({'nodes': svc.org_chart(request.user)})


class StructureView(ApiView):
    @extend_schema(operation_id='people_structure', responses=dict)
    def get(self, request):
        return Response(svc.structure(request.user))


# ---------------------------------------------------------------- events and reasons catalogue (AD-13)

class EventTypesView(ApiView):
    @extend_schema(operation_id='people_event_types', responses=dict)
    def get(self, request):
        from . import event_catalogue as cat
        return Response(cat.list_types(request.user))


class EventTypeView(ApiView):
    @extend_schema(operation_id='people_event_type_update', request=EventTypeIn, responses=dict)
    def put(self, request, kind):
        from . import event_catalogue as cat
        return Response({'type': cat.update_type(request.user, kind, request.data)})


class EventReasonsView(ApiView):
    @extend_schema(operation_id='people_event_reasons', responses=dict)
    def get(self, request):
        from . import event_catalogue as cat
        return Response(cat.list_reasons(request.user, request.query_params.dict()))

    @extend_schema(operation_id='people_event_reason_create', request=EventReasonIn, responses={201: dict})
    def post(self, request):
        from . import event_catalogue as cat
        return _created(cat.create_reason(request.user, request.data))


class EventReasonView(ApiView):
    @extend_schema(operation_id='people_event_reason_update', request=EventReasonIn, responses=dict)
    def patch(self, request, id):
        from . import event_catalogue as cat
        return Response(cat.update_reason(request.user, id, request.data))

    @extend_schema(operation_id='people_event_reason_delete', responses=dict)
    def delete(self, request, id):
        from . import event_catalogue as cat
        return Response(cat.delete_reason(request.user, id))


class EventReasonsImportView(ApiView):
    @extend_schema(operation_id='people_event_reasons_import', request=dict, responses=dict)
    def post(self, request):
        from . import event_catalogue as cat
        return Response(cat.import_reasons(request.user, request.data))


# ---------------------------------------------------------------- org structure (HR)

class BranchesView(ApiView):
    @extend_schema(operation_id='people_branch_create', request=BranchIn, responses={201: dict})
    def post(self, request):
        return _created({'branch': svc.create_branch(request.user, request.data)})


class BranchView(ApiView):
    @extend_schema(operation_id='people_branch_update', request=BranchIn, responses=dict)
    def patch(self, request, id):
        return Response({'branch': svc.update_branch(request.user, id, request.data)})

    @extend_schema(operation_id='people_branch_delete', responses=dict)
    def delete(self, request, id):
        svc.delete_branch(request.user, id)
        return Response(OK)


class UnitsView(ApiView):
    @extend_schema(operation_id='people_unit_create', request=UnitIn, responses={201: dict})
    def post(self, request):
        return _created({'unit': svc.create_unit(request.user, request.data)})


class UnitView(ApiView):
    @extend_schema(operation_id='people_unit_update', request=UnitIn, responses=dict)
    def patch(self, request, id):
        return Response({'unit': svc.update_unit(request.user, id, request.data)})

    @extend_schema(operation_id='people_unit_delete', responses=dict)
    def delete(self, request, id):
        svc.delete_unit(request.user, id)
        return Response(OK)


class DesignationsView(ApiView):
    @extend_schema(operation_id='people_designation_create', request=DesignationIn, responses={201: dict})
    def post(self, request):
        return _created({'designation': svc.create_designation(request.user, request.data)})


class DesignationView(ApiView):
    @extend_schema(operation_id='people_designation_update', request=DesignationIn, responses=dict)
    def patch(self, request, id):
        return Response({'designation': svc.update_designation(request.user, id, request.data)})

    @extend_schema(operation_id='people_designation_delete', responses=dict)
    def delete(self, request, id):
        svc.delete_designation(request.user, id)
        return Response(OK)


class PolicyView(ApiView):
    @extend_schema(operation_id='people_policy_get', responses=dict)
    def get(self, request):
        return Response({'policy': svc.get_policy(request.user)})

    @extend_schema(operation_id='people_policy_put', request=PolicyIn, responses=dict)
    def put(self, request):
        return Response({'policy': svc.set_policy(request.user, request.data)})


# ---------------------------------------------------------------- my change requests and photo

class MyChangeRequestsView(ApiView):
    @extend_schema(operation_id='people_my_requests', responses=dict)
    def get(self, request):
        return Response({'requests': svc.my_requests(request.user)})

    @extend_schema(operation_id='people_request_change', request=ChangeIn, responses={201: dict})
    def post(self, request):
        return _created({'request': svc.request_change(request.user, request.data)})


class MyChangeRequestCancelView(ApiView):
    @extend_schema(operation_id='people_my_request_cancel', request=None, responses=dict)
    def post(self, request, id):
        svc.cancel_my_request(request.user, id)
        return Response(OK)


class MyAvatarView(ApiView):
    @extend_schema(operation_id='people_my_avatar_set', request=AvatarIn, responses=dict)
    def post(self, request):
        svc.set_my_avatar(request.user, request.data)
        return Response(OK)

    @extend_schema(operation_id='people_my_avatar_remove', responses=dict)
    def delete(self, request):
        svc.set_my_avatar(request.user, None)
        return Response(OK)


# ---------------------------------------------------------------- change requests (HR; the employee may read their own)

class ChangeRequestsView(ApiView):
    @extend_schema(operation_id='people_requests', parameters=[ChangeRequestsQueryIn], responses=dict)
    def get(self, request):
        """?status=pending|approved|rejected|cancelled|all (default pending), view=general|critical, the filters and a page
        (EV-8)."""
        return Response(change_register.change_requests(request.user, _query(request)))


class FieldHistoryView(ApiView):
    @extend_schema(operation_id='people_field_history', parameters=[ChangeHistoryQueryIn], responses=dict)
    def get(self, request):
        """Every recorded change of every employee's record (EV-8)."""
        return Response(change_register.field_history(request.user, _query(request)))


class FieldHistoryCsvView(ApiView):
    @extend_schema(operation_id='people_field_history_csv', parameters=[ChangeHistoryQueryIn], responses={(200, 'text/csv'): str})
    def get(self, request):
        return change_register.field_history_csv(request.user, _query(request))


# ---------------------------------------------------------------- employee record reports (RP-18)

class RecordReportView(ApiView):
    @extend_schema(operation_id='people_record_report', parameters=[RecordReportQuery], responses=dict)
    def get(self, request, kind):
        """Education, previous employment or references on file for everyone, filtered and paginated (HR)."""
        from . import record_reports
        return Response(record_reports.report(request.user, kind, _query(request)))


class RecordReportCsvView(ApiView):
    @extend_schema(operation_id='people_record_report_csv', parameters=[RecordReportQuery], responses={(200, 'text/csv'): str})
    def get(self, request, kind):
        from . import record_reports
        return record_reports.report_csv(request.user, kind, _query(request))


class ChangeRequestView(ApiView):
    @extend_schema(operation_id='people_request', parameters=[_REVEAL], responses=dict)
    def get(self, request, id):
        return Response(svc.request_detail(request.user, id, reveal=request.query_params.get('reveal') == '1'))


class ChangeRequestProofView(ApiView):
    @extend_schema(operation_id='people_request_proof', parameters=[OpenApiParameter('download', str, required=False)],
                   responses={(200, 'application/octet-stream'): bytes})
    def get(self, request, id):
        return stored_file_response(svc.request_proof(request.user, id), download=request.query_params.get('download') == '1')


# ---------------------------------------------------------------- access authority (CH-15)

class ProxiesView(ApiView):
    @extend_schema(operation_id='people_proxies', responses=dict)
    def get(self, request, id):
        """Who can file requests for this person (HR)."""
        from .proxies import list_proxies
        return Response(list_proxies(request.user, id))

    @extend_schema(operation_id='people_proxy_add', request=dict, responses=dict)
    def post(self, request, id):
        """{proxyEmployeeId, scopes, fromDate, toDate}."""
        from .proxies import add_proxy
        return _created(add_proxy(request.user, id, request.data))


class ProxyView(ApiView):
    @extend_schema(operation_id='people_proxy_remove', responses=dict)
    def delete(self, request, id, proxy_id):
        """Access stops at once."""
        from .proxies import remove_proxy
        remove_proxy(request.user, id, proxy_id)
        return Response(OK)


class MyProxiedView(ApiView):
    @extend_schema(operation_id='me_proxied', responses=dict)
    def get(self, request):
        """The people the signed-in person may file requests for today, with what they may file."""
        from .proxies import proxied
        return Response(proxied(request.user))


# ---------------------------------------------------------------- employee events register (EV-9)

def _query(request) -> dict:
    return {k: v for k, v in request.query_params.dict().items() if v != ''}


class EventsView(ApiView):
    @extend_schema(operation_id='people_events', parameters=[EventsQueryIn], responses=dict)
    def get(self, request):
        return Response(events_mod.events(request.user, _query(request)))


class EventsCsvView(ApiView):
    @extend_schema(operation_id='people_events_csv', parameters=[EventsQueryIn], responses={(200, 'text/csv'): str})
    def get(self, request):
        return events_mod.events_csv(request.user, _query(request))


class EventFileView(ApiView):
    @extend_schema(operation_id='people_event_file', parameters=[OpenApiParameter('download', str, required=False)],
                   responses={(200, 'application/octet-stream'): bytes})
    def get(self, request, id):
        return stored_file_response(events_mod.event_file(request.user, id), download=request.query_params.get('download') == '1')


class CareerBatchesView(ApiView):
    @extend_schema(operation_id='people_career_batches', parameters=[OpenApiParameter('status', str, required=False)],
                   responses=dict)
    def get(self, request):
        return Response(mass_events.list_batches(request.user, request.query_params.dict()))

    @extend_schema(operation_id='people_career_batch_create', request=dict, responses={201: dict})
    def post(self, request):
        return _created(mass_events.create_batch(request.user, request.data))


class CareerBatchTemplateView(ApiView):
    @extend_schema(operation_id='people_career_batch_template', parameters=[OpenApiParameter('kind', str)],
                   responses={(200, 'text/csv'): str})
    def get(self, request):
        return mass_events.template_csv(request.user, request.query_params.get('kind', ''))


class CareerBatchView(ApiView):
    @extend_schema(operation_id='people_career_batch', responses=dict)
    def get(self, request, id):
        return Response(mass_events.batch(request.user, id))

    @extend_schema(operation_id='people_career_batch_update', request=dict, responses=dict)
    def put(self, request, id):
        return Response(mass_events.update_batch(request.user, id, request.data))


class CareerBatchSubmitView(ApiView):
    @extend_schema(operation_id='people_career_batch_submit', request=None, responses=dict)
    def post(self, request, id):
        return Response(mass_events.submit(request.user, id))


class CareerBatchCancelView(ApiView):
    @extend_schema(operation_id='people_career_batch_cancel', request=dict, responses=dict)
    def post(self, request, id):
        return Response(mass_events.cancel(request.user, id, request.data))


class CareerBatchRowsCsvView(ApiView):
    @extend_schema(operation_id='people_career_batch_rows_csv', request=dict, responses=dict)
    def post(self, request, id):
        """The CSV as text/csv or {"csv": "..."}."""
        if (request.content_type or '').startswith('text/'):
            body = {'csv': request.body.decode('utf-8-sig', errors='replace')}
        else:
            body = request.data
        return Response(mass_events.upload_rows(request.user, id, body))


# ---------------------------------------------------------------- one person

class CardView(ApiView):
    @extend_schema(operation_id='people_card', responses=dict)
    def get(self, request, id):
        return Response(svc.card(request.user, id))


class RecordFileView(ApiView):
    """GET /people/:id/record-files/:fileId: the file of an education, skill or award record (CH-11)."""

    @extend_schema(operation_id='people_record_file', parameters=[OpenApiParameter('download', str, required=False)],
                   responses={(200, 'application/octet-stream'): bytes})
    def get(self, request, id, file_id):
        return stored_file_response(svc.record_file(request.user, id, file_id),
                                    download=request.query_params.get('download') == '1')


class AvatarView(ApiView):
    @extend_schema(operation_id='people_avatar', responses={(200, 'image/*'): bytes})
    def get(self, request, id):
        resp = stored_file_response(svc.avatar_file(request.user, id))
        resp['Cache-Control'] = 'private, max-age=300'
        return resp

    @extend_schema(operation_id='people_avatar_set', request=AvatarIn, responses=dict)
    def post(self, request, id):
        svc.set_employee_avatar(request.user, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='people_avatar_remove', responses=dict)
    def delete(self, request, id):
        svc.set_employee_avatar(request.user, id, None)
        return Response(OK)


class ProfileView(ApiView):
    @extend_schema(operation_id='people_profile', parameters=[_REVEAL], responses=dict)
    def get(self, request, id):
        return Response(svc.profile(request.user, id, reveal=request.query_params.get('reveal') == '1'))


class ProfileSectionView(ApiView):
    @extend_schema(operation_id='people_profile_section', request=dict, responses={200: dict, 202: dict})
    def put(self, request, id, section):
        """HR edits one section; with maker-checker on, bank and ID edits wait for a second HR person (202)."""
        out = svc.save_section(request.user, id, section, request.data)
        return Response(out, status=status.HTTP_202_ACCEPTED if out.get('pending') else status.HTTP_200_OK)


class HistoryView(ApiView):
    @extend_schema(operation_id='people_history', responses=dict)
    def get(self, request, id):
        # employee_field_history.id is a bigint, which the TS API (node-postgres) sent as a string.
        return Response({'history': [{**h, 'id': str(h['id'])} for h in svc.history(request.user, id)]})


class CareerView(ApiView):
    @extend_schema(operation_id='people_career', responses=dict)
    def get(self, request, id):
        return Response({'events': svc.career(request.user, id, request.query_params.dict())})

    @extend_schema(operation_id='people_career_record', request=dict, responses={201: dict})
    def post(self, request, id):
        r = svc.record_career(request.user, id, request.data)
        # With maker-checker on, an event with a pay or status effect waits for a second HR user: 202 with the request.
        if r.get('pending'):
            return Response(r, status=202)
        # A separation while the lifecycle module is on is recorded as an exit (its clearance runs first).
        if r.get('exitId'):
            return _created(r)
        return _created({'event': r})


class CareerCancelView(ApiView):
    @extend_schema(operation_id='people_career_cancel', request=None, responses=dict)
    def post(self, request, id, event_id):
        svc.cancel_career(request.user, id, event_id)
        return Response(OK)


# ---------------------------------------------------------------- job descriptions, KSAs, additional responsibilities (CH-19)

class DesignationJdsView(ApiView):
    @extend_schema(operation_id='people_designation_jds', responses=dict)
    def get(self, request, id):
        return Response(jd.list_jds(request.user, id))

    @extend_schema(operation_id='people_designation_jd_create', request=jd.JdIn, responses={201: dict})
    def post(self, request, id):
        return _created(jd.create_jd(request.user, id, request.data))


class DesignationJdView(ApiView):
    @extend_schema(operation_id='people_designation_jd_update', request=jd.JdPatchIn, responses=dict)
    def patch(self, request, id, jd_id):
        return Response(jd.update_jd(request.user, id, jd_id, request.data))

    @extend_schema(operation_id='people_designation_jd_delete', responses=dict)
    def delete(self, request, id, jd_id):
        return Response(jd.delete_jd(request.user, id, jd_id))


class DesignationJdPublishView(ApiView):
    @extend_schema(operation_id='people_designation_jd_publish', request=jd.PublishIn, responses=dict)
    def post(self, request, id, jd_id):
        return Response(jd.publish_jd(request.user, id, jd_id, request.data))


class JobView(ApiView):
    @extend_schema(operation_id='people_job', responses=dict)
    def get(self, request, id):
        return Response(jd.job_view(request.user, id))


class ResponsibilitiesView(ApiView):
    @extend_schema(operation_id='people_responsibilities', responses=dict)
    def get(self, request, id):
        return Response({'responsibilities': jd.job_view(request.user, id)['responsibilities']})

    @extend_schema(operation_id='people_responsibility_add', request=jd.ResponsibilityIn, responses={201: dict})
    def post(self, request, id):
        return _created(jd.add_responsibility(request.user, id, request.data))


class ResponsibilityView(ApiView):
    @extend_schema(operation_id='people_responsibility_update', request=jd.ResponsibilityIn, responses=dict)
    def patch(self, request, id, rid):
        return Response(jd.update_responsibility(request.user, id, rid, request.data))

    @extend_schema(operation_id='people_responsibility_delete', responses=dict)
    def delete(self, request, id, rid):
        return Response(jd.delete_responsibility(request.user, id, rid))


class ResponsibilitySendView(ApiView):
    @extend_schema(operation_id='people_responsibility_send', request=None, responses=dict)
    def post(self, request, id, rid):
        return Response(jd.send_responsibility(request.user, id, rid))
