"""
Leave encashment reports (PR-6), as RigoHR's Annual Pay Reports have them:

- Leave estimated liability: what each encashable balance would pay at the year end and if the person left on the date,
  from one rule (leave/encashment.py for the days, engines.payroll.encashment for days × salary ÷ divisor), so the
  final settlement, this report and the HR leave-balances report agree to the paisa (B23). Overdrawn balances stay as
  negative rows and count in the totals, as in RigoHR. A type never paid out at year end shows no year-end figures.
- Leave encashed: every leave type a locked settlement paid, from the encashment rows posted to the leave ledger at
  lock, and the year-end encashment a locked run paid (its leave_encashment lines, LV-3), with the salary, divisor and
  amount of the payslip's LEAVE_ENCASH line.

Both take the report filters of report_scope.py (branch and department now; PR-11 later).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.db.models.fields.json import KT
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN, ad_to_bs, bs_month_bounds, fiscal_year, fiscal_year_of
from engines.payroll.encashment import encashment_amount, encashment_divisor
from engines.payroll.numeric import to_fixed

from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.validation import IsoDateField, validate
from empora.db.models import Employee, LeaveEncashment, LeaveLedger, LeaveType, PayslipLine, SalaryAssignment
from empora.leave.encashment import CAP_FIELDS, caps, exit_days, year_end_days

from .report_scope import ScopeIn, beyond_placement, people_on, scope_filter
from .runs import payroll_policy
from .queries import department_on


def _format():
    return serializers.ChoiceField(('json', 'csv'), default='json')


class LiabilityQueryIn(ScopeIn):
    asOf = IsoDateField(required=False)
    bsYear = serializers.IntegerField(min_value=2070, max_value=2200, required=False)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12, required=False)
    leaveTypeId = serializers.UUIDField(required=False)
    format = _format()


class EncashmentsQueryIn(ScopeIn):
    bsYear = serializers.IntegerField(min_value=2070, max_value=2200, required=False)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12, required=False)
    leaveTypeId = serializers.UUIDField(required=False)
    format = _format()


def _require_hr(user: AuthUser) -> None:
    from .compliance import _require_hr as require
    require(user)


def _days(v) -> str:
    return to_fixed(Decimal(v), 3) if v is not None else ''


def _money(v) -> str:
    return to_fixed(v, 2) if v is not None else ''


def divisor_on(company_id: str, on: str) -> int | float:
    """The company's encashment divisor for the BS month that contains `on`."""
    bs = ad_to_bs(on)
    return encashment_divisor(payroll_policy(company_id)['encashmentDivisor'], bs_month_bounds(bs.year, bs.month)['days'])


def basic_on(company_id: str, on: date, employee_ref: str = 'employee_id'):
    """The monthly basic of the salary assignment covering `on` (RigoHR: "Calculate leave encashment based on Basic
    Salary")."""
    return (SalaryAssignment.objects.for_company(company_id).filter(employee_id=OuterRef(employee_ref), valid__contains=on)
            .values(b=KT('base_amounts__BASIC'))[:1])


# ---------------------------------------------------------------- liability

LIABILITY_COLUMNS = [
    {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'Code'}, {'key': 'department', 'header': 'Department'},
    {'key': 'leaveType', 'header': 'Leave'}, {'key': 'salary', 'header': 'Salary for leave encashment'},
    {'key': 'balance', 'header': 'Balance (days)'},
    {'key': 'yearEndDays', 'header': 'Encashable days (year end)'}, {'key': 'exitDays', 'header': 'Encashable days (on exit)'},
    {'key': 'yearEndAmount', 'header': 'Estimated pay (year end)'}, {'key': 'exitAmount', 'header': 'Estimated pay (on exit)'},
    {'key': 'note', 'header': 'Note'},
]


