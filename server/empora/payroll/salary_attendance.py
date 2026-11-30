"""
Salary attendance (AT-4), as RigoHR's Salary Attendance has it:

- The cut-off ("Check for ABS / UPL till"): locking a period's attendance locks the days up to it. Later days are paid as
  worked and carried (attendance_carry); the next regular run counts their loss of pay as the previous period's, shows
  it apart, and its attendance lock locks them.
- The grid: one code per employee per day (attendance.summary), totals P, Leave, ABS, UPL and DED (the late-arrival
  penalty days the penalty module stored), the days paid and the loss of pay, and a status: Calculated, Locked or
  Re-opened.
- Re-opening one employee while the run is not locked: their days of the period are unlocked (with a reason and an
  audit entry), recalculated, and their payslip is marked as needing a new calculation.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now

from empora.attendance.summary import TOTALS, ZERO, day_code, days_of, leave_codes, number
from empora.core.audit import audit
from empora.core.errors import ConflictError, NotFoundError, ValidationError
from empora.db.models import AttendanceCarry, AttendanceReopen, Employee, Payslip, PayrollRun

from .queries import latest_days

RunStatus = PayrollRun.Status
RunType = PayrollRun.RunType
# A run whose attendance can be re-opened for one employee: calculated at most, never approved or locked.
REOPENABLE = (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED)
STALE_FLAG = 'attendance_reopened'


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def cutoff_of(p: dict) -> str:
    """The last day locked with the period's attendance: its cut-off, else its end (ISO)."""
    return str(p.get('attendance_cutoff') or p['end_ad'])


def parse_cutoff(p: dict, value) -> str:
    """A cut-off from the request, inside the period (none: the period's end)."""
    if value in (None, ''):
        return str(p['end_ad'])
    try:
        d = _d(value)
    except ValueError:
        raise ValidationError([{'path': ['cutoff'], 'message': 'Use a date (YYYY-MM-DD).'}])
    if not (_d(p['start_ad']) <= d <= _d(p['end_ad'])):
        raise ValidationError([{'path': ['cutoff'], 'message': 'The cut-off must be a day of the period.'}])
    return d.isoformat()


# ---------------------------------------------------------------- carrying the days after the cut-off

def carry(company_id: str, p: dict, windows: dict[str, tuple[str, str]], cutoff: str) -> int:
    """Record each employee's days after the cut-off as carried from this period (once per day)."""
    first = _d(cutoff) + timedelta(days=1)
    rows = []
    for eid, (lo, hi) in windows.items():
        for d in days_of(max(first, _d(lo)), _d(hi)):
            rows.append(AttendanceCarry(company_id=company_id, employee_id=eid, local_date=d, from_period_id=p['id']))
    AttendanceCarry.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def _open_carries(company_id: str, run: dict, p: dict):
    """Carried days a regular run settles: carried from an earlier period, not settled by a locked run."""
    return (AttendanceCarry.objects.for_company(company_id).filter(local_date__lt=p['start_ad'], settled_at__isnull=True)
            .exclude(from_period_id=p['id']).filter(Q(settled_run_id__isnull=True) | Q(settled_run_id=run['id'])))


def settle_carries(company_id: str, run: dict, p: dict, employee_ids) -> int:
    """At this run's attendance lock: the carried days of its employees that have no record yet (or a stale one) are
    calculated, then locked, and belong to this run."""
    from . import completeness
    if run['run_type'] != RunType.REGULAR:
        return 0
    rows = list(_open_carries(company_id, run, p).filter(employee_id__in=list(employee_ids)).values_list('id', 'employee_id',
                                                                                                          'local_date'))
    windows: dict[str, tuple[str, str]] = {}
    for _, eid, d in rows:
        lo, hi = windows.get(str(eid), (d.isoformat(), d.isoformat()))
        windows[str(eid)] = (min(lo, d.isoformat()), max(hi, d.isoformat()))
    done = completeness.refresh_days(windows, 'payroll_carry') if windows else {'queued': 0}
    if done['queued']:
        raise ConflictError(f"{done['queued']} carried days of the previous period are not calculated yet. They are queued; "
                            'try again in a few minutes.')
    for _, eid, d in rows:
        latest_days().filter(employee_id=eid, local_date=d, locked_at__isnull=True).update(locked_at=Now())
    AttendanceCarry.objects.for_company(company_id).filter(pk__in=[r[0] for r in rows]).update(settled_run_id=run['id'])
    return len(rows)


