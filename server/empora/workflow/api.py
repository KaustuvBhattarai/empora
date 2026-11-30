"""
Approvals JSON API (the TS routes under /api/v1/workflow) for the React app (cookie session) and Bearer clients:
the inbox and one-tap decisions, the chain preview, and the HR set-up of flows, user groups, delegations and the
verify report (flow-routes.ts). DRF views with the project defaults (empora.core.api): EmporaAuthentication, IsSignedIn,
the TS error shape and JsonRenderer. Rules and scoping stay in service.py / flow_admin.py.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.validation import parse_uuid, plain, validate

from . import absences, approver_update, flow_admin, migration, request_list, service, tracker
from .serializers import (BulkApproveIn, BulkOut, DecisionIn, DefaultStepsIn, DelegateIn, FlowIn, FlowPatchIn, GroupIn,
                          GroupPatchIn, InboxOut, PreviewQueryIn, StateOut)


def _body(request):
    """The JSON body as the services take it (TS `req.body`, {} when absent)."""
    return request.data if request.data is not None else {}


def _query(request) -> dict:
    return {k: v for k, v in request.query_params.dict().items() if v != ''}


class TrackerView(APIView):
    """GET /api/v1/workflow/tracker: every request of every employee, by state (HR and admin; EV-7)."""

    @extend_schema(operation_id='workflow_tracker', parameters=[tracker.TrackerQueryIn], responses=dict)
    def get(self, request):
        return Response(tracker.tracker(request.user, _query(request)))


class TrackerCsvView(APIView):
    @extend_schema(operation_id='workflow_tracker_csv', parameters=[tracker.TrackerQueryIn], responses={(200, 'text/csv'): str})
    def get(self, request):
        return tracker.tracker_csv(request.user, _query(request))


class ForceApproveView(APIView):
    """POST /api/v1/workflow/<id>/force-approve {note}: HR approves the pending level for an approver who cannot."""

    @extend_schema(operation_id='workflow_force_approve', request=tracker.NoteIn, responses=dict)
    def post(self, request, id):
        return Response(tracker.force_approve(request.user, id, request.data))


class ReassignView(APIView):
    """POST /api/v1/workflow/<id>/reassign {userId, note}: the pending level goes to another person."""

    @extend_schema(operation_id='workflow_reassign', request=tracker.ReassignIn, responses=dict)
    def post(self, request, id):
        return Response(tracker.reassign(request.user, id, request.data))


class TrackerCancelView(APIView):
    """POST /api/v1/workflow/<id>/cancel {note}: HR cancels the request through its own module."""

    @extend_schema(operation_id='workflow_cancel', request=tracker.NoteIn, responses=dict)
    def post(self, request, id):
        return Response(tracker.cancel(request.user, id, request.data))


class ApproverReviewView(APIView):
    """GET /api/v1/workflow/approver-review: named approvers who left, are leaving or changed designation (EV-14)."""

    @extend_schema(operation_id='workflow_approver_review', responses=dict)
    def get(self, request):
        return Response(approver_update.review(request.user))


class ApproverKeepView(APIView):
    """POST /api/v1/workflow/approver-review/keep {userId, note}: reviewed, the approver stays."""

    @extend_schema(operation_id='workflow_approver_keep', request=approver_update.KeepIn, responses=dict)
    def post(self, request):
        return Response(approver_update.keep_approver(request.user, request.data), status=201)


class ReplaceApproverView(APIView):
    """POST /api/v1/workflow/replace-approver {fromUserId, toUserId, note}: one person for another everywhere."""

    @extend_schema(operation_id='workflow_replace_approver', request=approver_update.ReplaceIn, responses=dict)
    def post(self, request):
        return Response(approver_update.replace_approver(request.user, request.data))


class ApproverChangesView(APIView):
    """GET /api/v1/workflow/approver-changes: the approver update history."""

    @extend_schema(operation_id='workflow_approver_changes', responses=dict)
    def get(self, request):
        return Response(approver_update.history(request.user))


class InboxView(APIView):
    """GET /api/v1/workflow/inbox: everything the caller can decide now, in the active company."""

    @extend_schema(responses=InboxOut)
    def get(self, request):
        return Response({'items': service.inbox_for(request.user)})


class InboxCountView(APIView):
    """GET /api/v1/workflow/inbox/count: how many approvals the caller can decide now (the menu badge): {count}.
    Cheaper than the inbox, which builds every card's summary."""

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({'count': service.inbox_count(request.user)})


