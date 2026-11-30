"""
Lifecycle JSON API (the routes of apps/api/src/modules/lifecycle/routes.ts under /api/v1/lifecycle), used by the React
app and Bearer-token clients: settings, checklist templates, onboarding and clearance cases and their tasks, probation,
resignations and exits, the exit interview and the asset register. Thin DRF views over the route functions in
empora.lifecycle.api (which hold the roles, validation, scoping and the TS messages); the response bodies are the TS
ones. As the TS router's middleware, every request first seeds the company's lifecycle defaults.
"""
from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import FeatureEnabled, IsSignedIn, SameOriginAuthentication

from . import api as lc
from . import exit_list
from . import facilities as fac
from .serializers import (AddTaskIn, AssetIn, AssetQuery, AssetTypeIn, AssetUpdateIn, AssignAssetIn, CancelExitIn, CommentIn,
                          CompleteExitIn, ConfirmIn, ExitFactsIn, ExitsQueryIn, FacilityIn, FacilityQuery, InterviewIn, PolicyIn,
                          ProbationQuery, QuestionsIn, RecordExitIn, RegisterFacilityIn, ResignIn, ReturnAssetIn, ReviewIn, StartCaseIn,
                          TemplateIn, UpdateExitIn, UpdateTaskIn, VehicleIn)

OK = {'ok': True}


def _created(data) -> Response:
    return Response(data, status=status.HTTP_201_CREATED)


def _q(request, key: str) -> str | None:
    return request.query_params.get(key) or None


class LifecycleView(APIView):
    """The session cookie with the TS Origin check (the React app sends no CSRF token) or a Bearer token; the module
    answers 404 {"error": "feature off", "feature": "lifecycle"} when the company switched it off (TS featureGate)."""
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [IsSignedIn, FeatureEnabled('lifecycle')]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)        # authentication and permissions first
        lc.ensure_defaults(request.user)


# ------------------------------------------------------------ settings

class SettingsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_settings_get', responses=dict)
    def get(self, request):
        return Response({'policy': lc.get_settings(request.user)})

    @extend_schema(operation_id='lifecycle_settings_put', request=PolicyIn, responses=dict)
    def put(self, request):
        return Response({'policy': lc.save_settings(request.user, request.data)})


# ------------------------------------------------------------ templates

class TemplatesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_templates', parameters=[OpenApiParameter('kind', str, required=False)], responses=dict)
    def get(self, request):
        return Response({'templates': lc.templates(request.user, _q(request, 'kind'))})

    @extend_schema(operation_id='lifecycle_template_create', request=TemplateIn, responses={201: dict})
    def post(self, request):
        return _created({'id': lc.save_template(request.user, None, request.data)})


class TemplateView(LifecycleView):
    @extend_schema(operation_id='lifecycle_template_update', request=TemplateIn, responses=dict)
    def put(self, request, id):
        return Response({'id': lc.save_template(request.user, id, request.data)})


# ------------------------------------------------------------ cases and tasks

class CasesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_cases', parameters=[OpenApiParameter('kind', str, required=False),
                                                               OpenApiParameter('status', str, required=False)], responses=dict)
    def get(self, request):
        return Response({'cases': lc.cases(request.user, _q(request, 'kind'), _q(request, 'status'))})

    @extend_schema(operation_id='lifecycle_case_start', request=StartCaseIn, responses={201: dict})
    def post(self, request):
        return _created({'id': lc.start_onboarding(request.user, request.data)})


class CaseView(LifecycleView):
    @extend_schema(operation_id='lifecycle_case', responses=dict)
    def get(self, request, id):
        return Response(lc.case_detail(request.user, id))


class CaseCancelView(LifecycleView):
    @extend_schema(operation_id='lifecycle_case_cancel', request=None, responses=dict)
    def post(self, request, id):
        lc.cancel_case(request.user, id)
        return Response(OK)


class CaseTasksView(LifecycleView):
    @extend_schema(operation_id='lifecycle_case_task_add', request=AddTaskIn, responses={201: dict})
    def post(self, request, id):
        return _created({'task': lc.add_task(request.user, id, request.data)})


