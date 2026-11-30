"""
Pay periods in order, as Rigo runs them (docs/rigo-parity/07-payroll-processing.md, PP-2; docs/rigo-survey/live2
payroll-runs.md): one regular period is open at a time, the next one starts once it is closed ("Start New Period"),
and two runs of one month never miss each other's tax.

- A regular run for a month is refused while an earlier month's regular run is neither locked nor cancelled, and when
  a later month's regular run is already locked (year-to-date tax counts locked payslips only, so running out of order
  gives wrong TDS; a correction after the lock is a supplementary or arrears run). The company's first regular run may
  be for any month: opening balances cover the months before it.
- A regular run is locked (closed) only after every earlier month's regular run is closed or cancelled.
- Pre-flight warns when another run of the same month is calculated but not locked; lock refuses when another run of
  the month that shares someone with this one was locked after this one was calculated.
- Run states in Rigo's words: Open (with "N / M saved"), Submitted, Approved, Closed; publishing the payslips is a
  separate step with its own state.
"""
from __future__ import annotations

from django.db.models import Count, Exists, OuterRef, Q

from empora.core.bsdate import bs_month_name
from empora.core.errors import ConflictError
from empora.db.models import PayrollRun, Payslip

from .queries import tuple_before

RunType, RunStatus = PayrollRun.RunType, PayrollRun.Status
CLOSED = (RunStatus.LOCKED, RunStatus.DISBURSED, RunStatus.FILED)
RUN_TYPE_LABEL = {'regular': 'regular', 'off_cycle': 'off-cycle', 'arrears': 'arrears', 'supplementary': 'supplementary',
                  'final_settlement': 'final settlement', 'bonus': 'bonus'}


def month_label(bs_year: int, bs_month: int) -> str:
    return bs_month_name(bs_year, bs_month)


def following(bs_year: int, bs_month: int) -> tuple[int, int]:
    return (bs_year + 1, 1) if bs_month == 12 else (bs_year, bs_month + 1)


def _regular(company_id: str):
    return PayrollRun.objects.for_company(company_id).filter(run_type=RunType.REGULAR).exclude(status=RunStatus.CANCELLED)


def check_new_regular(company_id: str, bs_year: int, bs_month: int) -> None:
    """Refuse a regular run out of order (409 with code earlier_period_open or later_period_locked)."""
    regular = _regular(company_id)
    open_before = (regular.filter(tuple_before('period__', bs_year, bs_month), locked_at__isnull=True)
                   .order_by('period__bs_year', 'period__bs_month').values('id', 'period__bs_year', 'period__bs_month').first())
    if open_before:
        y, m = open_before['period__bs_year'], open_before['period__bs_month']
        raise ConflictError(f'{month_label(y, m)} is still open: lock (close) or cancel its regular run before starting '
                            f'{month_label(bs_year, bs_month)}',
                            {'code': 'earlier_period_open', 'bsYear': y, 'bsMonth': m, 'runId': str(open_before['id'])})
    later = (regular.filter(locked_at__isnull=False).exclude(tuple_before('period__', bs_year, bs_month))
             .exclude(period__bs_year=bs_year, period__bs_month=bs_month)
             .order_by('-period__bs_year', '-period__bs_month').values('period__bs_year', 'period__bs_month').first())
    if later:
        y, m = later['period__bs_year'], later['period__bs_month']
        raise ConflictError(f'{month_label(y, m)} is already closed, so {month_label(bs_year, bs_month)} cannot get a regular '
                            'run now: pay a correction with a supplementary or arrears run',
                            {'code': 'later_period_locked', 'bsYear': y, 'bsMonth': m})


def next_period(company_id: str, today_bs: tuple[int, int]) -> dict:
    """{bsYear, bsMonth, label, ready, reason, runId?}: the month "Start next month" would open. Until the company's
    first regular run, the current BS month."""
    latest = (_regular(company_id).order_by('-period__bs_year', '-period__bs_month')
              .values('id', 'status', 'locked_at', 'period__bs_year', 'period__bs_month').first())
    if not latest:
        y, m = today_bs
        return {'bsYear': y, 'bsMonth': m, 'label': month_label(y, m), 'ready': True, 'first': True,
                'reason': 'The first regular run may be for any month; opening balances cover the months before it'}
    y, m = latest['period__bs_year'], latest['period__bs_month']
    if not latest['locked_at']:
        state = run_state({'status': latest['status'], 'locked_at': None})
        return {'bsYear': y, 'bsMonth': m, 'label': month_label(y, m), 'ready': False, 'runId': str(latest['id']),
                'reason': f'{month_label(y, m)} is {state["label"].lower()}: close it before starting the next month'}
    ny, nm = following(y, m)
    return {'bsYear': ny, 'bsMonth': nm, 'label': month_label(ny, nm), 'ready': True,
            'reason': f'{month_label(y, m)} is closed'}


