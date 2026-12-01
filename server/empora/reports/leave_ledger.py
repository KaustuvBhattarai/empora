"""
RigoHR's leave ledger reports (LV-13), as four reports derived from the leave ledger:

- `leave-monthly` (Monthly Leave Balances): per employee and leave type for a BS month: opening, added, carry forward,
  used, adjusted, lapsed, encashed and closing balance;
- `leave-annual` (Annual Leave Balances): the same for a leave year (Shrawan to Ashadh), with the balance carried
  forward at its end;
- `leave-adjustments` (Leave Adjustment Report): each balance HR adjusted in a period, with the balance before, the
  adjustment, the balance after and the reason;
- `leave-log` (Leave Logs): every approved leave (and compensatory leave added) over a period, with the days it covers.

The columns come from the ledger's reasons (accrual, allocation and comp-off are "added"; usage and its cancellation
"used"; expiry "lapsed"; encashment "encashed"), so a month's closing is the next month's opening, and a leave year's
closing is its last month's closing, for every employee and type by construction. HR only.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds, fiscal_year, fiscal_year_of, ad_to_bs

from empora.core.clock import npt_today
from empora.core.errors import ValidationError
from empora.core.validation import IsoDateField
from empora.db.models import Employee, LeaveLedger, LeaveRequest, LeaveType

from .csv import Table, cols

R = LeaveLedger.Reason
ADDED = (R.ACCRUAL, R.ALLOCATION, R.COMP_OFF)
USED = (R.USAGE, R.CANCELLATION)
BUCKET = {**{r: 'added' for r in ADDED}, **{r: 'used' for r in USED}, R.ADJUSTMENT: 'adjusted', R.CARRY_FORWARD: 'carry',
          R.EXPIRY: 'lapsed', R.ENCASHMENT: 'encashed'}
TAKEN = ('used', 'lapsed', 'encashed')      # shown as positive amounts taken out of the balance
MOVES = ('added', 'carry', 'used', 'adjusted', 'lapsed', 'encashed')
ZERO = Decimal(0)


def _n(d) -> float:
    """A days figure to three places, as a number (an empty sum is 0)."""
    return float(Decimal(d or 0).quantize(Decimal('0.001')))


def monthly_fields(placement_fields: dict) -> dict:
    return {'bsYear': serializers.IntegerField(), 'bsMonth': serializers.IntegerField(min_value=1, max_value=12),
            'leaveTypeId': serializers.UUIDField(required=False), **placement_fields}


def annual_fields(placement_fields: dict) -> dict:
    return {'leaveYear': serializers.IntegerField(required=False, min_value=2000, max_value=2200),
            'leaveTypeId': serializers.UUIDField(required=False), **placement_fields}


def range_fields(placement_fields: dict) -> dict:
    return {'from': IsoDateField(), 'to': IsoDateField(), 'leaveTypeId': serializers.UUIDField(required=False),
            **placement_fields}


def _people(cid, q: dict, placed_in, start: date, end: date) -> list[dict]:
    qs = (Employee.objects.for_company(cid).filter(Q(join_date__isnull=True) | Q(join_date__lte=end))
          .filter(Q(exit_date__isnull=True) | Q(exit_date__gte=start))
          .filter(placed_in(cid, q, ref='pk', period=(start, end))))
    return list(qs.order_by('emp_code').values('id', 'emp_code', 'name_en'))


def _types(cid, q: dict) -> list[dict]:
    qs = LeaveType.objects.for_company(cid)
    if q.get('leaveTypeId'):
        qs = qs.filter(pk=q['leaveTypeId'])
    return list(qs.order_by('sort_order', 'code').values('id', 'code', 'name_en'))


def movements(cid, ids, start: date, end: date, type_ids=None) -> dict:
    """{(employee id, type id): {'opening', 'added', 'carry', 'used', 'adjusted', 'lapsed', 'encashed'}} of the ledger
    over [start, end]; the opening is everything before start."""
    qs = LeaveLedger.objects.for_company(cid).filter(employee_id__in=ids, effective_date__lte=end)
    if type_ids:
        qs = qs.filter(leave_type_id__in=type_ids)
    rows = (qs.values('employee_id', 'leave_type_id', 'reason')
            .annotate(before=Sum('delta_days', filter=Q(effective_date__lt=start)),
                      within=Sum('delta_days', filter=Q(effective_date__gte=start))).order_by())
    out: dict = {}
    for r in rows:
        m = out.setdefault((str(r['employee_id']), str(r['leave_type_id'])), dict.fromkeys(('opening', *MOVES), ZERO))
        m['opening'] += Decimal(r['before'] or 0)
        k = BUCKET[r['reason']]
        m[k] += Decimal(r['within'] or 0) * (-1 if k in TAKEN else 1)
    return out


def _period_table(cid, q, placed_in, start: date, end: date, name: str, *, annual: bool, bounds=None) -> Table:
    """`bounds`: {employee id: (first day, last day)} when each person has their own period (anniversary leave years); the
    people are then those whose own period overlaps their employment, and `start`/`end` only bound the search."""
    people = _people(cid, q, placed_in, start, end)
    types = _types(cid, q)
    if bounds is None:
        move = movements(cid, [e['id'] for e in people], start, end, [t['id'] for t in types])
    else:
        people = [e for e in people if str(e['id']) in bounds]
        move = {}
        groups: dict = {}
        for e in people:
            groups.setdefault(bounds[str(e['id'])], []).append(e['id'])
        for (s, e_), ids in groups.items():
            move.update(movements(cid, ids, s, e_, [t['id'] for t in types]))
    out = []
    totals = dict.fromkeys(('opening', *MOVES, 'closing'), ZERO)
    for e in people:
        for t in types:
            m = move.get((str(e['id']), str(t['id'])))
            if not m:
                continue
            signed = (m['opening'] + m['added'] + m['carry'] - m['used'] + m['adjusted'] - m['lapsed'] - m['encashed'])
            if signed == 0 and not any(m[k] for k in MOVES):
                continue
            row = {'emp_code': e['emp_code'], 'name_en': e['name_en'], 'leave_type': t['code'],
                   **{k: _n(m[k]) for k in ('opening', *MOVES)}, 'closing': _n(signed)}
            if annual:
                row['carry_forward'] = row['closing']
            for k in totals:
                totals[k] += Decimal(str(row[k]))
            out.append(row)
    out.append({'emp_code': 'Total', 'name_en': '', 'leave_type': '', **{k: _n(v) for k, v in totals.items()},
                **({'carry_forward': _n(totals['closing'])} if annual else {})})
    columns = [('emp_code', 'Emp code'), ('name_en', 'Name'), ('leave_type', 'Leave'), ('opening', 'Opening balance'),
               ('added', 'Added'), ('carry', 'Carry forward in/out'), ('used', 'Used'), ('adjusted', 'Adjusted'),
               ('lapsed', 'Lapsed'), ('encashed', 'Encashed'), ('closing', 'Closing balance')]
    if annual:
        columns.append(('carry_forward', 'Carry forward'))
    return Table(cols(*columns), out, name)


def monthly(cid, user, q: dict, *, placed_in) -> Table:
    b = bs_month_bounds(q['bsYear'], q['bsMonth'])
    return _period_table(cid, q, placed_in, date.fromisoformat(b['startAd']), date.fromisoformat(b['endAd']),
                         f"leave-monthly-{q['bsYear']}-{q['bsMonth']:02d}", annual=False)


def leave_year_bounds(year: int | None) -> tuple[date, date, int]:
    """The leave year starting in this BS year (default: the one running now): first and last AD day, start year."""
    fy = fiscal_year(year if year else fiscal_year_of(ad_to_bs(npt_today())).start_year)
    start = date.fromisoformat(fy.start_ad)
    return start, date.fromisoformat(fiscal_year(fy.start_year + 1).start_ad) - timedelta(days=1), fy.start_year


def employee_year_bounds(mode: str, join_date, year: int | None, today: date | None = None) -> tuple[date, date, int]:
    """One employee's leave year: (first day, last day, start year). Fiscal (Shrawan to Ashadh) for everyone, or, in an
    anniversary company, from the BS date they joined to the day before the next anniversary; someone without a joining
    date follows the fiscal year. `year` is the BS year the leave year starts in (default: the one running on `today`)."""
    from empora.leave.year_end import _bs_anniversary
    today = today or npt_today()
    if mode != 'anniversary' or not join_date:
        return leave_year_bounds(year)
    jb = ad_to_bs(join_date if isinstance(join_date, date) else date.fromisoformat(str(join_date)[:10]))
    if year is None:
        year = ad_to_bs(today).year
        if _bs_anniversary(jb, year) > today:
            year -= 1
    start = _bs_anniversary(jb, year)
    return start, _bs_anniversary(jb, year + 1) - timedelta(days=1), year


def annual(cid, user, q: dict, *, placed_in) -> Table:
    from empora.leave.year_end import leave_year_mode
    start, end, year = leave_year_bounds(q.get('leaveYear'))
    if leave_year_mode(cid) != 'anniversary':
        return _period_table(cid, q, placed_in, start, end, f'leave-annual-{year}', annual=True)
    # Anniversary leave years (the company's setting): each person's year runs from their joining anniversary, so the
    # period is theirs, not one Shrawan-to-Ashadh year for everyone. The year asked for is the BS year it starts in.
    wide_lo = date.fromisoformat(bs_month_bounds(year, 1)['startAd'])
    wide_hi = date.fromisoformat(bs_month_bounds(year + 1, 12)['endAd'])
    joined = dict(Employee.objects.for_company(cid).values_list('id', 'join_date'))
    bounds = {str(i): employee_year_bounds('anniversary', j, year, None)[:2] for i, j in joined.items()}
    return _period_table(cid, q, placed_in, wide_lo, wide_hi, f'leave-annual-{year}-anniversary', annual=True, bounds=bounds)


def _range(q: dict) -> tuple[date, date]:
    start, end = date.fromisoformat(str(q['from'])), date.fromisoformat(str(q['to']))
    if end < start:
        raise ValidationError([{'path': ['to'], 'message': 'The end date is before the start date.'}])
    return start, end


def adjustments(cid, user, q: dict, *, placed_in) -> Table:
    """Each HR adjustment, allocation or carry forward entered in the period, with the balance either side of it."""
    start, end = _range(q)
    people = {str(e['id']): e for e in _people(cid, q, placed_in, start, end)}
    types = {str(t['id']): t for t in _types(cid, q)}
    mine = (LeaveLedger.objects.for_company(cid).filter(employee_id__in=list(people), leave_type_id__in=list(types),
                                                         ref_type='hr_adjustment', effective_date__range=(start, end))
            .values_list('employee_id', 'leave_type_id').distinct())
    pairs = {(str(e), str(t)) for e, t in mine}
    out = []
    for emp_id, type_id in sorted(pairs, key=lambda p: (people[p[0]]['emp_code'], types[p[1]]['code'])):
        running = ZERO
        for r in (LeaveLedger.objects.for_company(cid).filter(employee_id=emp_id, leave_type_id=type_id, effective_date__lte=end)
                  .order_by('effective_date', 'posted_at', 'id')
                  .values('effective_date', 'delta_days', 'ref_type', 'note', 'posted_at', 'reason', posted_by_name=_by())):
            before = running
            running += Decimal(r['delta_days'])
            if r['ref_type'] == 'hr_adjustment' and r['effective_date'] >= start:
                out.append({'emp_code': people[emp_id]['emp_code'], 'name_en': people[emp_id]['name_en'],
                            'leave_type': types[type_id]['code'], 'effective_date': r['effective_date'], 'before': _n(before),
                            'adjusted': _n(r['delta_days']), 'after': _n(running), 'reason': r['note'] or '',
                            'by': r['posted_by_name'] or '', 'entered_at': r['posted_at']})
    out.sort(key=lambda r: (r['effective_date'], r['emp_code'], r['leave_type']))
    return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('leave_type', 'Leave'),
                      ('effective_date', 'Date', 'date'), ('before', 'Before'), ('adjusted', 'Adjusted'), ('after', 'After'),
                      ('reason', 'Reason'), ('by', 'Entered by')), out, f"leave-adjustments-{start}_{end}")


def _by():
    from django.db.models import F
    return F('posted_by__name')


def log(cid, user, q: dict, *, placed_in) -> Table:
    """Every approved leave over the period, and compensatory leave added, one row each, with the days it covers."""
    start, end = _range(q)
    qs = (LeaveRequest.all_kinds.for_company(cid).filter(status=LeaveRequest.Status.APPROVED, from_date__lte=end,
                                                         to_date__gte=start)
          .filter(placed_in(cid, q, on_ref='from_date')))
    if q.get('leaveTypeId'):
        qs = qs.filter(leave_type_id=q['leaveTypeId'])
    out = []
    for r in (qs.order_by('employee__emp_code', 'from_date')
              .values('employee__emp_code', 'employee__name_en', 'leave_type__code', 'from_date', 'to_date', 'days_requested',
                      'hours', 'kind', 'half_day', 'reason')):
        out.append({'emp_code': r['employee__emp_code'], 'name_en': r['employee__name_en'], 'leave_type': r['leave_type__code'],
                    'from_date': r['from_date'], 'to_date': r['to_date'], 'days': _n(r['days_requested']),
                    'hours': _n(r['hours']) if r['hours'] is not None else '',
                    'tag': 'Add' if r['kind'] == 'add' else 'Deduct', 'reason': r['reason'] or ''})
    return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('leave_type', 'Leave'), ('tag', 'Add or deduct'),
                      ('from_date', 'From', 'date'), ('to_date', 'To', 'date'), ('days', 'Days'), ('hours', 'Hours'),
                      ('reason', 'Reason')), out, f"leave-log-{start}_{end}")
