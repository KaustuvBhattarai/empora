from django.urls import path

from . import api

urlpatterns = [
    # JSON for the React app and Bearer clients (TS paths; DRF views in api.py); fixed names before /<id>
    path('api/v1/workflow/inbox', api.InboxView.as_view(), name='api_inbox'),
    path('api/v1/workflow/tracker', api.TrackerView.as_view(), name='api_workflow_tracker'),
    path('api/v1/workflow/tracker.csv', api.TrackerCsvView.as_view(), name='api_workflow_tracker_csv'),
    path('api/v1/workflow/approver-review', api.ApproverReviewView.as_view(), name='api_approver_review'),
    path('api/v1/workflow/approver-review/keep', api.ApproverKeepView.as_view(), name='api_approver_keep'),
    path('api/v1/workflow/replace-approver', api.ReplaceApproverView.as_view(), name='api_replace_approver'),
    path('api/v1/workflow/approver-changes', api.ApproverChangesView.as_view(), name='api_approver_changes'),
    path('api/v1/workflow/inbox/count', api.InboxCountView.as_view(), name='api_inbox_count'),
    path('api/v1/workflow/preview', api.PreviewView.as_view(), name='api_preview'),
    path('api/v1/workflow/bulk-approve', api.BulkApproveView.as_view(), name='api_bulk_approve'),
    path('api/v1/workflow/verify', api.VerifyView.as_view(), name='api_verify'),
    path('api/v1/workflow/flows/config', api.FlowsConfigView.as_view(), name='api_flows_config'),
    path('api/v1/workflow/flows/defaults/<str:object_type>', api.FlowDefaultView.as_view(), name='api_flow_default'),
    path('api/v1/workflow/flows', api.FlowsView.as_view(), name='api_flows'),
    path('api/v1/workflow/flows/<str:id>', api.FlowView.as_view(), name='api_flow'),
    path('api/v1/workflow/groups', api.GroupsView.as_view(), name='api_groups'),
    path('api/v1/workflow/groups/<str:id>', api.GroupView.as_view(), name='api_group'),
    path('api/v1/workflow/delegates', api.DelegatesView.as_view(), name='api_delegates'),
    path('api/v1/workflow/delegates/candidates', api.DelegateCandidatesView.as_view(), name='api_delegate_candidates'),
    path('api/v1/workflow/delegates/history', api.DelegateHistoryView.as_view(), name='api_delegate_history'),
    path('api/v1/workflow/absences', api.AbsencesView.as_view(), name='api_workflow_absences'),
    path('api/v1/workflow/delegates/<str:id>', api.DelegateView.as_view(), name='api_delegate'),
    path('api/v1/workflow/<str:id>', api.DetailView.as_view(), name='api_detail'),
    path('api/v1/workflow/<str:id>/approve', api.ApproveView.as_view(), name='api_approve'),
    path('api/v1/workflow/<str:id>/reject', api.RejectView.as_view(), name='api_reject'),
    path('api/v1/requests', api.RequestListView.as_view(), name='api_requests'),
    path('api/v1/requests/post', api.RequestPostView.as_view(), name='api_requests_post'),
    path('api/v1/requests/<str:id>/unpost', api.RequestUnpostView.as_view(), name='api_requests_unpost'),
    path('api/v1/requests/<str:object_type>', api.RequestAssignView.as_view(), name='api_requests_assign'),
    path('api/v1/workflow/<str:id>/force-approve', api.ForceApproveView.as_view(), name='api_force_approve'),
    path('api/v1/workflow/<str:id>/reassign', api.ReassignView.as_view(), name='api_reassign'),
    path('api/v1/workflow/<str:id>/cancel', api.TrackerCancelView.as_view(), name='api_workflow_cancel'),
]
