"""
The exits list as RigoHR's separation screens show it (EV-10): Employees Set to Separate (in progress, with the
last working day marked future, current or past against the current pay period) and Employee Separation (history and
rehired), here as four tabs: In progress, Left, Declined and cancelled, Rehired.

Filters: a name or code, the last working day between two dates or against the current pay period, the branch,
department (with the units below it) and level the person worked in. The list is paged on the server, the tab counts
come from the same filters, and the CSV has every column the screen shows. The Record exit form's facts (join date,
age, service and pay period, today and on the last working day) come from here too.

The current pay period is the Bikram Sambat month of today: pay periods are BS months.
"""
from __future__ import annotations

import calendar
from datetime import date

from django.db.models import Count, F, Q, Value
from django.db.models.functions import Coalesce, Least
from django.http import HttpResponse

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import Employee, EmployeeExit
from empora.reports.csv import Table, cols, table_response
from empora.reports.service import placed_in
from empora.web.format import bs_month_label
from engines.bs_calendar import ad_to_bs, bs_month_bounds

from .api import EXIT_KIND_LABEL, _accept_within, _exit, _flag, _is_hr, _managed, _require, exit_rows
from .serializers import ExitFactsIn, ExitsQueryIn

ExitStatus = EmployeeExit.Status
OPEN = (ExitStatus.PENDING, ExitStatus.ACCEPTED)
DECLINED = (ExitStatus.REJECTED, ExitStatus.WITHDRAWN, ExitStatus.CANCELLED)
TABS = {
    'open': Q(status__in=OPEN),
    'left': Q(status=ExitStatus.COMPLETED),
    'declined': Q(status__in=DECLINED),
    'rehired': Q(status=ExitStatus.COMPLETED, rehired_on__isnull=False),
}
# The words the screen shows, for the CSV.
STATUS_LABEL = {'pending': 'Awaiting approval', 'accepted': 'Serving notice', 'completed': 'Left', 'rejected': 'Not accepted',
                'withdrawn': 'Withdrawn', 'cancelled': 'Cancelled'}
PERIOD_LABEL = {'future': 'Future', 'current': 'Current', 'past': 'Past'}
CSV_LIMIT = 20000


# ------------------------------------------------------------ facts: pay period, service, age

def pay_period(d: date | None) -> dict | None:
    """The pay period (Bikram Sambat month) a day falls in: its first and last day and its name."""
    if d is None:
        return None
    try:
        bs = ad_to_bs(d)
    except Exception:  # noqa: BLE001 - outside the calendar table
        return None
    b = bs_month_bounds(bs.year, bs.month)
    return {'start': date.fromisoformat(b['startAd']), 'end': date.fromisoformat(b['endAd']),
            'label': bs_month_label(bs.year, bs.month)}


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def service_text(start: date | None, end: date | None) -> str | None:
    """Years, months and days from `start` to `end`, as RigoHR writes a service period: '1y 5m 23d'."""
    if not start or not end or end < start:
        return None
    months = (end.year - start.year) * 12 + end.month - start.month
    if _add_months(start, months) > end:
        months -= 1
    return f'{months // 12}y {months % 12}m {(end - _add_months(start, months)).days}d'


def age_on(dob: date | None, on: date) -> int | None:
    if not dob or on < dob:
        return None
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def period_of(lwd: date | None, current: dict | None) -> str | None:
    """Future, current or past: where the last working day falls against the current pay period."""
    if lwd is None or current is None:
        return None
    return 'future' if lwd > current['end'] else 'past' if lwd < current['start'] else 'current'


def row_facts(lwd: date | None, join_date: date | None, dob: date | None) -> dict:
    """An exit row's pay month, pay period (future, current or past), service to the last working day and age today."""
    today = npt_today()
    own = pay_period(lwd)
    return {'pay_month': own and own['label'], 'period': period_of(lwd, pay_period(today)),
            'service': service_text(join_date, lwd), 'age': age_on(dob, today)}


def exit_facts(user: AuthUser, query: dict) -> dict:
    """GET /lifecycle/exits/facts: the Record exit form's comparison (RigoHR's Description | Today | On separation
    date): join date, age, service period and pay period, today and on the chosen last working day."""
    _require(user, 'hr')
    q = plain(validate(ExitFactsIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))
    e = (Employee.objects.for_company(company_id_of(user)).filter(pk=q['employeeId'])
         .values('join_date', 'dob').first())
    if not e:
        raise NotFoundError('employee not found')

    def on(d: date) -> dict:
        p = pay_period(d)
        return {'date': d.isoformat(), 'age': age_on(e['dob'], d), 'service': service_text(e['join_date'], d),
                'payPeriod': p and p['label']}

    return {'joinDate': e['join_date'] and e['join_date'].isoformat(), 'today': on(npt_today()),
            'on': on(date.fromisoformat(q['on'])) if q.get('on') else None}


# ------------------------------------------------------------ the list