def liability_rows(company_id: str, as_of: str, q: dict | None = None) -> list[dict]:
    """One row per employee and encashable leave type with a balance on `as_of` (negatives kept)."""
    q = q or {}
    on = date.fromisoformat(as_of)
    divisor = divisor_on(company_id, as_of)
    qs = (LeaveLedger.objects.for_company(company_id)
          .filter(Q(employee__exit_date__isnull=True) | Q(employee__exit_date__gte=as_of), effective_date__lte=as_of,
                  leave_type__encashable=True, employee__status=Employee.Status.ACTIVE)
          .filter(scope_filter(company_id, q, on=on))
          .filter(people_on(company_id, {k: v for k, v in q.items() if k not in ('branchId', 'orgUnitId')}, on)))
    if q.get('leaveTypeId'):
        qs = qs.filter(leave_type_id=q['leaveTypeId'])
    r = (qs.values('employee_id', 'leave_type_id', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                   leave_name=F('leave_type__name_en'), leave_order=F('leave_type__sort_order'),
                   **{f'cap_{f}': F(f'leave_type__{f}') for f in CAP_FIELDS})
         .annotate(balance=Sum('delta_days')).exclude(balance=0)
         .annotate(department=department_on(on, 'employee_id'), basic=Subquery(basic_on(company_id, on)))
         .order_by('emp_code', 'leave_order'))
    out = []
    for row in r:
        c = caps({f: row[f'cap_{f}'] for f in CAP_FIELDS})
        ye, ex = year_end_days(row['balance'], c), exit_days(row['balance'], c)
        basic = row['basic']
        out.append({
            'employeeId': str(row['employee_id']), 'leaveTypeId': str(row['leave_type_id']),
            'name': row['name_en'], 'empCode': row['emp_code'], 'department': row['department'] or 'No department',
            'leaveType': row['leave_name'], 'salary': _money(Decimal(basic)) if basic else '', 'balance': _days(row['balance']),
            'yearEndDays': _days(ye), 'exitDays': _days(ex),
            'yearEndAmount': _money(encashment_amount(ye, basic, divisor)) if basic and ye is not None else '',
            'exitAmount': _money(encashment_amount(ex, basic, divisor)) if basic and ex is not None else '',
            'note': '' if basic else 'no salary on this date',
        })
    return out


def _as_of(qy: dict) -> str:
    if qy.get('asOf'):
        return qy['asOf']
    if qy.get('bsYear') and qy.get('bsMonth'):
        return str(bs_month_bounds(qy['bsYear'], qy['bsMonth'])['endAd'])
    return npt_today().isoformat()