class TaskView(LifecycleView):
    @extend_schema(operation_id='lifecycle_task_update', request=UpdateTaskIn, responses=dict)
    def patch(self, request, id):
        return Response(lc.update_task(request.user, id, request.data))


class TaskCommentsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_task_comments', responses=dict)
    def get(self, request, id):
        return Response({'comments': lc.comments(request.user, id)})

    @extend_schema(operation_id='lifecycle_task_comment_add', request=CommentIn, responses={201: dict})
    def post(self, request, id):
        return _created({'comment': lc.add_comment(request.user, id, request.data)})


class MyTasksView(LifecycleView):
    @extend_schema(operation_id='lifecycle_my_tasks', responses=dict)
    def get(self, request):
        return Response(lc.my_tasks_page(request.user))


class EmployeeSummaryView(LifecycleView):
    @extend_schema(operation_id='lifecycle_employee_summary', responses=dict)
    def get(self, request, id):
        return Response(lc.employee_summary(request.user, id))


# ------------------------------------------------------------ probation

class ProbationView(LifecycleView):
    @extend_schema(operation_id='lifecycle_probation', parameters=[ProbationQuery], responses=dict)
    def get(self, request):
        return Response({'employees': lc.probation(request.user, _q(request, 'within'))})


class ProbationReviewsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_probation_review', request=ReviewIn, responses={201: dict})
    def post(self, request):
        return _created({'id': lc.submit_review(request.user, request.data)})


class ProbationConfirmView(LifecycleView):
    @extend_schema(operation_id='lifecycle_probation_confirm', request=ConfirmIn, responses={201: dict})
    def post(self, request):
        r = lc.confirm(request.user, request.data)
        # With maker-checker on, a direct confirmation waits for a second HR user: 202 with the request.
        return Response(r, status=202) if r.get('pending') else _created(r)


# ------------------------------------------------------------ exits

def _query(request) -> dict:
    return {k: v for k, v in request.query_params.dict().items() if v != ''}


class ExitsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exits', parameters=[ExitsQueryIn], responses=dict)
    def get(self, request):
        return Response(exit_list.exit_list(request.user, _query(request)))

    @extend_schema(operation_id='lifecycle_exit_record', request=RecordExitIn, responses={201: dict})
    def post(self, request):
        r = lc.create_exit(request.user, request.data)
        # With maker-checker on, an exit recorded by HR waits for a second HR user: 202 with the request.
        return Response(r, status=202) if r.get('pending') else _created(r)


class ExitsCsvView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exits_csv', parameters=[ExitsQueryIn], responses={(200, 'text/csv'): str})
    def get(self, request):
        return exit_list.exits_csv(request.user, _query(request))


class ExitFactsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_facts', parameters=[ExitFactsIn], responses=dict)
    def get(self, request):
        return Response(exit_list.exit_facts(request.user, _query(request)))


class MyExitsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_my_exits', responses=dict)
    def get(self, request):
        return Response(lc.my_exits(request.user))


class ResignView(LifecycleView):
    @extend_schema(operation_id='lifecycle_resign', request=ResignIn, responses={201: dict})
    def post(self, request):
        return _created(lc.resign(request.user, request.data))


class ExitView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit', responses=dict)
    def get(self, request, id):
        return Response(lc.exit_detail(request.user, id))

    @extend_schema(operation_id='lifecycle_exit_update', request=UpdateExitIn, responses=dict)
    def patch(self, request, id):
        lc.update_exit(request.user, id, request.data)
        return Response(OK)


class ExitWithdrawView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_withdraw', request=None, responses=dict)
    def post(self, request, id):
        lc.withdraw_exit(request.user, id)
        return Response(OK)


class ExitCancelView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_cancel', request=CancelExitIn, responses=dict)
    def post(self, request, id):
        lc.cancel_exit(request.user, id, request.data)
        return Response(OK)


class ExitCompleteView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_complete', request=CompleteExitIn, responses=dict)
    def post(self, request, id):
        lc.complete(request.user, id, request.data or {})
        return Response(OK)


