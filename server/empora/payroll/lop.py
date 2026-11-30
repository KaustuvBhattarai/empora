"""
Loss of pay, split the way Rigo's Attendance Deduction Amount shows it (docs/rigo-parity/09-payroll-reports.md PR-18).

A payslip's loss-of-pay days (payslip.lop_days) are absences, half days and unpaid leave from attendance, plus the
unpaid days of an applied late penalty and, where the company does not pay them, working days with nothing scheduled.
`lop_detail` keeps them apart with their dates; the run stores it with each payslip that loses pay (inputs_snapshot
'lop'), and the report works it out again for payslips calculated before that.

`deduction` is what the payslip's lines lost to those days: each head prorated for days paid is worth what it would pay
for the days employed, less what it paid (a head prorated only for days employed loses nothing to unpaid leave).
"""
from __future__ import annotations

from decimal import Decimal, localcontext

from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce

from engines.payroll.compute import payable_fraction
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.bsdate import bs_month_day
from empora.db.models import AttendanceDay, LeaveRequest

from .queries import latest_days

Day = AttendanceDay.Status
HALF, ONE = Decimal('0.5'), Decimal('1')


def _kinds(flags) -> set[str]:
    return {f.get('kind') for f in (flags or []) if isinstance(f, dict)}


def lop_detail(employee_id: str, from_: str, to: str, *, penalty: Decimal = Decimal('0'),
               unscheduled: Decimal = Decimal('0')) -> dict:
    """{'absent': [[iso, days]], 'unpaidLeave': [[iso, days]], 'penalty', 'unscheduled': [iso]} for [from, to]: the
    same days LOSS_OF_PAY counts (runs.py), each kind on its own. `unscheduled` is the unscheduled days deducted (0 where
    the company pays them)."""
    absent: list[list] = []
    leave: list[list] = []
    unscheduled_dates: list[str] = []
    for r in (latest_days().filter(employee_id=employee_id, local_date__range=(from_, to)).order_by('local_date')
              .values('local_date', 'status', 'flags')):
        day, kinds, status = r['local_date'].isoformat(), _kinds(r['flags']), r['status']
        if status == Day.ABSENT and 'HalfDayLeave' in kinds:
            # Half a day on leave, the other half absent: the leave half is lost too when the leave is unpaid.
            absent.append([day, HALF])
            if 'UnpaidLeave' in kinds:
                leave.append([day, HALF])
        elif status == Day.ABSENT:
            absent.append([day, ONE])
        elif status == Day.HALF_DAY:
            absent.append([day, HALF])
        elif status == Day.ON_LEAVE and 'UnpaidLeave' in kinds:
            leave.append([day, ONE])
        elif status == Day.HALF_DAY_LEAVE and 'UnpaidLeave' in kinds:
            leave.append([day, HALF])
        elif status in (Day.WEEKLY_OFF, Day.HOLIDAY) and 'UnpaidDayOff' in kinds:
            leave.append([day, ONE])
        elif status == Day.UNSCHEDULED and unscheduled > 0:
            unscheduled_dates.append(day)
    # Unpaid leave taken by the hour (LV-5): its fraction of a day.
    # Tenancy: one employee of a payslip already read for the company.
    for h in (LeaveRequest.objects.filter(employee_id=employee_id, status=LeaveRequest.Status.APPROVED, from_time__isnull=False,
                                          leave_type__paid=False, from_date__range=(from_, to))
              .values('from_date').annotate(d=Coalesce(Sum('days_requested'), Value(Decimal('0')), output_field=DecimalField()))):
        leave.append([h['from_date'].isoformat(), h['d']])
    return {'absent': [[d, to_fixed(D(n), 2)] for d, n in absent], 'unpaidLeave': [[d, to_fixed(D(n), 2)] for d, n in sorted(leave)],
            'penalty': to_fixed(D(penalty), 2), 'unscheduled': unscheduled_dates[:int(unscheduled)] if unscheduled else []}


def lop_detail_in(employee_id: str, spans: list[tuple[str, str]], *, penalty: Decimal = Decimal('0'),
                  unscheduled: Decimal = Decimal('0')) -> dict:
    """lop_detail over several [from, to] spans: the days paid up to the attendance cut-off (a pay stop leaves gaps) and
    the days carried in from the previous period."""
    if len(spans) == 1:
        return lop_detail(employee_id, *spans[0], penalty=penalty, unscheduled=unscheduled)
    absent, leave, dates = [], [], []
    for a, b in spans:
        d = lop_detail(employee_id, str(a), str(b), unscheduled=unscheduled)
        absent += d['absent']
        leave += d['unpaidLeave']
        dates += d['unscheduled']
    return {'absent': sorted(absent), 'unpaidLeave': sorted(leave), 'penalty': to_fixed(D(penalty), 2),
            'unscheduled': sorted(dates)[:int(unscheduled)] if unscheduled else []}


def _md(iso: str) -> str:
    """Rigo's date in the Details columns: the BS month and day, "6/14"."""
    b, _ = bs_month_day(iso)
    return f'{b.month}/{b.day}' if b else iso


def split_days(detail: dict) -> dict:
    """Absent (absences, half days, unscheduled days deducted and late-penalty days) and unpaid-leave days, with their
    dates as Rigo lists them."""
    absent = sum((D(n) for _, n in detail.get('absent', [])), D(0)) + D(len(detail.get('unscheduled', []))) + D(detail.get('penalty') or 0)
    leave = sum((D(n) for _, n in detail.get('unpaidLeave', [])), D(0))
    abs_dates = [(_md(d) if D(n) == ONE else f'{_md(d)} (half)') for d, n in detail.get('absent', [])]
    abs_dates += [f'{_md(d)} (unscheduled)' for d in detail.get('unscheduled', [])]
    if D(detail.get('penalty') or 0) > 0:
        abs_dates.append(f"late penalty {to_fixed(D(detail['penalty']), 2).rstrip('0').rstrip('.')}")
    leave_dates = [(_md(d) if D(n) == ONE else f'{_md(d)} ({to_fixed(D(n), 2).rstrip("0").rstrip(".")})') for d, n in detail.get('unpaidLeave', [])]
    return {'absent': absent, 'absentDates': ', '.join(abs_dates), 'leave': leave, 'leaveDates': ', '.join(leave_dates)}


def deduction(lines: list[dict], *, days_in_month: int, basis: str, employed_days: Decimal | None) -> tuple[Decimal, Decimal]:
    """(salary for deduction, deduction): the full amounts of the heads that lose pay for unpaid days, and what they
    lost. `lines` are payslip lines with 'amount' and 'basis'."""
    salary, lost = D(0), D(0)
    with localcontext(ENGINE_CONTEXT):
        employed = D(employed_days) if employed_days is not None else D(days_in_month)
        service = payable_fraction(employed, days_in_month, basis, employed)
        for ln in lines:
            p = (ln.get('basis') or {}).get('prorated')
            if not p or p.get('fraction') == 'days employed':
                continue
            full, paid = D(p['from']), D(ln['amount'])
            salary += full
            worth = full if p.get('fraction') == 'unpaid leave' else (full * service).quantize(Decimal('0.01'))
            lost += max(D(0), worth - paid)
    return salary, lost


__all__ = ['deduction', 'lop_detail', 'split_days']
