"""The employee CV snapshot page (docs/rigo-parity CH-20); what it holds is in snapshot.py."""
from __future__ import annotations

from django.http import HttpResponse
from drf_spectacular.utils import extend_schema

from .api import ApiView
from .snapshot import SnapshotQuery, snapshot_html


class SnapshotView(ApiView):
    """GET /employees/:id/snapshot?sections=personal,job,... -> the printable CV (HTML), HR only, audited."""

    @extend_schema(operation_id='employees_snapshot', parameters=[SnapshotQuery], responses={(200, 'text/html'): str})
    def get(self, request, id):
        res = HttpResponse(snapshot_html(request.user, id, request.query_params.dict()), content_type='text/html; charset=utf-8')
        res['Cache-Control'] = 'private, no-store'
        return res
