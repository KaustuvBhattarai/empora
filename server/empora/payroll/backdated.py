"""
Pay Grouping and Backdated Changes (Rigo's Analytics and Summary report; docs/rigo-parity/09-payroll-reports.md PR-12).

Payroll reports group pay by the placement saved with each payslip. When a transfer, promotion or designation change
is entered after a run was locked but takes effect on or before the end of that run's period, the payslip still shows
where the person was paid while the record now says they were somewhere else. This report lists those payslips with
both placements, so HR can explain why a payroll report and an HR report disagree.
"""
from __future__ import annotations

from datetime import date

from django.db.models import F

from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_label
from empora.db.models import Branch, CareerEvent, EmployeeAssignment, OrgUnit

from .queries import locked_payslips
from .report_scope import rigo_month, scoped, slip_placements, window

KINDS = (CareerEvent.Kind.TRANSFER, CareerEvent.Kind.DESIGNATION_CHANGE, CareerEvent.Kind.PROMOTION)

# Rigo's columns, after Name and EID.
COLUMNS = [
    {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'payMonth', 'header': 'Pay Month'},
    {'key': 'savedOn', 'header': 'Salary Save Date'}, {'key': 'savedBranch', 'header': 'Saved Branch'},
    {'key': 'savedDepartment', 'header': 'Saved Department'}, {'key': 'changedBranch', 'header': 'Changed Branch'},
    {'key': 'changedDepartment', 'header': 'Changed Department'}, {'key': 'changeDate', 'header': 'Change Date'},
    {'key': 'change', 'header': 'Change'},
]


def backdated_changes(user: AuthUser, query: dict) -> dict:
    from .compliance import _require_hr
    from .serializers import MonthQueryIn
    from empora.core.validation import validate
    _require_hr(user)
    qy = validate(MonthQueryIn, query)
    company_id = company_id_of(user)
    w = window(qy)
    slips = scoped(company_id, locked_payslips().filter(run__company_id=company_id, run__period__bs_year=qy['bsYear'],
                                                        run__period__bs_month=qy['bsMonth']), qy, to_ad=w['toAd'])
    if qy.get('runId'):
        slips = slips.filter(run_id=qy['runId'])
    rows = list(slips.order_by('employee__emp_code', 'run__locked_at').values(
        'id', 'employee_id', 'run_id', placement=F('inputs_snapshot__placement'), end_ad=F('run__period__end_ad'),
        locked_at=F('run__locked_at'), designation=F('employee__designation'), job_level=F('employee__job_level'),
        emp_code=F('employee__emp_code'), name_en=F('employee__name_en')))
    if not rows:
        return _out(qy, [])
    events = list(CareerEvent.objects.for_company(company_id)
                  .filter(employee_id__in={r['employee_id'] for r in rows}, kind__in=KINDS, effective_date__lte=w['toAd'])
                  .exclude(status=CareerEvent.Status.CANCELLED).order_by('effective_date', 'created_at')
                  .values('employee_id', 'kind', 'effective_date', 'created_at'))
    by_emp: dict[str, list[dict]] = {}
    for e in events:
        by_emp.setdefault(str(e['employee_id']), []).append(e)
    hits = []
    for r in rows:
        late = [e for e in by_emp.get(str(r['employee_id']), []) if e['created_at'] > r['locked_at']]
        if late:
            hits.append((r, late[-1]))
    if not hits:
        return _out(qy, [])
    saved = slip_placements(company_id, [r for r, _ in hits])
    # Where the record now puts each person on the day the payslip's placement was taken.
    now: dict[tuple[str, str], dict] = {}
    for r, _ in hits:
        on = (r['placement'] or {}).get('on') or str(r['end_ad'])
        a = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id=r['employee_id'], valid__contains=date.fromisoformat(str(on)))
             .values('branch_id', 'org_unit_id').first()) or {}
        now[(str(r['id']), on)] = a
    branches = {str(i): n for i, n in Branch.objects.for_company(company_id).values_list('id', 'name_en')}
    units = {str(i): n for i, n in OrgUnit.objects.for_company(company_id).values_list('id', 'name_en')}
    out = []
    for r, e in hits:
        s = saved[str(r['id'])]
        on = (r['placement'] or {}).get('on') or str(r['end_ad'])
        a = now[(str(r['id']), on)]
        b, u = a.get('branch_id'), a.get('org_unit_id')
        out.append({'employeeId': str(r['employee_id']), 'name': r['name_en'], 'empCode': r['emp_code'],
                    'payMonth': rigo_month(qy['bsYear'], qy['bsMonth']), 'savedOn': bs_label(r['locked_at']),
                    'savedBranch': s['branch'] or '', 'savedDepartment': s['department'] or '',
                    'changedBranch': branches.get(str(b), '') if b else '', 'changedDepartment': units.get(str(u), '') if u else '',
                    'changeDate': bs_label(e['effective_date']), 'change': CareerEvent.Kind(e['kind']).label,
                    'savedRecorded': s['saved']})
    return _out(qy, out)


def _out(qy: dict, rows: list[dict]) -> dict:
    return {'format': qy['format'], 'filename': f"backdated-changes-{qy['bsYear']}-{qy['bsMonth']:02d}", 'columns': COLUMNS, 'rows': rows}