def _filtered(user: AuthUser, q: dict):
    """The exits this user sees with every filter except the tab and the stage."""
    _require(user, 'hr', 'manager')
    cid = company_id_of(user)
    today = npt_today()
    lwd = Coalesce(F('accepted_lwd'), F('proposed_lwd'))
    qs = (EmployeeExit.objects.for_company(cid).annotate(last_day=lwd, placed_on=Least(Value(today), lwd))
          .filter(_managed(user, F('placed_on'))))
    if q.get('search'):
        s = q['search'].strip()
        qs = qs.filter(Q(employee__name_en__icontains=s) | Q(employee__emp_code__icontains=s))
    if q.get('lwdFrom'):
        qs = qs.filter(last_day__gte=q['lwdFrom'])
    if q.get('lwdTo'):
        qs = qs.filter(last_day__lte=q['lwdTo'])
    if q.get('when'):
        cur = pay_period(today)
        qs = qs.filter({'future': Q(last_day__gt=cur['end']), 'past': Q(last_day__lt=cur['start']),
                        'current': Q(last_day__gte=cur['start'], last_day__lte=cur['end'])}[q['when']])
    if q.get('level'):
        qs = qs.filter(employee__job_level__iexact=q['level'].strip())
    return qs.filter(placed_in(cid, q, on_ref='placed_on'))


def _stages(today: date) -> dict:
    return {'pending': Q(status=ExitStatus.PENDING), 'accepted': Q(status=ExitStatus.ACCEPTED),
            'overdue': Q(status=ExitStatus.ACCEPTED, last_day__lt=today)}


def _query(query) -> dict:
    return plain(validate(ExitsQueryIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))


def _selected(qs, q: dict):
    """The tab (or, from older links, a status or 'open') and the stage of the in-progress tab."""
    if q.get('tab'):
        qs = qs.filter(TABS[q['tab']])
    elif q.get('status'):
        qs = qs.filter(TABS['open'] if q['status'] == 'open' else Q(status=q['status']))
    if q.get('stage'):
        qs = qs.filter(Q(status__in=OPEN) & _stages(npt_today())[q['stage']])
    return qs


def _ordered(qs):
    """In progress first, then the latest last working day first."""
    return qs.order_by(_flag(Q(status__in=OPEN)).desc(), F('last_day').desc(), '-pk')


def exit_list(user: AuthUser, query: dict | None = None) -> dict:
    """GET /lifecycle/exits: a page of exits with the tab counts and the stage counts of the in-progress tab (all
    from the same filters, so they match the rows however many there are), and the levels to filter by."""
    q = _query(query)
    today = npt_today()
    base = _filtered(user, q)
    st = _stages(today)
    counts = base.aggregate(**{k: Count('pk', filter=v) for k, v in TABS.items()},
                            **{f'stage_{k}': Count('pk', filter=Q(status__in=OPEN) & v) for k, v in st.items()})
    qs = _selected(base, q)
    total = qs.count()
    size, page = q['pageSize'], q['page']
    within = _accept_within()
    hr = _is_hr(user)
    rows = [_exit(r, within, with_dob=hr) for r in exit_rows(_ordered(qs))[(page - 1) * size:page * size]]
    levels = sorted({v.strip() for v in Employee.objects.for_company(company_id_of(user)).exclude(job_level__isnull=True)
                     .values_list('job_level', flat=True) if v and v.strip()}, key=str.lower)
    current = pay_period(today)
    return {'exits': rows, 'total': total, 'page': page, 'pageSize': size,
            'counts': {k: counts[k] for k in TABS}, 'stages': {k: counts[f'stage_{k}'] for k in st},
            'levels': levels, 'payPeriod': current and current['label']}


CSV_COLUMNS = (
    ('emp_code', 'Employee code'), ('name_en', 'Employee'), ('branch_name', 'Branch'), ('unit_name', 'Department'),
    ('designation', 'Job title'), ('job_level', 'Level'), ('job_status', 'Job status'), ('kind_label', 'Type'),
    ('reason_category', 'Reason'), ('lwd', 'Last working day', 'date'), ('period_label', 'Pay period'),
    ('pay_month', 'Pay month'), ('join_date', 'Join date', 'date'), ('service', 'Service'), ('age', 'Age', 'number'),
    ('submitted_on', 'Requested on', 'date'), ('status_label', 'Status'), ('settlement', 'Settlement'), ('pay', 'Pay'),
    ('clearance', 'Clearance'), ('assets_held', 'Assets held', 'number'), ('rehired_on', 'Rehired', 'date'),
)


def exits_csv(user: AuthUser, query: dict | None = None) -> HttpResponse:
    """GET /lifecycle/exits.csv: every exit the filters and tab select (no paging), with every column the list shows;
    dates in Bikram Sambat."""
    q = _query(query)
    qs = _selected(_filtered(user, q), q)
    within = _accept_within()
    rows = []
    for r in exit_rows(_ordered(qs))[:CSV_LIMIT]:
        r = _exit(r, within)
        r.update(kind_label=EXIT_KIND_LABEL.get(r['kind'], r['kind']), period_label=PERIOD_LABEL.get(r['period']),
                 status_label=STATUS_LABEL.get(r['status'], r['status']),
                 settlement='Record only' if r['without_settlement'] else 'Yes',
                 pay='Do not process pay' if r['do_not_process_pay'] else 'Process pay',
                 clearance=f"{r['tasks_done']} of {r['tasks_total']}" if r['tasks_total'] else None)
        rows.append(r)
    audit('export', 'employee_exit', actor_id=user.id,
          after={'rows': len(rows), 'filters': {k: v for k, v in q.items() if k not in ('page', 'pageSize')}})
    name = {'open': 'exits-in-progress', 'left': 'exits-left', 'declined': 'exits-declined', 'rehired': 'exits-rehired'}
    return table_response(Table(cols(*CSV_COLUMNS), rows, name.get(q.get('tab'), 'exits')))