def leave_liability(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/leave-liability: the leave estimated liability on a date (or at the end of a BS month)."""
    _require_hr(user)
    qy = validate(LiabilityQueryIn, query)
    company_id = company_id_of(user)
    as_of = _as_of(qy)
    out = liability_rows(company_id, as_of, qy)
    total_ye, total_ex = Decimal(0), Decimal(0)
    by_dep: dict[str, Decimal] = defaultdict(Decimal)
    for o in out:
        total_ye += Decimal(o['yearEndAmount'] or 0)
        total_ex += Decimal(o['exitAmount'] or 0)
        by_dep[o['department']] += Decimal(o['exitAmount'] or 0)
    by_department = sorted(({'department': k, 'amount': _money(v)} for k, v in by_dep.items()), key=lambda d: Decimal(d['amount']),
                           reverse=True)
    return {'format': qy['format'], 'filename': f'leave-liability-{as_of}', 'columns': LIABILITY_COLUMNS, 'rows': out,
            'asOf': as_of, 'divisor': divisor_on(company_id, as_of), 'total': _money(total_ex), 'totalYearEnd': _money(total_ye),
            'byDepartment': by_department}


# ---------------------------------------------------------------- leave encashed

ENCASHED_COLUMNS = [
    {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'Code'}, {'key': 'leaveType', 'header': 'Leave'},
    {'key': 'paidFor', 'header': 'Paid for'}, {'key': 'paymentMonth', 'header': 'Payment month'}, {'key': 'salary', 'header': 'Salary for leave encashment'},
    {'key': 'leaveDays', 'header': 'Leave days'}, {'key': 'encashedDays', 'header': 'Encashed days'},
    {'key': 'amount', 'header': 'Amount'},
]


def _month_window(qy: dict) -> tuple[str, str, str]:
    """(from, to, label) of the payment months asked for: one BS month, the fiscal year starting in bsYear, or the
    current fiscal year."""
    if qy.get('bsYear') and qy.get('bsMonth'):
        b = bs_month_bounds(qy['bsYear'], qy['bsMonth'])
        return str(b['startAd']), str(b['endAd']), f"{qy['bsYear']}-{qy['bsMonth']:02d}"
    fy = fiscal_year(qy['bsYear']) if qy.get('bsYear') else fiscal_year_of(ad_to_bs(npt_today().isoformat()))
    return fy.start_ad, fy.end_ad, f'FY{fy.start_year}'


def encashed_rows(company_id: str, start_ad: str, end_ad: str, q: dict | None = None) -> list[dict]:
    """Leave paid by locked runs whose period starts in [start_ad, end_ad]: settlements (the encashment rows their lock
    posted) and year-end encashment (the lines a run paid, LV-3); one row per payslip, type and source. The amounts add
    up to the payslip's LEAVE_ENCASH line (each item's share by its days, any rounding left on the last), and are
    shared out before the leave type filter, so a filtered row keeps its own share."""
    from empora.db.models import Payslip
    from .settlement import ENCASHMENT_REF
    q = q or {}
    ledger = list(LeaveLedger.objects.for_company(company_id)
                  .filter(reason=LeaveLedger.Reason.ENCASHMENT, ref_type=ENCASHMENT_REF)
                  .values('ref_id', 'leave_type_id', 'delta_days', leave_name=F('leave_type__name_en'),
                          leave_order=F('leave_type__sort_order')))
    by_slip: dict[str, list[dict]] = defaultdict(list)
    for r in ledger:
        by_slip[str(r['ref_id'])].append({**r, 'days': -Decimal(r['delta_days']), 'yearEnd': None})
    for r in (LeaveEncashment.objects.for_company(company_id).filter(status=LeaveEncashment.Status.PAID, payslip__isnull=False)
              .values('payslip_id', 'leave_type_id', 'days', 'balance', 'year_end', leave_name=F('leave_type__name_en'),
                      leave_order=F('leave_type__sort_order'))):
        by_slip[str(r['payslip_id'])].append({**r, 'yearEnd': r['year_end']})
    if not by_slip:
        return []
    slips = (beyond_placement(company_id, Payslip.objects.for_company(company_id)
                              .filter(pk__in=list(by_slip), run__locked_at__isnull=False, run__period__start_ad__gte=start_ad,
                                      run__period__start_ad__lte=end_ad)
                              .filter(scope_filter(company_id, q, period=(start_ad, end_ad))), q, end_ad)
             .values('id', 'employee_id', 'inputs_snapshot', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                     bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'))
             .order_by('run__period__start_ad', 'employee__emp_code'))
    lines = {str(pid): (amount, basis) for pid, amount, basis in
             PayslipLine.objects.for_company(company_id).filter(payslip_id__in=list(by_slip), component_code='LEAVE_ENCASH')
             .values_list('payslip_id', 'amount', 'basis')}
    out = []
    for s in slips:
        pid = str(s['id'])
        amount, basis = lines.get(pid, (Decimal(0), {}))
        basis = basis or {}
        salary, divisor = basis.get('lastBasic'), basis.get('divisor')
        balances = {i['leaveTypeId']: i.get('balance', i.get('days')) for i in (s['inputs_snapshot'] or {}).get('encashment') or []}
        items = sorted(by_slip[pid], key=lambda r: (r['yearEnd'] is None, r['leave_order'], r['leave_name']))
        paid = Decimal(0)
        for i, r in enumerate(items):
            days = Decimal(r['days'])
            if i == len(items) - 1:
                share = Decimal(amount) - paid
            else:
                share = encashment_amount(days, salary, divisor) if salary and divisor else Decimal(0)
                paid += share
            if q.get('leaveTypeId') and str(r['leave_type_id']) != str(q['leaveTypeId']):
                continue
            leave_days = r['balance'] if r['yearEnd'] else balances.get(str(r['leave_type_id']), days)
            out.append({'employeeId': str(s['employee_id']), 'payslipId': pid, 'name': s['name_en'], 'empCode': s['emp_code'],
                        'leaveType': r['leave_name'], 'paymentMonth': f"{BS_MONTH_NAMES_EN[s['bs_month'] - 1]} {s['bs_year']}",
                        'bsYear': s['bs_year'], 'bsMonth': s['bs_month'],
                        'kind': 'year_end' if r['yearEnd'] else 'separation', 'paidFor': 'Year end' if r['yearEnd'] else 'Leaving',
                        'yearEnd': r['yearEnd'].isoformat() if r['yearEnd'] else None,
                        'salary': _money(Decimal(salary)) if salary else '', 'divisor': divisor,
                        'leaveDays': _days(leave_days), 'encashedDays': _days(days),
                        'amount': _money(share)})
    return out


def leave_encashments(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/leave-encashments: RigoHR's Leave Encashment Details."""
    _require_hr(user)
    qy = validate(EncashmentsQueryIn, query)
    company_id = company_id_of(user)
    start, end, label = _month_window(qy)
    out = encashed_rows(company_id, start, end, qy)
    total = sum((Decimal(o['amount']) for o in out), Decimal(0))
    return {'format': qy['format'], 'filename': f'leave-encashed-{label}', 'columns': ENCASHED_COLUMNS, 'rows': out,
            'from': start, 'to': end, 'total': _money(total)}


def leave_type_choices(company_id: str) -> list[dict]:
    """Encashable leave types, for the report pickers."""
    return [{'id': str(i), 'name': n} for i, n in LeaveType.objects.for_company(company_id).filter(encashable=True)
            .order_by('sort_order', 'code').values_list('id', 'name_en')]