def previous_lop(company_id: str, run: dict, p: dict, employee_id: str, no_absent_deduction: bool = False) -> dict | None:
    """The loss of pay of an employee's days carried from an earlier period, which this regular run deducts (as payroll
    counts it: runs.LOSS_OF_PAY, or LOSS_OF_PAY_NO_ABSENT for someone whose attendance rules say No Absent Deduction)."""
    from .runs import LOSS_OF_PAY, LOSS_OF_PAY_NO_ABSENT
    if run['run_type'] != RunType.REGULAR:
        return None
    dates = sorted(_open_carries(company_id, run, p).filter(employee_id=employee_id).values_list('local_date', flat=True))
    if not dates:
        return None
    lop = (latest_days().filter(employee_id=employee_id, local_date__in=dates)
           .aggregate(lop=LOSS_OF_PAY_NO_ABSENT if no_absent_deduction else LOSS_OF_PAY)['lop'] or Decimal(0))
    return {'days': lop, 'dates': [d.isoformat() for d in dates]}


def mark_settled(company_id: str, run_id: str) -> int:
    """A locked run has paid its carried days."""
    return (AttendanceCarry.objects.for_company(company_id).filter(settled_run_id=run_id, settled_at__isnull=True)
            .update(settled_at=Now()))


def relock(company_id: str, run: dict, p: dict) -> int:
    """Attendance locked again: every re-opened employee of the run is locked up to the cut-off."""
    n = 0
    for eid in AttendanceReopen.objects.for_company(company_id).filter(run_id=run['id'], relocked_at__isnull=True).values_list(
            'employee_id', flat=True):
        n += (latest_days().filter(employee_id=eid, local_date__range=(p['start_ad'], cutoff_of(p)), locked_at__isnull=True)
              .update(locked_at=Now()))
    AttendanceReopen.objects.for_company(company_id).filter(run_id=run['id'], relocked_at__isnull=True).update(relocked_at=Now())
    return n


# ---------------------------------------------------------------- re-opening one employee

def reopen(company_id: str, run: dict, p: dict, employee_id: str, reason: str, actor_id: str) -> dict:
    """Unlock one employee's days of the period (up to the cut-off) while the run is not locked, so a correction can
    change them; the days are queued for recalculation and the payslip needs calculating again."""
    from empora.attendance.service import enqueue_recompute
    reason = (reason or '').strip()
    if len(reason) < 3:
        raise ValidationError([{'path': ['reason'], 'message': 'Give a reason of at least 3 characters.'}])
    if run['locked_at'] or run['status'] == RunStatus.LOCKED:
        raise ConflictError('the run is locked; its attendance cannot be re-opened')
    if run['status'] not in REOPENABLE:
        raise ConflictError(f"the run is {run['status']}; re-open the pay run first, then its attendance")
    if not Employee.objects.for_company(company_id).filter(pk=employee_id).exists():
        raise NotFoundError('employee not found')
    lo, hi = p['start_ad'], cutoff_of(p)
    with transaction.atomic():
        if AttendanceReopen.objects.for_company(company_id).filter(run_id=run['id'], employee_id=employee_id,
                                                                   relocked_at__isnull=True).exists():
            raise ConflictError("this employee's attendance is already re-opened in this run")
        AttendanceReopen.objects.create(company_id=company_id, run_id=run['id'], employee_id=employee_id, reason=reason,
                                        reopened_by_id=actor_id)
        n = latest_days().filter(employee_id=employee_id, local_date__range=(lo, hi), locked_at__isnull=False).update(locked_at=None)
        for ps in Payslip.objects.for_company(company_id).filter(run_id=run['id'], employee_id=employee_id):
            ps.flags = list(dict.fromkeys([*(ps.flags or []), STALE_FLAG]))
            ps.save(update_fields=['flags'])
        if run['status'] == RunStatus.REVIEWED:
            (PayrollRun.objects.for_company(company_id).filter(pk=run['id'], status=RunStatus.REVIEWED)
             .update(status=RunStatus.COMPUTED, reviewed_at=None))
        audit('reopen_attendance', 'payroll_run', actor_id=actor_id, row_id=run['id'],
              after={'employeeId': str(employee_id), 'reason': reason, 'unlocked': n, 'from': lo, 'to': hi})
    enqueue_recompute([(str(employee_id), d.isoformat()) for d in days_of(_d(lo), _d(hi))], 'attendance_reopen')
    return {'reopened': True, 'unlocked': n}


