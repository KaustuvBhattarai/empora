from django.urls import path

# HR data imports (docs/rigo-parity EV-1): kinds and templates, then upload, verify and import a job.
from . import api

urlpatterns = [
    path('api/v1/imports', api.JobsView.as_view(), name='api_jobs'),
    path('api/v1/imports/kinds', api.KindsView.as_view(), name='api_kinds'),
    path('api/v1/imports/selective/fields', api.SelectiveFieldsView.as_view(), name='api_selective_fields'),
    path('api/v1/imports/<str:kind>/template', api.TemplateView.as_view(), name='api_template'),
    path('api/v1/imports/<str:id>', api.JobView.as_view(), name='api_job'),
    path('api/v1/imports/<str:id>/apply', api.ApplyView.as_view(), name='api_apply'),
    path('api/v1/imports/<str:id>/cancel', api.CancelView.as_view(), name='api_cancel'),
]
