from django.urls import path

from . import api

urlpatterns = [
    path('api/v1/audit/changes', api.changes, name='api_audit_changes'),
]