# ---------------------------------------------------------------- the grid

def grid(company_id: str, run: dict, p: dict, emps: list[dict], *, penalty_days, lop_of) -> dict:
    """The day codes of the run's employees with their totals and status. `penalty_days(employee_id)` reads the
    late-arrival penalty days stored for the month; `lop_of(employee_id, from, to)` is payroll's loss of pay."""
    start, end, cutoff = _d(p['start_ad']), _d(p['end_ad']), _d(cutoff_of(p))
    ids = [str(e['id']) for e in emps]
    stored = {(str(r['employee_id']), r['local_date']): r for r in latest_days().filter(
        employee_id__in=ids, local_date__range=(start, end)).values('employee_id', 'local_date', 'status', 'flags', 'first_in',
                                                                   'locked_at')}
    codes = leave_codes(company_id, ids, start, end)
    reopened = set(AttendanceReopen.objects.for_company(company_id).filter(run_id=run['id'], relocked_at__isnull=True)
                   .values_list('employee_id', flat=True))
    reopened = {str(i) for i in reopened}
    period = list(days_of(start, end))
    rows = []
    for e in emps:
        eid = str(e['id'])
        lo = max(start, _d(e['join_date'])) if e.get('join_date') else start
        hi = min(end, _d(e['exit_date'])) if e.get('exit_date') else end
        sums = dict.fromkeys(TOTALS, ZERO)
        cells, locked_all = {}, True
        for d in period:
            if not (lo <= d <= hi):
                cells[d.isoformat()] = {'code': '', 'carried': False}
                continue
            v = stored.get((eid, d))
            code, shares = day_code(v, codes.get((eid, d)))
            carried = d > cutoff
            if not carried:
                for k in TOTALS:
                    sums[k] += shares[k]
                locked_all = locked_all and bool(v and v['locked_at'])
            cells[d.isoformat()] = {'code': code, 'carried': carried}
        ded = Decimal(str(penalty_days(eid) or 0))
        lop = Decimal(lop_of(eid, lo.isoformat(), min(hi, cutoff).isoformat())) if lo <= min(hi, cutoff) else Decimal(0)
        employed = (hi - lo).days + 1 if lo <= hi else 0
        status = 'reopened' if eid in reopened else ('locked' if locked_all and p.get('attendance_locked_at') else 'calculated')
        rows.append({'employee_id': eid, 'emp_code': e['emp_code'], 'name_en': e['name_en'], 'days': cells,
                     **{k: number(sums[k]) for k in TOTALS}, 'ded': number(ded),
                     'lop_days': number(lop + ded), 'paid_days': number(Decimal(employed) - lop - ded), 'status': status,
                     'carried': [d for d, c in cells.items() if c['carried']]})
    return {'period': {'id': p['id'], 'startAd': str(p['start_ad']), 'endAd': str(p['end_ad']), 'cutoff': cutoff.isoformat(),
                       'locked': bool(p.get('attendance_locked_at'))},
            'days': [d.isoformat() for d in period], 'rows': rows}