class ExitRehireView(LifecycleView):
    """RigoHR's Re-Hire on a completed exit (EV-11)."""
    @extend_schema(operation_id='lifecycle_exit_rehire_form', responses=dict)
    def get(self, request, id):
        return Response(lc.rehire_form(request.user, id))

    @extend_schema(operation_id='lifecycle_exit_rehire', request=dict, responses={201: dict, 202: dict})
    def post(self, request, id):
        r = lc.rehire(request.user, id, request.data)
        # With maker-checker on, the rehire waits for a second HR user: 202 with the request.
        return Response(r, status=202) if r.get('pending') else _created(r)


class ExitSettlementView(LifecycleView):
    """The exit's settlement review (EV-6): leave, loans and recoveries, pay heads, and the run that pays it."""
    @extend_schema(operation_id='lifecycle_exit_settlement', responses=dict)
    def get(self, request, id):
        return Response(lc.exit_settlement(request.user, id))

    @extend_schema(operation_id='lifecycle_exit_settlement_save', request=dict, responses=dict)
    def put(self, request, id):
        return Response(lc.save_exit_settlement(request.user, id, request.data))


class ExitSettlementLinesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_settlement_line_add', request=dict, responses={201: dict})
    def post(self, request, id):
        return _created(lc.add_settlement_line(request.user, id, request.data))


class ExitSettlementLineView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_settlement_line_delete', request=None, responses=dict)
    def delete(self, request, id, line_id):
        lc.delete_settlement_line(request.user, id, line_id)
        return Response(OK)


class ExitSettlementStatementView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_settlement_statement', responses={(200, 'text/html'): str})
    def get(self, request, id):
        from empora.payroll.responses import html_response
        return html_response(lc.settlement_statement(request.user, id))


class ExitQuestionsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_questions', responses=dict)
    def get(self, request):
        return Response({'questions': lc.questions(request.user)})

    @extend_schema(operation_id='lifecycle_exit_questions_save', request=QuestionsIn, responses=dict)
    def put(self, request):
        lc.save_questions(request.user, request.data)
        return Response(OK)


class ExitInterviewView(LifecycleView):
    @extend_schema(operation_id='lifecycle_exit_interview', responses=dict)
    def get(self, request, id):
        return Response({'interview': lc.interview(request.user, id)})

    @extend_schema(operation_id='lifecycle_exit_interview_record', request=InterviewIn, responses={201: dict})
    def post(self, request, id):
        lc.record_interview(request.user, id, request.data)
        return _created(OK)


# ------------------------------------------------------------ assets

class AssetTypesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_asset_types', responses=dict)
    def get(self, request):
        return Response({'types': lc.asset_types(request.user)})

    @extend_schema(operation_id='lifecycle_asset_type_add', request=AssetTypeIn, responses={201: dict})
    def post(self, request):
        return _created({'type': lc.add_asset_type(request.user, request.data)})


class AssetsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_assets', parameters=[AssetQuery], responses=dict)
    def get(self, request):
        from .assets import levels
        query = {k: v for k, v in request.query_params.dict().items() if v != ''}
        return Response({'assets': lc.assets(request.user, query), 'levels': levels(lc.company_id_of(request.user))})

    @extend_schema(operation_id='lifecycle_asset_create', request=AssetIn, responses={201: dict})
    def post(self, request):
        return _created({'id': lc.create_asset(request.user, request.data)})


class AssetsCsvView(LifecycleView):
    @extend_schema(operation_id='lifecycle_assets_csv', parameters=[AssetQuery], responses={(200, 'text/csv'): str})
    def get(self, request):
        return lc.assets_csv(request.user, {k: v for k, v in request.query_params.dict().items() if v != ''})


class AssetImportView(LifecycleView):
    @extend_schema(operation_id='lifecycle_assets_import', request=dict,
                   parameters=[OpenApiParameter('dryRun', str, required=False), OpenApiParameter('dates', str, required=False)],
                   responses=dict)
    def post(self, request):
        """CSV as text/csv or {"csv": "..."}; ?dryRun=true only checks; ?dates=bs reads BS dates (default AD)."""
        from .assets import import_csv
        if (request.content_type or '').startswith('text/'):
            text = request.body.decode('utf-8-sig', errors='replace')
        else:
            text = request.data.get('csv') if hasattr(request.data, 'get') else None
            text = text if isinstance(text, str) else None
        return Response(import_csv(request.user, text, dry_run=request.query_params.get('dryRun') == 'true',
                                   dates=request.query_params.get('dates') or 'ad'))


