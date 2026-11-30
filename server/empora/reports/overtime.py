"""
Rigo's Overtime Summary (PP-24): Overtime Details by OT date or by payroll period, posted or not posted, with filters;
and the Summary by month, branch and department (employees, OT hours, OT amount).

- Details (report 'ot'): each overtime slip with its type, detected and approved hours, state, whether it is posted
  (paid by a locked pay run) and in which payroll month, and, for HR, its amount. `view=date` takes the OT dates
  (from, to); `view=period` the slips posted in a payroll month (bsYear, bsMonth). `posted` = all, posted or
  not_posted; `otTypeId`; branch and department (as on the OT date).
- Summary (report 'ot-summary'): the same slips grouped by BS month (the payroll month they were posted in with
  `view=period`, the default; the OT date's month with `view=date`), branch and department: employees, approved OT
  hours and, for HR, the amount. Its hours are the details' approved hours for the same filters.

The amount of a posted slip comes from the payslip that paid it: the payslip's OT line (and the earnings overtime types
post to, ot/types.py) shared among the slips it paid, in proportion to minutes × rate (minutes for a typed slip), the
last slip taking the rounding. The amounts of a month's slips therefore add up to the OT lines of that month's locked
payslips. A slip not posted has no amount yet.

Public interface: OtQuery, SummaryQuery, details(user, cid, query, team_q), summary(user, cid, query, team_q),
slip_amounts(cid, payslip_ids)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import F, OuterRef, Q, Subquery
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.core.auth import AuthUser, has_role
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import EmployeeAssignment, OtSlip, Payslip, PayslipLine

from .csv import Table, cols, hours

CENT = Decimal('0.01')


def _fields(extra: dict) -> dict:
    return {'format': serializers.ChoiceField(('json', 'csv'), required=False),
            'branchId': serializers.UUIDField(required=False), 'orgUnitId': serializers.UUIDField(required=False),
            'otTypeId': serializers.UUIDField(required=False),
            'posted': serializers.ChoiceField(('all', 'posted', 'not_posted'), default='all'),
            'bsYear': serializers.IntegerField(min_value=2000, max_value=2200, required=False),
            'bsMonth': serializers.IntegerField(min_value=1, max_value=12, required=False), **extra}


OtQuery = type('OtQuery', (serializers.Serializer,), _fields({
    'from': IsoDateField(required=False), 'to': IsoDateField(required=False),
    'view': serializers.ChoiceField(('date', 'period'), default='date')}))
SummaryQuery = type('OtSummaryQuery', (serializers.Serializer,), _fields({
    'view': serializers.ChoiceField(('period', 'date'), default='period')}))


def _place(cid: str, path: str) -> Subquery:
    return Subquery(EmployeeAssignment.objects.for_company(cid)
                    .filter(employee=OuterRef('employee_id'), valid__contains=OuterRef('local_date')).values(path)[:1])


def _bs_range(bs_year: int, bs_month: int | None) -> tuple[str, str]:
    if bs_month:
        b = bs_month_bounds(bs_year, bs_month)
        return b['startAd'], b['endAd']
    return bs_month_bounds(bs_year, 1)['startAd'], bs_month_bounds(bs_year, 12)['endAd']


def _slips(cid: str, q: dict, team_q: Q):
    """The slips the query names, with their placement on the OT date and the payroll month that paid them."""
    from .service import placed_in
    qs = OtSlip.objects.for_company(cid).filter(team_q).filter(placed_in(cid, q, on_ref='local_date'))
    if q['view'] == 'period':
        if not q.get('bsYear'):
            raise BadRequestError('bsYear required', {'fields': {'bsYear': 'Required'}})
        qs = qs.filter(status=OtSlip.Status.POSTED, posted_payslip_id__isnull=False)
        period = Payslip.objects.for_company(cid).filter(pk=OuterRef('posted_payslip_id'))
        qs = qs.annotate(pay_year=Subquery(period.values('run__period__bs_year')[:1]),
                         pay_month=Subquery(period.values('run__period__bs_month')[:1])).filter(pay_year=q['bsYear'])
        if q.get('bsMonth'):
            qs = qs.filter(pay_month=q['bsMonth'])
    else:
        if q.get('from') and q.get('to'):
            start, end = q['from'], q['to']
        elif q.get('bsYear'):
            start, end = _bs_range(q['bsYear'], q.get('bsMonth'))
        else:
            raise BadRequestError('from and to, or bsYear, required', {'fields': {'from': 'Required'}})
        qs = qs.filter(local_date__range=(start, end))
        period = Payslip.objects.for_company(cid).filter(pk=OuterRef('posted_payslip_id'))
        qs = qs.annotate(pay_year=Subquery(period.values('run__period__bs_year')[:1]),
                         pay_month=Subquery(period.values('run__period__bs_month')[:1]))
    if q['posted'] == 'posted':
        qs = qs.filter(status=OtSlip.Status.POSTED)
    elif q['posted'] == 'not_posted':
        qs = qs.exclude(status=OtSlip.Status.POSTED)
    from empora.db.models import OtRequest
    request_type = (OtRequest.objects.for_company(cid)
                    .filter(employee_id=OuterRef('employee_id'), local_date=OuterRef('local_date'),
                            status=OtRequest.Status.APPROVED, ot_type__isnull=False)
                    .order_by('-created_at'))
    qs = qs.annotate(type_id=Subquery(request_type.values('ot_type_id')[:1]),
                     type_name=Subquery(request_type.values('ot_type__name')[:1]))
    if q.get('otTypeId'):
        qs = qs.filter(Q(type_id=q['otTypeId']) | Q(type_id__isnull=True, auto_ot_type_id=q['otTypeId']))
    return (qs.annotate(emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                        branch=_place(cid, 'branch__name_en'), department=_place(cid, 'org_unit__name_en'))
            .order_by('local_date', 'employee__emp_code')
            .values('id', 'employee_id', 'emp_code', 'name_en', 'branch', 'department', 'local_date', 'day_type',
                    'detected_min', 'approved_min', 'multiplier', 'status', 'posted_payslip_id', 'pay_year', 'pay_month',
                    'type_id', 'type_name', 'auto_ot_type_id', 'auto_ot_type__name'))


def _share(total: Decimal, weights: list[tuple[str, Decimal]]) -> dict[str, Decimal]:
    """`total` shared in proportion to the weights, in paisa; the last takes the rounding."""
    s = sum(w for _, w in weights)
    if not weights or not s:
        return {i: Decimal(0) for i, _ in weights}
    out, acc = {}, Decimal(0)
    for i, w in weights[:-1]:
        out[i] = (total * w / s).quantize(CENT, ROUND_HALF_UP)
        acc += out[i]
    out[weights[-1][0]] = total - acc
    return out


def slip_amounts(cid: str, payslip_ids) -> dict[str, Decimal]:
    """The amount each slip a payslip paid comes to: its share of the payslip's OT line, or of its type's amount."""
    ids = [p for p in set(payslip_ids) if p]
    if not ids:
        return {}
    ot_line = defaultdict(Decimal)
    for pid, amount in (PayslipLine.objects.for_company(cid).filter(payslip_id__in=ids, component_code='OT')
                        .values_list('payslip_id', 'amount')):
        ot_line[str(pid)] += amount
    snaps = list(Payslip.objects.for_company(cid).filter(pk__in=ids).values_list('id', 'inputs_snapshot'))
    slip_ids = [sl['id'] for _, snap in snaps for sl in (snap or {}).get('otSlips') or []]
    rates = {str(i): Decimal(m or 1) for i, m in OtSlip.objects.for_company(cid).filter(pk__in=slip_ids)
             .values_list('id', 'multiplier')}
    out: dict[str, Decimal] = {}
    for pid, snap in snaps:
        snap = snap or {}
        slips = snap.get('otSlips') or []
        typed = snap.get('otTypes') or []
        on_ot = sum((Decimal(t['amount']) for t in typed if t['code'] == 'OT'), Decimal(0))
        plain = [(sl['id'], Decimal(sl['min']) * rates.get(sl['id'], Decimal(1))) for sl in slips if not sl.get('otTypeId')]
        out.update(_share(ot_line[str(pid)] - on_ot, plain))
        for t in typed:
            mine = [(sl['id'], Decimal(sl['min'])) for sl in slips if sl.get('otTypeId') == t['otTypeId']]
            out.update(_share(Decimal(t['amount']), mine))
    return out


def _month(y, m) -> str:
    return bs_month_name(y, m) if y and m else ''


def details(user: AuthUser, cid: str, query: dict, team_q: Q) -> Table:
    q = plain(validate(OtQuery, query))
    rows = list(_slips(cid, q, team_q))
    hr = has_role(user, 'hr')
    amounts = slip_amounts(cid, [r['posted_payslip_id'] for r in rows if r['status'] == OtSlip.Status.POSTED]) if hr else {}
    out = []
    for r in rows:
        posted = r['status'] == OtSlip.Status.POSTED
        out.append({'emp_code': r['emp_code'], 'name_en': r['name_en'], 'branch': r['branch'] or '',
                    'department': r['department'] or '', 'local_date': r['local_date'], 'day_type': r['day_type'],
                    'ot_type': r['type_name'] or r['auto_ot_type__name'] or '',
                    'detected_min': r['detected_min'], 'approved_min': r['approved_min'], 'multiplier': r['multiplier'],
                    'detected_hours': hours(r['detected_min']), 'approved_hours': hours(r['approved_min']),
                    'status': r['status'], 'posted': 'Posted' if posted else 'Not posted',
                    'payroll_month': _month(r['pay_year'], r['pay_month']) if posted else '',
                    **({'amount': str(amounts.get(str(r['id']), Decimal(0))) if posted else ''} if hr else {})})
    columns = [('emp_code', 'Emp code'), ('name_en', 'Name'), ('branch', 'Branch'), ('department', 'Department'),
               ('local_date', 'Date'), ('day_type', 'Day type'), ('ot_type', 'Overtime type'),
               ('detected_hours', 'Detected (h)'), ('approved_hours', 'Approved (h)'), ('multiplier', 'Rate'),
               ('status', 'Status'), ('posted', 'Posted'), ('payroll_month', 'Payroll month')]
    if hr:
        columns.append(('amount', 'Amount'))
    name = (f"ot-{q['from']}_{q['to']}" if q['view'] == 'date' and q.get('from')
            else f"ot-{q.get('bsYear')}{'-%02d' % q['bsMonth'] if q.get('bsMonth') else ''}")
    return Table(cols(*columns), out, name)


def summary(user: AuthUser, cid: str, query: dict, team_q: Q) -> Table:
    q = plain(validate(SummaryQuery, query))
    if not q.get('bsYear'):
        raise BadRequestError('bsYear required', {'fields': {'bsYear': 'Required'}})
    rows = list(_slips(cid, q, team_q))
    hr = has_role(user, 'hr')
    amounts = slip_amounts(cid, [r['posted_payslip_id'] for r in rows if r['status'] == OtSlip.Status.POSTED]) if hr else {}
    bs_of: dict[date, tuple[int, int]] = {}
    groups: dict[tuple, dict] = {}
    for r in rows:
        if q['view'] == 'period':
            y, m = r['pay_year'], r['pay_month']
        else:
            if r['local_date'] not in bs_of:
                b = ad_to_bs(r['local_date'])
                bs_of[r['local_date']] = (b.year, b.month)
            y, m = bs_of[r['local_date']]
        key = (y, m, r['branch'] or '', r['department'] or '')
        g = groups.setdefault(key, {'people': set(), 'min': 0, 'amount': Decimal(0)})
        g['people'].add(r['employee_id'])
        g['min'] += r['approved_min'] or 0
        g['amount'] += amounts.get(str(r['id']), Decimal(0))
    out = []
    for (y, m, branch, dept), g in sorted(groups.items()):
        out.append({'bs_year': y, 'bs_month': m, 'month': _month(y, m), 'branch': branch, 'department': dept,
                    'employees': len(g['people']), 'ot_min': g['min'], 'ot_hours': hours(g['min']),
                    **({'amount': str(g['amount'])} if hr else {})})
    columns = [('month', 'Month'), ('branch', 'Branch'), ('department', 'Department'), ('employees', 'Employees'),
               ('ot_hours', 'OT hours')]
    if hr:
        columns.append(('amount', 'OT amount'))
    return Table(cols(*columns), out, f"ot-summary-{q['bsYear']}{'-%02d' % q['bsMonth'] if q.get('bsMonth') else ''}")
