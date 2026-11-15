from django.urls import path

from . import api

P = 'api/v1/workforce'

urlpatterns = [
    path(f'{P}/cost-centres', api.CostCentresView.as_view(), name='api_cost_centres'),
    path(f'{P}/cost-centres/<str:id>', api.CostCentreView.as_view(), name='api_cost_centre'),
    path(f'{P}/employees/<str:id>/placement', api.PlacementView.as_view(), name='api_placement'),
    path(f'{P}/worker-categories', api.CategoriesView.as_view(), name='api_categories'),
    path(f'{P}/worker-categories/starter', api.CategoryStarterView.as_view(), name='api_category_starter'),
    path(f'{P}/worker-categories/<str:id>', api.CategoryView.as_view(), name='api_category'),
    path(f'{P}/contractors', api.ContractorsView.as_view(), name='api_contractors'),
    path(f'{P}/contractors/<str:id>', api.ContractorView.as_view(), name='api_contractor'),
    path(f'{P}/headcount', api.HeadcountView.as_view(), name='api_headcount'),
]
