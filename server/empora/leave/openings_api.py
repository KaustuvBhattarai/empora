"""Opening leave balances at go-live (AD-3): the list, the template and the import with its dry run (leave/openings.py
checks the role and the company)."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from empora.core.api import HasModule
from empora.core.validation import parse_uuid
from empora.reports.csv import csv_response

from . import openings
from .api import LeaveApiView


def _csv_text(request) -> str | None:
    """The CSV as a text/csv (or text/plain) body, or JSON {"csv": "..."}."""
    if (request.content_type or '').split(';')[0].strip() in ('text/csv', 'text/plain'):
        return request.body.decode('utf-8', errors='replace')
    b = request.data
    text = b.get('csv') if isinstance(b, dict) else None
    return text if isinstance(text, str) else None


class OpeningsView(LeaveApiView):
    """GET /api/v1/leave/openings?leaveTypeId&employeeId."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(responses=dict)
    def get(self, request):
        q = request.query_params
        query = {k: str(parse_uuid(q[k])) for k in ('leaveTypeId', 'employeeId') if q.get(k)}
        return Response(openings.list_openings(request.user, query))


class OpeningsTemplateView(LeaveApiView):
    """GET /api/v1/leave/openings/template.csv: every active employee and balance type, figures left empty."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(responses={(200, 'text/csv'): str})
    def get(self, request):
        columns, rows = openings.template_rows(request.user)
        return csv_response('opening-leave-balances', columns, rows)


class OpeningsImportView(LeaveApiView):
    """POST /api/v1/leave/openings/import?dryRun=1&goLiveMonth=YYYY-MM (CSV)."""
    permission_classes = [HasModule('attendance')]

    @extend_schema(request={'text/csv': str, 'application/json': dict}, responses=dict)
    def post(self, request):
        q = request.query_params
        return Response(openings.import_openings(request.user, _csv_text(request), dry_run=q.get('dryRun') in ('1', 'true'),
                                                 go_live_month=q.get('goLiveMonth') or None))
