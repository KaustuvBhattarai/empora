"""TS /api/v1/attendance (React app, Bearer clients)."""
from django.urls import path

from . import api_views

urlpatterns = [
    path('api/v1/attendance/recompute', api_views.RecomputeView.as_view(), name='api_recompute'),
    path('api/v1/attendance/recompute-range', api_views.RecomputeRangeView.as_view(), name='api_recompute_range'),
    path('api/v1/attendance/recompute-days', api_views.RecomputeDaysView.as_view(), name='api_recompute_days'),
    path('api/v1/attendance/days', api_views.DaysView.as_view(), name='api_days'),
    path('api/v1/attendance/punches', api_views.PunchesView.as_view(), name='api_punches'),
    path('api/v1/attendance/punches/<str:punch_id>/void', api_views.PunchVoidView.as_view(), name='api_punch_void'),
    path('api/v1/attendance/punches/<str:punch_id>/move', api_views.MovePunchView.as_view(), name='api_punch_move'),
    path('api/v1/attendance/overnight', api_views.OvernightView.as_view(), name='api_overnight'),
    path('api/v1/attendance/exceptions', api_views.ExceptionsView.as_view(), name='api_exceptions'),
    path('api/v1/attendance/today', api_views.TodayView.as_view(), name='api_today'),
    # Remote and hybrid work, and flexi settlement (AT-22).
    path('api/v1/attendance/remote/categories', api_views.RemoteCategoriesView.as_view(), name='api_remote_categories'),
    path('api/v1/attendance/remote/categories/<str:category_id>', api_views.RemoteCategoryView.as_view(),
         name='api_remote_category'),
    path('api/v1/attendance/remote/assignments', api_views.RemoteAssignmentsView.as_view(), name='api_remote_assignments'),
    path('api/v1/attendance/remote/assignments/<str:assignment_id>', api_views.RemoteAssignmentView.as_view(),
         name='api_remote_assignment'),
    path('api/v1/attendance/remote/requests', api_views.RemoteRequestsView.as_view(), name='api_remote_requests'),
    path('api/v1/attendance/remote/me', api_views.RemoteMeView.as_view(), name='api_remote_me'),
    path('api/v1/attendance/flexi/settlement', api_views.FlexiSettlementView.as_view(), name='api_flexi_settlement'),
    path('api/v1/attendance/flexi/settlement/history', api_views.FlexiSettlementHistoryView.as_view(),
         name='api_flexi_settlement_history'),
    path('api/v1/attendance/flexi/settlement/<str:settlement_id>/reverse', api_views.FlexiSettlementReverseView.as_view(),
         name='api_flexi_settlement_reverse'),
    path('api/v1/attendance/weekly-off/company', api_views.WeeklyOffCompanyView.as_view(), name='api_weekly_off_company'),
    path('api/v1/attendance/weekly-off/company/<str:rule_id>', api_views.WeeklyOffCompanyRuleView.as_view(),
         name='api_weekly_off_company_rule'),
    path('api/v1/attendance/weekly-off/employees', api_views.WeeklyOffEmployeesView.as_view(), name='api_weekly_off_employees'),
    path('api/v1/attendance/weekly-off/employees/import', api_views.WeeklyOffEmployeesImportView.as_view(),
         name='api_weekly_off_employees_import'),
    path('api/v1/attendance/weekly-off/employees/<str:rule_id>', api_views.WeeklyOffEmployeeRuleView.as_view(),
         name='api_weekly_off_employee_rule'),
]