class MyAssetsView(LifecycleView):
    @extend_schema(operation_id='lifecycle_my_assets', responses=dict)
    def get(self, request):
        return Response({'assets': lc.my_assets(request.user)})


class AssetView(LifecycleView):
    @extend_schema(operation_id='lifecycle_asset_update', request=AssetUpdateIn, responses=dict)
    def patch(self, request, id):
        lc.update_asset(request.user, id, request.data)
        return Response(OK)


class AssetHistoryView(LifecycleView):
    @extend_schema(operation_id='lifecycle_asset_history', responses=dict)
    def get(self, request, id):
        return Response({'history': lc.asset_history(request.user, id)})


class AssetAssignView(LifecycleView):
    @extend_schema(operation_id='lifecycle_asset_assign', request=AssignAssetIn, responses=dict)
    def post(self, request, id):
        lc.assign_asset(request.user, id, request.data)
        return Response(OK)


class AssetReturnView(LifecycleView):
    @extend_schema(operation_id='lifecycle_asset_return', request=ReturnAssetIn, responses=dict)
    def post(self, request, id):
        lc.return_asset(request.user, id, request.data)
        return Response(OK)


# ---------------------------------------------------------------- facilities and personal vehicles (CH-14, EV-25; HR)

class FacilitiesView(LifecycleView):
    """GET /lifecycle/facilities?view=current|history|all&branchId=&orgUnitId=&search= ; POST adds one for employeeId."""

    @extend_schema(operation_id='lifecycle_facilities', parameters=[FacilityQuery], responses=dict)
    def get(self, request):
        return Response({'facilities': fac.register(request.user, {k: v for k, v in request.query_params.dict().items() if v != ''})})

    @extend_schema(operation_id='lifecycle_facility_add', request=RegisterFacilityIn, responses={201: dict})
    def post(self, request):
        return _created({'id': fac.register_add(request.user, request.data)})


class FacilityView(LifecycleView):
    @extend_schema(operation_id='lifecycle_facility_update', request=FacilityIn, responses=dict)
    def patch(self, request, id):
        fac.update_facility(request.user, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='lifecycle_facility_delete', request=None, responses=dict)
    def delete(self, request, id):
        fac.delete_facility(request.user, id)
        return Response(OK)


class EmployeeFacilitiesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_employee_facilities', responses=dict)
    def get(self, request, employee_id):
        return Response({'facilities': fac.employee_facilities(request.user, employee_id)})

    @extend_schema(operation_id='lifecycle_employee_facility_add', request=FacilityIn, responses={201: dict})
    def post(self, request, employee_id):
        return _created({'id': fac.add_facility(request.user, employee_id, request.data)})


class EmployeeFacilityView(LifecycleView):
    @extend_schema(operation_id='lifecycle_employee_facility_update', request=FacilityIn, responses=dict)
    def patch(self, request, employee_id, id):
        fac.update_facility(request.user, id, request.data, employee_id=employee_id)
        return Response(OK)

    @extend_schema(operation_id='lifecycle_employee_facility_delete', request=None, responses=dict)
    def delete(self, request, employee_id, id):
        fac.delete_facility(request.user, id, employee_id=employee_id)
        return Response(OK)


class EmployeeVehiclesView(LifecycleView):
    @extend_schema(operation_id='lifecycle_employee_vehicles', responses=dict)
    def get(self, request, employee_id):
        return Response({'vehicles': fac.employee_vehicles(request.user, employee_id)})

    @extend_schema(operation_id='lifecycle_employee_vehicle_add', request=VehicleIn, responses={201: dict})
    def post(self, request, employee_id):
        return _created({'id': fac.add_vehicle(request.user, employee_id, request.data)})


class EmployeeVehicleView(LifecycleView):
    @extend_schema(operation_id='lifecycle_employee_vehicle_update', request=VehicleIn, responses=dict)
    def patch(self, request, employee_id, id):
        fac.update_vehicle(request.user, employee_id, id, request.data)
        return Response(OK)

    @extend_schema(operation_id='lifecycle_employee_vehicle_delete', request=None, responses=dict)
    def delete(self, request, employee_id, id):
        fac.delete_vehicle(request.user, employee_id, id)
        return Response(OK)
