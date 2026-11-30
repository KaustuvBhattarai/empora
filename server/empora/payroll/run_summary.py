"""
The approver's Pay Summary (docs/rigo-parity/07-payroll-processing.md PP-10; Rigo: Salary Processing step 7): each head
this month against the last locked regular month (from both runs' salary sheets, as shown, so the figures agree with
the sheets), the change and the change in percent (blank when last month is zero), and counts of the people behind the
month, each with its list: employees paid, new joins, leavers, pay changes, unpaid days, one-time inputs and arrears.
"""
from __future__ import annotations

from decimal import Decimal

from engines.payroll.numeric import to_fixed

from empora.core.bsdate import bs_month_name
from empora.db.models import Employee, PayrollInput

from . import pay_events, ssf_presentation
from . import runs as svc
from .numbers import iso_ms
from .salary_sheet import salary_sheet

SECTIONS = (('earnings', 'earning', 'gross', 'Gross pay'), ('deductions', 'deduction', 'totalDeductions', 'Total deductions'),
            (None, None, 'net', 'Net pay'), ('employer', 'employer', 'employerTotal', 'Employer contributions'),
            (None, None, 'costToCompany', 'Cost to company'))
COUNTS = (('employees', 'Employees paid'), ('joiners', 'New joins'), ('leavers', 'Leavers'), ('payChanges', 'Pay changes'),
          ('unpaidDays', 'With unpaid days'), ('inputs', 'One-time inputs'), ('arrears', 'Arrears'))


def _row(code, name, kind, this: Decimal, last: Decimal | None) -> dict:
    change = this - (last or Decimal(0))
    pct = None if not last else to_fixed(change * 100 / abs(last), 2)
    return {'code': code, 'name': name, 'kind': kind, 'thisMonth': to_fixed(this, 2),
            'lastMonth': None if last is None else to_fixed(last, 2), 'change': to_fixed(change, 2), 'changePercent': pct}


def _heads(this: dict, prevs: list[dict]) -> list[dict]:
    rows = []
    has_prev = bool(prevs)
    for section, kind, total_key, total_name in SECTIONS:
        if section:
            names: dict[str, str] = {}
            for s in (this, *prevs):
                for c in s['columns'][section]:
                    names.setdefault(c['code'], c['name'])
            for code, name in names.items():
                now = Decimal(this['totals'][section].get(code) or 0)
                before = sum((Decimal(s['totals'][section].get(code) or 0) for s in prevs), Decimal(0)) if has_prev else None
                rows.append(_row(code, name, kind, now, before))
        now = Decimal(this['totals'][total_key])
        before = sum((Decimal(s['totals'][total_key]) for s in prevs), Decimal(0)) if has_prev else None
        rows.append(_row(None, total_name, 'total', now, before))
    return rows


def summary(company_id: str, run: dict) -> dict:
    """GET /payroll/runs/:id/summary."""
    how = ssf_presentation.mode(company_id)
    this = salary_sheet(company_id, run['id'])
    this = ssf_presentation.present_sheet(this, how)
    prev_runs = list(svc.previous_regular_run(company_id, run).values('id', 'period__bs_year', 'period__bs_month'))
    prevs = [ssf_presentation.present_sheet(salary_sheet(company_id, str(r['id'])), how) for r in prev_runs]
    people = {r['employeeId']: {'employeeId': r['employeeId'], 'empCode': r['empCode'], 'name': r['name'], 'designation': r['designation']}
              for r in this['rows']}
    pp = svc.pay_period(company_id, run, svc.get_period(company_id, run['period_id']))
    lists: dict[str, list[str]] = {k: [] for k, _ in COUNTS}
    lists['employees'] = list(people)
    for eid, join, exit_ in (Employee.objects.for_company(company_id).filter(pk__in=list(people))
                             .values_list('id', 'join_date', 'exit_date')):
        if join and pp['start_ad'] <= join.isoformat() <= pp['end_ad']:
            lists['joiners'].append(str(eid))
        if exit_ and pp['start_ad'] <= exit_.isoformat() <= pp['end_ad']:
            lists['leavers'].append(str(eid))
    if run['run_type'] in (svc.RunType.REGULAR, svc.RunType.FINAL_SETTLEMENT):
        events = pay_events.pay_events(company_id, run)
        lists['payChanges'] = list(dict.fromkeys(e['employeeId'] for e in events['approved'] if e['event'] == pay_events.PAY_REVIEW))
    lists['unpaidDays'] = [r['employeeId'] for r in this['rows'] if Decimal(r['lopDays'] or 0) > 0]
    with_inputs = {str(e) for e in PayrollInput.objects.for_company(company_id).filter(run_id=run['id'])
                   .values_list('employee_id', flat=True)}
    lists['inputs'] = [e for e in people if e in with_inputs]
    lists['arrears'] = [r['employeeId'] for r in this['rows'] if Decimal(r['earnings'].get('ARREARS') or 0) != 0]
    lists = {k: sorted((e for e in v if e in people), key=lambda e: people[e]['empCode'] or '') for k, v in lists.items()}
    last = prev_runs[0] if prev_runs else None
    return {
        'thisMonth': this['period']['label'],
        'lastMonth': bs_month_name(last['period__bs_year'], last['period__bs_month']) if last else None,
        'heads': _heads(this, prevs),
        'counts': [{'key': k, 'label': label, 'count': len(lists[k]), 'people': [people[e] for e in lists[k]]} for k, label in COUNTS],
        'preparedBy': this['run']['preparedBy'], 'computedAt': iso_ms(run['computed_at']) if run.get('computed_at') else None,
    }
