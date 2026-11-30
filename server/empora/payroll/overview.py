"""
Payroll overview (docs/rigo-parity/07-payroll-processing.md PP-6), as Rigo's Payroll Management dashboard: the current
period and its run, add-on pay, the attendance check, the changes of the period, alerts, the employees' pending
requests and the HR actions waiting. Built from existing sources only; each count is the number of rows on the page its
link opens.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Count, F, Q

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.db.models import Employee, PayrollHold, PayrollRun, ProfileChangeRequest, WorkflowInstance

from . import pay_stops
from .runs import runs as runs_of

RunType, RunStatus = PayrollRun.RunType, PayrollRun.Status

# Rigo's "Pending requests - employees", by the approval types Empora has for them (CIT and insurance share the tax
# savings declaration).
EMPLOYEE_REQUESTS = (
    ('leave_request', 'Leave'), ('ot_request', 'Overtime'), ('regularisation_request', 'Time'), ('advance_request', 'Advance'),
    ('tax_declaration', 'CIT and insurance'), ('expense_claim', 'Allowance'),
)


def _label(y: int, m: int) -> str:
    return bs_month_name(y, m)


def _next(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def payroll_overview(user: AuthUser) -> dict:
    from empora.attendance_tools.services import attendance_issues, summarise
    from empora.relations.services import milestones
    from .pay_changes import count_changes

    cid = company_id_of(user)
    today = str(npt_today())
    regular = (runs_of(cid).filter(run_type=RunType.REGULAR).exclude(status=RunStatus.CANCELLED)
               .order_by('-period__start_ad', '-created_at')
               .values('id', 'status', 'totals', 'locked_at', 'period_id', bs_year=F('period__bs_year'), bs_month=F('period__bs_month'),
                       start_ad=F('period__start_ad'), end_ad=F('period__end_ad')).first())
    if regular:
        y, m = regular['bs_year'], regular['bs_month']
        start, end = regular['start_ad'].isoformat(), regular['end_ad'].isoformat()
    else:
        bs = ad_to_bs(today)
        y, m = bs.year, bs.month
        b = bs_month_bounds(y, m)
        start, end = b['startAd'], b['endAd']
    ny, nm = _next(y, m)
    current = {
        'bsYear': y, 'bsMonth': m, 'label': _label(y, m), 'from': start, 'to': end,
        'run': ({'id': str(regular['id']), 'status': regular['status'], 'headcount': (regular['totals'] or {}).get('headcount'),
                 'locked': regular['locked_at'] is not None} if regular else None),
        'next': {'bsYear': ny, 'bsMonth': nm, 'label': _label(ny, nm)},
        # Rigo starts the next period only once this one is complete.
        'canStartNext': bool(regular and regular['locked_at']),
    }
    addon = list(runs_of(cid).filter(period__bs_year=y, period__bs_month=m)
                 .exclude(run_type__in=(RunType.REGULAR, RunType.FINAL_SETTLEMENT)).exclude(status=RunStatus.CANCELLED)
                 .order_by('created_at').values('id', 'run_type', 'status'))
    issues = summarise(attendance_issues(cid, start, min(end, today), None))
    people = Employee.objects.for_company(cid)
    joiners = list(people.filter(join_date__range=(start, end)).order_by('join_date', 'emp_code')
                   .values('id', 'emp_code', 'name_en', 'join_date'))
    leavers = list(people.filter(exit_date__range=(start, end)).order_by('exit_date', 'emp_code')
                   .values('id', 'emp_code', 'name_en', 'exit_date'))
    in_30 = (date.fromisoformat(today) + timedelta(days=30)).isoformat()
    contracts = [x for x in milestones(cid, today, 30) if x['kind'] == 'contract_end' and x['date'] <= in_30]
    holds = PayrollHold.objects.for_company(cid).filter(status__in=(PayrollHold.Status.HELD, PayrollHold.Status.RELEASING)).count()
    pending = dict(WorkflowInstance.objects.for_company(cid).filter(state=WorkflowInstance.State.PENDING)
                   .values_list('object_type').annotate(n=Count('id')).values_list('object_type', 'n'))
    requests = ProfileChangeRequest.objects.for_company(cid).filter(status=ProfileChangeRequest.Status.PENDING)
    separations = requests.filter(Q(section='exit') | Q(section='career', summary__kind='separation')).count()

    def person(r, key):
        return {'employeeId': str(r['id']), 'empCode': r['emp_code'], 'name': r['name_en'], 'date': _iso(r[key])}
    month = f'{y}-{m:02d}'
    return {
        'current': current,
        'addOn': {'runs': [{'id': str(r['id']), 'runType': r['run_type'], 'status': r['status']} for r in addon],
                  'open': sum(1 for r in addon if r['status'] not in (RunStatus.LOCKED, RunStatus.DISBURSED, RunStatus.FILED))},
        'attendance': {**issues, 'link': f'/attendance/issues?month={month}'},
        'changes': {
            'payChanges': {'count': count_changes(cid, start, end), 'link': f'/payroll/pay-changes?state=approved&period={month}'},
            'joiners': [person(r, 'join_date') for r in joiners],
            'leavers': [person(r, 'exit_date') for r in leavers],
        },
        'alerts': {
            'stopped': {'count': pay_stops.active_count(cid), 'link': '/payroll/held-pay?view=stopped'},
            'held': {'count': holds, 'link': '/payroll/held-pay?view=held'},
            'contractsEnding': {'count': len(contracts), 'link': '/relations/milestones?days=30&kind=contract_end'},
        },
        'employeeRequests': [{'type': t, 'label': lb, 'count': pending.get(t, 0), 'link': f'/approvals?kind={t}'}
                             for t, lb in EMPLOYEE_REQUESTS],
        'hrActions': [
            {'key': 'payChanges', 'label': 'Pay changes', 'count': requests.filter(section='salary').count(),
             'link': '/payroll/pay-changes?state=pending'},
            {'key': 'separations', 'label': 'Employee separations', 'count': separations, 'link': '/approvals?kind=separation'},
            {'key': 'stops', 'label': 'Stop payment', 'count': pending.get('pay_stop', 0), 'link': '/approvals?kind=pay_stop'},
        ],
    }