def open_runs_warning(company_id: str, run: dict) -> dict | None:
    """Pre-flight: other runs of the same month calculated but not locked (their tax and this run's ignore each other
    until one of them is locked)."""
    others = list(PayrollRun.objects.for_company(company_id)
                  .filter(period_id=run['period_id'], computed_at__isnull=False, locked_at__isnull=True)
                  .exclude(pk=run['id']).exclude(status=RunStatus.CANCELLED).values_list('run_type', flat=True))
    if not others:
        return None
    return {'code': 'other_run_open', 'count': len(others), 'employees': [RUN_TYPE_LABEL.get(t, t) for t in others],
            'message': 'Another run of this month is calculated but not locked. Tax in each run counts only locked payslips, '
                       'so lock one first and calculate the other again before locking it'}


def assert_earlier_closed(company_id: str, run: dict) -> None:
    """Lock: a regular run is closed only after every earlier month's regular run is closed or cancelled, as Rigo closes
    months in order (409 earlier_period_open). Year-to-date tax counts locked payslips only, so a later month closed
    first would have taxed without the earlier month."""
    if run.get('run_type') != RunType.REGULAR:
        return
    y, m = (PayrollRun.objects.for_company(company_id).filter(pk=run['id'])
            .values_list('period__bs_year', 'period__bs_month').get())
    open_before = (_regular(company_id).filter(tuple_before('period__', y, m), locked_at__isnull=True)
                   .order_by('period__bs_year', 'period__bs_month').values('id', 'period__bs_year', 'period__bs_month').first())
    if open_before:
        ey, em = open_before['period__bs_year'], open_before['period__bs_month']
        raise ConflictError(f'{month_label(ey, em)} is still open: close (lock) or cancel its regular run before closing '
                            f'{month_label(y, m)}',
                            {'code': 'earlier_period_open', 'bsYear': ey, 'bsMonth': em, 'runId': str(open_before['id'])})


def assert_no_later_lock(company_id: str, run: dict) -> None:
    """Lock: refused when a run of the same month that pays someone in this run was locked after this run was
    calculated (this run's tax did not count it)."""
    if not run.get('computed_at'):
        return
    mine = Payslip.objects.for_company(company_id).filter(run_id=run['id']).values('employee_id')
    shared = Payslip.objects.for_company(company_id).filter(run_id=OuterRef('pk'), employee_id__in=mine)
    later = (PayrollRun.objects.for_company(company_id)
             .filter(period_id=run['period_id'], locked_at__gt=run['computed_at']).exclude(pk=run['id'])
             .filter(Exists(shared)).values_list('run_type', flat=True).first())
    if later:
        raise ConflictError(f'The {RUN_TYPE_LABEL.get(later, later)} run of this month was locked after this run was calculated: '
                            'calculate this run again so its tax counts that run', {'code': 'recalculate_after_other_lock'})


def run_state(run: dict, *, saved: int | None = None, total: int | None = None, published: int | None = None) -> dict:
    """The run in Rigo's words: {state, label, saved?, total?, payslips?}. Payslips: 'published' when every payslip is
    published, 'not_published' when a closed run's are not (yet), None before the run is closed."""
    status = run['status']
    if status == RunStatus.CANCELLED:
        state, label = 'cancelled', 'Cancelled'
    elif run.get('locked_at') or status in CLOSED:
        state, label = 'closed', 'Closed'
    elif status == RunStatus.APPROVED:
        state, label = 'approved', 'Approved'
    elif status == RunStatus.REVIEWED:
        state, label = 'submitted', 'Submitted'
    else:
        state, label = 'open', 'Open'
    out = {'state': state, 'label': label}
    if saved is not None:
        out['saved'] = saved
    if total is not None:
        out['total'] = total
    if state == 'closed' and saved is not None:
        out['payslips'] = 'published' if saved and published == saved else 'not_published'
    return out


def counts(company_id: str, run_ids) -> dict[str, tuple[int, int]]:
    """{run id: (payslips, published payslips)}."""
    rows = (Payslip.objects.for_company(company_id).filter(run_id__in=list(run_ids)).values('run_id')
            .annotate(n=Count('id'), p=Count('id', filter=Q(published_at__isnull=False))).values_list('run_id', 'n', 'p'))
    return {str(r): (n, p) for r, n, p in rows}


def with_states(company_id: str, rows: list[dict]) -> list[dict]:
    """Runs as listed, each with its Rigo state (saved = payslips calculated, total = employees pre-flight counted)."""
    found = counts(company_id, [r['id'] for r in rows])
    for r in rows:
        n, p = found.get(str(r['id']), (0, 0))
        total = ((r.get('preflight') or {}).get('info') or {}).get('employees')
        r['state'] = run_state(r, saved=n, total=total if isinstance(total, int) else None, published=p)
        r.pop('preflight', None)
    return rows
