from django.urls import path

from . import api

P = 'api/v1/workforce'

urlpatterns = [
    path(f'{P}/cost-centres', api.CostCentresView.as_view(), name='api_cost_centres'),
    path(f'{P}/cost-centres/<str:id>', api.CostCentreView.as_view(), name='api_cost_centre'),
    path(f'{P}/employees/<str:id>/placement', api.PlacementView.as_view(), name='api_placement'),
]
