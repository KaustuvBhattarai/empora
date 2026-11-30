"""
Leave type setup as Rigo holds it at HKU (docs/rigo-survey/live2/leave.md), applied to a company's own types by code:
short names, the days ahead and back a request may start, the most days in a request, a required reason, and the
disabled casual type. It never creates or removes a type and never changes accrual, caps or balances: those are
the company's own settings (HKU's were loaded with its data). Idempotent: running it again changes nothing.

    manage.py rigo_leave_rules --company HKU            # dry run: what would change
    manage.py rigo_leave_rules --company HKU --apply
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from empora.core.audit import audit
from empora.db.models import LeaveType

# Empora's code -> (Rigo's short name, days ahead, days back, most days in a request). None = no limit.
RIGO_RULES = {
    'LWP': ('UPL', 30, 60, None),
    'HOME': ('AL', 30, 60, None),
    'SICK': ('SL', 90, 90, None),
    'MOURNING': ('ML', 30, 30, None),
    'MATERNITY': ('MLL', None, None, None),
    'PATERNITY': ('PL', 180, 180, None),
    'TRAVEL': ('TV', None, None, None),
    'SUBSTITUTE': ('CL', 30, 365, 10),
}
# Types Rigo does not have at HKU: disabled (their history stays).
RIGO_DISABLED = ('CASUAL',)


def apply_rigo_rules(company_id: str, *, apply: bool = True, actor_id: str | None = None) -> list[dict]:
    """The changes made (or, with apply=False, that would be made), one dict per leave type."""
    changes = []
    with transaction.atomic():
        for t in LeaveType.objects.for_company(company_id).order_by('sort_order', 'code'):
            want: dict = {}
            if t.code in RIGO_RULES:
                short, ahead, back, most = RIGO_RULES[t.code]
                want = {'short_name': short, 'max_days_ahead': ahead, 'max_days_back': back, 'reason_required': True}
                if most is not None:
                    want['max_consecutive_days'] = most
            elif t.code in RIGO_DISABLED:
                want = {'active': False}
            diff = {k: v for k, v in want.items() if getattr(t, k) != v}
            if not diff:
                continue
            changes.append({'code': t.code, 'changes': diff})
            if apply:
                if diff.get('active') is False:
                    diff = diff | {'disabled_at': timezone.now(), 'disabled_by_id': actor_id}
                LeaveType.objects.for_company(company_id).filter(pk=t.pk).update(**diff)
                audit('update', 'leave_type', actor_id=actor_id, row_id=t.pk, after={'source': 'rigo_leave_rules', **{
                    k: (str(v) if k == 'disabled_at' else v) for k, v in diff.items()}})
    return changes
