from django.urls import path

from . import api, openings_api

urlpatterns = [
    # JSON API (docs/api.md; TS paths), DRF views
    path('api/v1/leave/types', api.TypesView.as_view(), name='api_types'),
    path('api/v1/leave/eligible-types', api.EligibleTypesView.as_view(), name='api_eligible_types'),
    path('api/v1/leave/types/order', api.TypesOrderView.as_view(), name='api_types_order'),
    path('api/v1/leave/types/<str:id>', api.TypeView.as_view(), name='api_type'),
    path('api/v1/leave/balances', api.BalancesView.as_view(), name='api_balances'),
    path('api/v1/leave/balances/grid', api.BalanceGridView.as_view(), name='api_balance_grid'),
    path('api/v1/leave/balances/year', api.BalanceYearView.as_view(), name='api_balance_year'),
    path('api/v1/leave/preview', api.PreviewView.as_view(), name='api_preview'),
    path('api/v1/leave/requests', api.RequestsView.as_view(), name='api_requests'),
    path('api/v1/leave/requests/assign', api.AssignView.as_view(), name='api_assign'),
    path('api/v1/leave/requests/<str:id>/edit', api.EditView.as_view(), name='api_edit'),
    path('api/v1/leave/requests/<str:id>/cancel', api.CancelView.as_view(), name='api_cancel'),
    path('api/v1/leave/requests/<str:id>/attachment', api.AttachmentView.as_view(), name='api_attachment'),
    path('api/v1/leave/accrual/run', api.AccrualRunView.as_view(), name='api_accrual_run'),
    path('api/v1/leave/year-end', api.YearEndView.as_view(), name='api_year_end'),
    path('api/v1/leave/adjust', api.AdjustView.as_view(), name='api_adjust'),
    path('api/v1/leave/ledger', api.LedgerView.as_view(), name='api_ledger'),
    path('api/v1/leave/openings', openings_api.OpeningsView.as_view(), name='api_leave_openings'),
    path('api/v1/leave/openings/template.csv', openings_api.OpeningsTemplateView.as_view(), name='api_leave_openings_template'),
    path('api/v1/leave/openings/import', openings_api.OpeningsImportView.as_view(), name='api_leave_openings_import'),
    path('api/v1/leave/team-calendar', api.TeamCalendarView.as_view(), name='api_team_calendar'),
    path('api/v1/leave/sandwich-exceptions', api.SandwichExceptionsView.as_view(), name='api_sandwich_exceptions'),
    path('api/v1/leave/sandwich-exceptions/<str:id>', api.SandwichExceptionView.as_view(), name='api_sandwich_exception'),
    path('api/v1/leave/encashments', api.EncashmentsView.as_view(), name='api_encashments'),
    path('api/v1/leave/encashments/<str:id>/cancel', api.EncashmentCancelView.as_view(), name='api_encashment_cancel'),
    path('api/v1/leave/adjustments', api.MonthEndView.as_view(), name='api_month_end'),
    path('api/v1/leave/adjustments/import', api.BalanceImportView.as_view(), name='api_balance_import'),
]