class PreviewView(APIView):
    """GET /api/v1/workflow/preview?objectType=&employeeId=&amount=: who will approve, step by step."""

    @extend_schema(parameters=[PreviewQueryIn], responses=dict)
    def get(self, request):
        return Response(flow_admin.preview(request.user, request.query_params.dict()))


class BulkApproveView(APIView):
    """POST /api/v1/workflow/bulk-approve {ids}: each id commits or fails on its own."""

    @extend_schema(request=BulkApproveIn, responses=BulkOut)
    def post(self, request):
        b = plain(validate(BulkApproveIn, request.data))
        return Response({'results': service.bulk_approve(request.user, b['ids'])})


class DetailView(APIView):
    """GET /api/v1/workflow/<id>: the approval, its summary and the signed timeline (only for people who may read it)."""

    @extend_schema(responses=dict)
    def get(self, request, id):
        return Response(service.detail(request.user, parse_uuid(id)))


class DecideView(APIView):
    """POST /api/v1/workflow/<id>/approve|reject {reason?, approvedMin?, onBehalfOf?}."""
    decision = 'approve'

    @extend_schema(request=DecisionIn, responses=StateOut)
    def post(self, request, id):
        iid = parse_uuid(id)
        b = plain(validate(DecisionIn, request.data or {}))
        return Response({'state': service.decide(request.user, iid, self.decision, reason=b.get('reason'),
                                                 on_behalf_of=b.get('onBehalfOf'), approved_min=b.get('approvedMin'))})


class ApproveView(DecideView):
    decision = 'approve'


class RejectView(DecideView):
    decision = 'reject'


# ---------------------------------------------------------------- flow set-up (HR; the services check the role)

class FlowsConfigView(APIView):
    """GET /api/v1/workflow/flows/config: every request type with its default chain and flows, and the user groups."""

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(flow_admin.flows_config(request.user))


class FlowDefaultView(APIView):
    """PUT /api/v1/workflow/flows/defaults/<type> {steps} -> {objectType, steps}."""

    @extend_schema(request=DefaultStepsIn, responses=dict)
    def put(self, request, object_type):
        return Response(flow_admin.set_default(request.user, object_type, _body(request)))


class FlowsView(APIView):
    """POST /api/v1/workflow/flows {objectType, name, conditions?, steps, priority?, active?} -> 201 {id}.
    GET ?person=<employeeId>: the flows that person starts or approves in (AD-4)."""

    @extend_schema(responses=dict)
    def get(self, request):
        person = request.query_params.get('person')
        if not person:
            from empora.core.errors import BadRequestError
            raise BadRequestError('person is required (an employee id)')
        return Response(migration.flows_for_person(request.user, str(parse_uuid(person))))

    @extend_schema(request=FlowIn, responses={201: dict})
    def post(self, request):
        return Response(flow_admin.create_flow(request.user, _body(request)), status=201)


class FlowView(APIView):
    """PATCH | DELETE /api/v1/workflow/flows/<id> -> {ok: true}."""

    @extend_schema(request=FlowPatchIn, responses=dict)
    def patch(self, request, id):
        return Response(flow_admin.update_flow(request.user, id, _body(request)))

    @extend_schema(responses=dict)
    def delete(self, request, id):
        return Response(flow_admin.delete_flow(request.user, id))


class GroupsView(APIView):
    """POST /api/v1/workflow/groups {name, description?, userIds?} -> 201 {id}."""

    @extend_schema(request=GroupIn, responses={201: dict})
    def post(self, request):
        return Response(flow_admin.create_group(request.user, _body(request)), status=201)


class GroupView(APIView):
    """PATCH | DELETE /api/v1/workflow/groups/<id> -> {ok: true}."""

    @extend_schema(request=GroupPatchIn, responses=dict)
    def patch(self, request, id):
        return Response(flow_admin.update_group(request.user, id, _body(request)))

    @extend_schema(responses=dict)
    def delete(self, request, id):
        return Response(flow_admin.delete_group(request.user, id))


