"""
Workforce reports (docs/industrial-baseline.md §2): headcount on a date by cost centre, worker category and
engagement, so direct and contract workers show side by side.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

from hajiri.core.auth import AuthUser
from hajiri.core.clock import npt_today
from hajiri.core.errors import BadRequestError
from hajiri.db.models import Contractor, CostCentre, Employee, WorkerCategory

from .catalog import _reader
from .placement import placements


def headcount(user: AuthUser, query: dict) -> dict:
    """Active people on `date` (default today) with an assignment that day, counted by (cost centre, category,
    engagement, supplier). Rows without a value say so ('No cost centre', 'No category')."""
    company_id = _reader(user)
    raw = (query or {}).get('date')
    try:
        on = date.fromisoformat(raw) if raw else npt_today()
    except ValueError:
        raise BadRequestError('date must be YYYY-MM-DD') from None
    active = set(str(i) for i in Employee.objects.for_company(company_id)
                 .exclude(status=Employee.Status.EXITED).values_list('id', flat=True))
    rows = {eid: p for eid, p in placements(company_id, on).items() if eid in active}
    names = {
        'cc': {str(i): f'{c} {n}' for i, c, n in CostCentre.objects.for_company(company_id).values_list('id', 'code', 'name_en')},
        'cat': {str(i): n for i, n in WorkerCategory.objects.for_company(company_id).values_list('id', 'name_en')},
        'sup': {str(i): n for i, n in Contractor.objects.for_company(company_id).values_list('id', 'name')},
    }
    counts = Counter((p['cost_centre_id'], p['worker_category_id'], p['engagement_type'], p['contractor_id'])
                     for p in rows.values())
    out = [{'costCentreId': cc, 'costCentre': names['cc'].get(cc, 'No cost centre') if cc else 'No cost centre',
            'workerCategoryId': cat, 'workerCategory': names['cat'].get(cat, 'No category') if cat else 'No category',
            'engagementType': eng, 'contractorId': sup, 'contractor': names['sup'].get(sup) if sup else None, 'people': n}
           for (cc, cat, eng, sup), n in counts.items()]
    out.sort(key=lambda r: (r['costCentre'], r['workerCategory'], r['engagementType'], r['contractor'] or ''))
    by_engagement = Counter(p['engagement_type'] for p in rows.values())
    return {'date': on, 'rows': out, 'total': len(rows), 'direct': by_engagement.get('direct', 0),
            'contractLabour': by_engagement.get('contract_labour', 0)}
