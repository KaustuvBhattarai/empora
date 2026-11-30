"""
The filters the leave encashment and settlement reports take (PR-6, PR-8), in one place so they can move onto the
shared payroll report filters (PR-11, built separately) without touching the reports: for now the branch and department
choice the HR reports already use (empora.reports.service.placed_in).
"""
from __future__ import annotations

from django.db.models import Q
from rest_framework import serializers


class ScopeIn(serializers.Serializer):
    """The filter fields every report here accepts (PR-11 will widen this)."""
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)


def scope_filter(company_id: str, q: dict, *, ref: str = 'employee_id', on=None, period=None) -> Q:
    """Rows whose employee is in the chosen branch and department on `on` (or at any time in `period`); every row when
    nothing is chosen."""
    from empora.reports.service import placed_in
    picked = {k: str(q[k]) for k in ('branchId', 'orgUnitId') if q.get(k)}
    return placed_in(company_id, picked, ref=ref, on=on, period=period)