class VerifyView(APIView):
    """GET /api/v1/workflow/verify?objectType&branchId&orgUnitId&designationId&state&format=csv: one row per employee
    and request type with the approvers of each step and a state (AD-4), and the problems with a fix ->
    {checked, rows, counts, problems}."""

    @extend_schema(responses=dict)
    def get(self, request):
        q = _query(request)
        fmt = q.pop('format', None)
        r = migration.verification(request.user, q)
        if fmt == 'csv':
            from empora.reports.csv import csv_response
            return csv_response('approval-check', migration.VERIFY_CSV_COLUMNS, migration.verification_csv_rows(r['rows']))
        return Response(r)


def _csv_text(request) -> str | None:
    """Rigo's export as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        return request.body.decode('utf-8', errors='replace')
    b = request.data
    text = b.get('csv') if isinstance(b, dict) else None
    return text if isinstance(text, str) else None


class VerifyCompareView(APIView):
    """POST /api/v1/workflow/verify/compare (Rigo's Approval Rule Verification export): Match or Differs per row."""

    @extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
    def post(self, request):
        return Response(migration.compare(request.user, _csv_text(request)))


class MigratePreviewView(APIView):
    """POST /api/v1/workflow/migrate/preview (Rigo's export): default chains and flows it would set; posts nothing."""

    @extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
    def post(self, request):
        return Response(migration.plan(request.user, _csv_text(request)))


class MigrateApplyView(APIView):
    """POST /api/v1/workflow/migrate/apply (the same export): all or nothing, audited; a second run adds nothing."""

    @extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
    def post(self, request):
        return Response(migration.apply(request.user, _csv_text(request)))


# ---------------------------------------------------------------- delegation (anyone for themselves, HR for others)

class DelegatesView(APIView):
    """GET /api/v1/workflow/delegates?all=1 -> {delegates}; POST {userId?, delegateId, from, to, note?} -> 201 {id}."""

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({'delegates': flow_admin.list_delegates(request.user, request.query_params.get('all') == '1')})

    @extend_schema(request=DelegateIn, responses={201: dict})
    def post(self, request):
        return Response(flow_admin.add_delegate(request.user, _body(request)), status=201)


class DelegateCandidatesView(APIView):
    """GET /api/v1/workflow/delegates/candidates -> {users: [{id, name}]}."""

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({'users': flow_admin.delegate_candidates(request.user)})


class AbsencesView(APIView):
    """GET /api/v1/workflow/absences?days=30: approvers with full-day leave in the next days (EV-15)."""

    @extend_schema(operation_id='workflow_absences', parameters=[absences.AbsencesQueryIn], responses=dict)
    def get(self, request):
        return Response(absences.absences(request.user, _query(request)))


class DelegateHistoryView(APIView):
    """GET /api/v1/workflow/delegates/history: every delegation, ended or not (HR; EV-15 Replacement history)."""

    @extend_schema(operation_id='workflow_delegate_history', responses=dict)
    def get(self, request):
        return Response(absences.history(request.user))


class DelegateView(APIView):
    """DELETE /api/v1/workflow/delegates/<id>: cancel (the owner or HR; anyone else gets 404) -> {ok: true}."""

    @extend_schema(responses=dict)
    def delete(self, request, id):
        return Response(flow_admin.cancel_delegate(request.user, id))


# ---------------------------------------------------------------- request lists (PP-17)

class RequestListView(APIView):
    """GET /api/v1/requests: every request of the company with its state, step and last decision (?format=csv)."""

    @extend_schema(operation_id='requests_list', parameters=[request_list.ListIn], responses=dict)
    def get(self, request):
        q = request.query_params.dict()
        out = request_list.request_list(request.user, q)
        if q.get('format') == 'csv':
            from empora.reports.csv import csv_response
            return csv_response('requests', out['columns'], out['rows'])
        return Response(out)


class RequestAssignView(APIView):
    """POST /api/v1/requests/<type>: raise the type's request for an employee (employeeId)."""

    @extend_schema(operation_id='requests_assign', request=dict, responses={201: dict})
    def post(self, request, object_type):
        return Response(request_list.assign(request.user, object_type, request.data), status=201)


class RequestPostView(APIView):
    """POST /api/v1/requests/post {ids, bsYear, bsMonth}: post approved requests to a payroll month."""

    @extend_schema(operation_id='requests_post', request=request_list.PostIn, responses=dict)
    def post(self, request):
        return Response(request_list.post(request.user, request.data))


class RequestUnpostView(APIView):
    @extend_schema(operation_id='requests_unpost', request=None, responses=dict)
    def post(self, request, id):
        return Response(request_list.unpost(request.user, id))
