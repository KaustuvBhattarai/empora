"""
Current leave balances (LV-12, RigoHR's Current Leave Balances): the grid of employees by leave type, one employee's
year summary for a leave year, and the leave log with a running balance.

One definition of a balance everywhere (the leave service, this page and the report builder): the ledger sum.
Leave approved for a later day is already in the ledger (it posts on approval, dated its first day), so:

- `today`   the balance with only what is dated on or before the day asked (the default is today);
- `after`   the balance after booked leave: every ledger row, future-dated ones included (what the leave service
            and the leave page call the balance, and what an employee can still take);
- `booked`  the days of approved leave ahead (today less after);
- `pending` days held by requests still waiting for approval.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum

from engines.bs_calendar import ad_to_bs

from empora.core.auth import AuthUser, has_module
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError
from empora.core.scoping import as_uuid
from empora.db.models import Employee, LeaveLedger, LeaveRequest, LeaveType
from empora.reports.csv import Table, cols
from empora.workflow.service import assert_manages

R = LeaveLedger.Reason
ZERO = Decimal(0)
ADDED = (R.ACCRUAL, R.ALLOCATION, R.COMP_OFF)


def _n(d) -> float:
    return float(Decimal(d or 0).quantize(Decimal('0.001')))


def _needs_hr(user: AuthUser) -> None:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr')


def grid(user: AuthUser, q: dict) -> Table:
    """The employees (active on the day) by the leave types that hold balances; each cell the balance today, after
    booked leave, the booked days and the pending days."""
    from empora.reports.service import placed_in, placement
    _needs_hr(user)
    cid = user.company_id
    as_of = date.fromisoformat(q['asOf']) if q.get('asOf') else npt_today()
    people = list(Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
                  .filter(Q(join_date__isnull=True) | Q(join_date__lte=as_of))
                  .filter(placed_in(cid, q, ref='pk', on=as_of))
                  .annotate(branch_name=placement(as_of, 'branch__name_en'), department=placement(as_of, 'org_unit__name_en'))
                  .order_by('emp_code').values('id', 'emp_code', 'name_en', 'designation', 'branch_name', 'department'))
    ids = [p['id'] for p in people]
    used = set(LeaveLedger.objects.for_company(cid).values_list('leave_type_id', flat=True).distinct())
    types = [t for t in LeaveType.objects.for_company(cid).filter(event_days__isnull=True).order_by('sort_order', 'code')
             .values('id', 'code', 'name_en', 'accrual_basis') if t['id'] in used or t['accrual_basis'] != 'none']
    ledger = {(str(r['employee_id']), str(r['leave_type_id'])): r
              for r in (LeaveLedger.objects.for_company(cid).filter(employee_id__in=ids)
                        .values('employee_id', 'leave_type_id')
                        .annotate(after=Sum('delta_days'), today=Sum('delta_days', filter=Q(effective_date__lte=as_of)))
                        .order_by())}
    pending: dict = {}
    for r in (LeaveRequest.objects.for_company(cid).filter(employee_id__in=ids, status=LeaveRequest.Status.PENDING)
              .values('employee_id', 'leave_type_id').annotate(n=Sum('days_requested')).order_by()):
        pending[(str(r['employee_id']), str(r['leave_type_id']))] = Decimal(r['n'] or 0)
    rows = []
    for p in people:
        row = {'employee_id': str(p['id']), 'emp_code': p['emp_code'], 'name_en': p['name_en'], 'designation': p['designation'] or '',
               'branch': p['branch_name'] or '', 'department': p['department'] or ''}
        for t in types:
            k = (str(p['id']), str(t['id']))
            r = ledger.get(k, {})
            today, after = Decimal(r.get('today') or 0), Decimal(r.get('after') or 0)
            row[f"c_{t['code']}"] = _n(after)                 # the number shown: the balance after booked leave
            row[f"today_{t['code']}"] = _n(today)
            row[f"booked_{t['code']}"] = _n(today - after)
            row[f"pending_{t['code']}"] = _n(pending.get(k))
        rows.append(row)
    columns = [('emp_code', 'Emp code'), ('name_en', 'Name'), ('designation', 'Job title'), ('branch', 'Branch'),
               ('department', 'Department'), *[(f"c_{t['code']}", t['name_en']) for t in types]]
    return Table(cols(*columns), rows, f'current-leave-balances-{as_of}',
                 extra={'asOf': as_of.isoformat(),
                        'types': [{'id': str(t['id']), 'code': t['code'], 'name': t['name_en']} for t in types]})


def _year(year: int | None) -> tuple[date, date, int]:
    from empora.reports.leave_ledger import leave_year_bounds
    return leave_year_bounds(year)


def _year_of(company_id, join_date, year: int | None) -> tuple[str, tuple[date, date, int]]:
    """(the company's leave-year mode, this person's leave year bounds): fiscal, or from their joining anniversary."""
    from empora.leave.year_end import leave_year_mode
    from empora.reports.leave_ledger import employee_year_bounds
    mode = leave_year_mode(company_id)
    return mode, employee_year_bounds(mode, join_date, year)


def _year_label(mode: str, year: int, start: date, end: date) -> str:
    """'2083/84' for a fiscal year; the Nepali dates it runs between for an anniversary year."""
    if mode != 'anniversary':
        return f'{year}/{str(year + 1)[-2:]}'
    a, b = ad_to_bs(start), ad_to_bs(end)
    return f'{a.year}-{a.month:02d}-{a.day:02d} to {b.year}-{b.month:02d}-{b.day:02d}'


def year_summary(user: AuthUser, employee_id: str, leave_year: int | None) -> dict:
    """One employee's balance per type for a leave year: last year's closing, added, carried, adjusted, taken, encashed,
    lapsed, the closing balance, what is still to come after the year and the days pending."""
    emp = Employee.objects.for_company(user.company_id).filter(pk=as_uuid(employee_id)).values('id', 'gender', 'join_date').first()
    if not emp:
        raise NotFoundError('employee not found')
    assert_manages(user, str(emp['id']), 'attendance')
    mode, (start, end, year) = _year_of(user.company_id, emp['join_date'], leave_year)
    today = npt_today()
    rows = (LeaveLedger.objects.for_company(user.company_id).filter(employee_id=emp['id'])
            .values('leave_type_id', 'reason')
            .annotate(before=Sum('delta_days', filter=Q(effective_date__lt=start)),
                      within=Sum('delta_days', filter=Q(effective_date__gte=start, effective_date__lte=end)),
                      later=Sum('delta_days', filter=Q(effective_date__gt=end)),
                      to_date=Sum('delta_days', filter=Q(effective_date__lte=today))).order_by())
    by: dict = {}
    for r in rows:
        m = by.setdefault(str(r['leave_type_id']), {k: ZERO for k in ('opening', 'added', 'carry', 'adjusted', 'taken', 'encashed',
                                                                       'lapsed', 'later', 'all', 'today')})
        within = Decimal(r['within'] or 0)
        m['opening'] += Decimal(r['before'] or 0)
        m['later'] += Decimal(r['later'] or 0)
        m['all'] += Decimal(r['before'] or 0) + within + Decimal(r['later'] or 0)
        m['today'] += Decimal(r['to_date'] or 0)
        if r['reason'] in ADDED:
            m['added'] += within
        elif r['reason'] == R.CARRY_FORWARD:
            m['carry'] += within
        elif r['reason'] == R.ADJUSTMENT:
            m['adjusted'] += within
        elif r['reason'] in (R.USAGE, R.CANCELLATION):
            m['taken'] -= within
        elif r['reason'] == R.ENCASHMENT:
            m['encashed'] -= within
        elif r['reason'] == R.EXPIRY:
            m['lapsed'] -= within
    pend = {str(r['leave_type_id']): Decimal(r['n'] or 0)
            for r in (LeaveRequest.objects.for_company(user.company_id)
                      .filter(employee_id=emp['id'], status=LeaveRequest.Status.PENDING)
                      .values('leave_type_id').annotate(n=Sum('days_requested')).order_by())}
    out = []
    for t in (LeaveType.objects.for_company(user.company_id).filter(event_days__isnull=True)
              .filter(Q(gender_scope='all') | Q(gender_scope=emp['gender'])).order_by('sort_order', 'code')
              .values('id', 'code', 'name_en')):
        m = by.get(str(t['id']))
        if m is None and str(t['id']) not in pend:
            continue
        m = m or {k: ZERO for k in ('opening', 'added', 'carry', 'adjusted', 'taken', 'encashed', 'lapsed', 'later', 'all', 'today')}
        closing = m['opening'] + m['added'] + m['carry'] + m['adjusted'] - m['taken'] - m['encashed'] - m['lapsed']
        out.append({'leaveTypeId': str(t['id']), 'code': t['code'], 'name': t['name_en'], 'lastYear': _n(m['opening']),
                    'added': _n(m['added']), 'carryForward': _n(m['carry']), 'adjusted': _n(m['adjusted']),
                    'taken': _n(m['taken']), 'encashed': _n(m['encashed']), 'lapsed': _n(m['lapsed']),
                    'closing': _n(closing), 'takenNextYear': _n(-m['later']) if m['later'] < 0 else 0,
                    'today': _n(m['today']), 'current': _n(m['all']), 'pending': _n(pend.get(str(t['id'])))})
    return {'employeeId': str(emp['id']), 'leaveYear': year, 'label': _year_label(mode, year, start, end),
            'mode': mode, 'start': start.isoformat(), 'end': end.isoformat(), 'types': out}


def log_page(user: AuthUser, employee_id: str, type_id: str | None, leave_year: int | None, page: int = 1,
             page_size: int = 100) -> dict:
    """The ledger of an employee (and type) with a running balance, oldest first. The balance runs from the first entry,
    so a leave year's rows start from what was carried into it; the last row's balance is the balance after booked leave."""
    from .services import ledger_queryset
    if page_size < 1 or page_size > 500:
        raise BadRequestError('pageSize must be between 1 and 500')
    qs = ledger_queryset(user, employee_id, type_id)
    rows = list(qs.order_by('leave_type_id', 'effective_date', 'posted_at', 'id'))
    running: dict = {}
    for r in rows:
        k = str(r['leave_type_id'])
        running[k] = running.get(k, ZERO) + Decimal(r['delta_days'])
        r['balance'] = _n(running[k])
    if leave_year:
        join = Employee.objects.for_company(user.company_id).filter(pk=as_uuid(employee_id)).values_list('join_date', flat=True).first()
        start, end, _ = _year_of(user.company_id, join, leave_year)[1]
        rows = [r for r in rows if start <= r['effective_date'] <= end]
    rows.sort(key=lambda r: (r['effective_date'], r['posted_at']))
    total = len(rows)
    last = max(1, -(-total // page_size))
    page = min(max(1, page), last)
    chunk = rows[(page - 1) * page_size: page * page_size]
    for r in chunk:
        r['id'], r['leave_type_id'], r['ref_id'] = str(r['id']), str(r['leave_type_id']), str(r['ref_id']) if r['ref_id'] else None
    return {'ledger': chunk, 'total': total, 'page': page, 'pageSize': page_size}

