from django.urls import path

# JSON API for the React app and Bearer-token clients (TS: /api/v1/people/...). Ids are <str:...> so the service
# answers a malformed one with the TS 400 "Invalid UUID"; the fixed paths come before /people/<id>/... .
from . import api, heads_api, lists

P = 'api/v1/people'
urlpatterns = [
    path(f'{P}/directory', api.DirectoryView.as_view(), name='api_directory'),
    path(f'{P}/my-team', api.MyTeamView.as_view(), name='api_my_team'),
    path(f'{P}/reporting', api.ReportingView.as_view(), name='api_reporting'),
    path(f'{P}/reporting/bulk', api.ReportingBulkView.as_view(), name='api_reporting_bulk'),
    path(f'{P}/reporting/replace', api.ReportingReplaceView.as_view(), name='api_reporting_replace'),
    path(f'{P}/reporting/upload', api.ReportingUploadView.as_view(), name='api_reporting_upload'),
    path(f'{P}/summary', api.SummaryView.as_view(), name='api_summary'),
    path(f'{P}/org-chart', api.OrgChartView.as_view(), name='api_org_chart'),
    path(f'{P}/structure', api.StructureView.as_view(), name='api_structure'),
    path(f'{P}/structure/branches', api.BranchesView.as_view(), name='api_branches'),
    path(f'{P}/structure/branches/<str:id>', api.BranchView.as_view(), name='api_branch'),
    path(f'{P}/structure/units', api.UnitsView.as_view(), name='api_units'),
    path(f'{P}/structure/units/<str:id>', api.UnitView.as_view(), name='api_unit'),
    path(f'{P}/structure/designations', api.DesignationsView.as_view(), name='api_designations'),
    path(f'{P}/structure/designations/<str:id>', api.DesignationView.as_view(), name='api_designation'),
    path(f'{P}/structure/designations/<str:id>/jds', api.DesignationJdsView.as_view(), name='api_designation_jds'),
    path(f'{P}/structure/designations/<str:id>/jds/<str:jd_id>', api.DesignationJdView.as_view(), name='api_designation_jd'),
    path(f'{P}/structure/designations/<str:id>/jds/<str:jd_id>/publish', api.DesignationJdPublishView.as_view(),
         name='api_designation_jd_publish'),
    # Levels, units and locations as managed lists (docs/rigo-parity CH-3).
    path(f'{P}/structure/levels', lists.LevelsView.as_view(), name='api_levels'),
    path(f'{P}/structure/levels/<str:id>', lists.LevelView.as_view(), name='api_level'),
    path(f'{P}/structure/business-units', lists.BusinessUnitsView.as_view(), name='api_business_units'),
    path(f'{P}/structure/business-units/<str:id>', lists.BusinessUnitView.as_view(), name='api_business_unit'),
    path(f'{P}/structure/locations', lists.LocationsView.as_view(), name='api_locations'),
    path(f'{P}/structure/locations/<str:id>', lists.LocationView.as_view(), name='api_location'),
    # Nepal's provinces, districts and local bodies for address forms (CH-10, RP-17).
    path('api/v1/reference/nepal-divisions', lists.NepalDivisionsView.as_view(), name='api_nepal_divisions'),
    # Branch manager and department head appointments (CH-8).
    path(f'{P}/heads', heads_api.HeadsView.as_view(), name='api_heads'),
    path(f'{P}/heads/<str:id>', heads_api.HeadView.as_view(), name='api_head'),
    path(f'{P}/heads/<str:id>/complete', heads_api.HeadCompleteView.as_view(), name='api_head_complete'),
    path(f'{P}/heads/<str:id>/file', heads_api.HeadFileView.as_view(), name='api_head_file'),
    path(f'{P}/policy', api.PolicyView.as_view(), name='api_policy'),
    path(f'{P}/me/change-requests', api.MyChangeRequestsView.as_view(), name='api_my_requests'),
    path(f'{P}/me/change-requests/<str:id>/cancel', api.MyChangeRequestCancelView.as_view(), name='api_my_request_cancel'),
    path(f'{P}/me/avatar', api.MyAvatarView.as_view(), name='api_my_avatar'),
    path(f'{P}/change-requests', api.ChangeRequestsView.as_view(), name='api_requests'),
    path(f'{P}/change-requests/<str:id>', api.ChangeRequestView.as_view(), name='api_request'),
    path(f'{P}/change-requests/<str:id>/proof', api.ChangeRequestProofView.as_view(), name='api_request_proof'),
    path('api/v1/me/proxied', api.MyProxiedView.as_view(), name='api_me_proxied'),
    path(f'{P}/<str:id>/proxies', api.ProxiesView.as_view(), name='api_proxies'),
    path(f'{P}/<str:id>/proxies/<str:proxy_id>', api.ProxyView.as_view(), name='api_proxy'),
    path(f'{P}/<str:id>/card', api.CardView.as_view(), name='api_card'),
    path(f'{P}/<str:id>/avatar', api.AvatarView.as_view(), name='api_avatar'),
    path(f'{P}/<str:id>/record-files/<str:file_id>', api.RecordFileView.as_view(), name='api_record_file'),
    path(f'{P}/<str:id>/profile', api.ProfileView.as_view(), name='api_profile'),
    path(f'{P}/<str:id>/profile/<str:section>', api.ProfileSectionView.as_view(), name='api_profile_section'),
    path(f'{P}/<str:id>/history', api.HistoryView.as_view(), name='api_history'),
    path(f'{P}/<str:id>/career', api.CareerView.as_view(), name='api_career'),
    path(f'{P}/<str:id>/job', api.JobView.as_view(), name='api_job'),
    path(f'{P}/<str:id>/responsibilities', api.ResponsibilitiesView.as_view(), name='api_responsibilities'),
    path(f'{P}/<str:id>/responsibilities/<str:rid>', api.ResponsibilityView.as_view(), name='api_responsibility'),
    path(f'{P}/<str:id>/responsibilities/<str:rid>/send', api.ResponsibilitySendView.as_view(), name='api_responsibility_send'),
    path(f'{P}/<str:id>/career/<str:event_id>/cancel', api.CareerCancelView.as_view(), name='api_career_cancel'),
]
