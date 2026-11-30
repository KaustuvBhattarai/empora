"""
Shifts, holidays, geofence locations, the UI calendar, rosters and shift assignments (port of
apps/api/src/modules/shifts/routes.ts). Every function takes the signed-in user and a body or query in the TS (camelCase)
shape, checks roles, company and manager scope as the TS route did, and returns what the route answered.

Every query is scoped to the ACTIVE company (`Model.objects.for_company(user.company_id)`): ids of another company
are simply not found. Bodies are validated with the serializers in serializers.py (the zod schemas).

Pages, HTMX views, the JSON API (api.py) and other slices call these:

- list_shifts(company_id) / shifts(user)       every signed-in user (GET /shifts)
- holidays(user, query)                        GET /shifts/holidays
- calendar(user, {from, to, employeeId?})      GET /shifts/calendar: days with BS date, weekly off and holidays
- roster(user, {from, to, branchId?})          GET /shifts/roster
"""
from __future__ import annotations

from datetime import date, timedelta

from django.contrib.postgres.fields import DateRangeField
from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import (
    BooleanField, Count, DateField, Exists, ExpressionWrapper, F, Func, OuterRef, Q, Subquery, TextField, Value,
)
from django.db.models.functions import Cast, Now

from engines.bs_calendar import weekday_of

from empora.attendance.repo import latest_days, middle_of_shift
from empora.attendance.service import date_range, enqueue_recompute
from empora.attendance.weekly_off import weekly_offs
from empora.core.audit import audit
from empora.core.auth import MODULE_ROLES, AuthUser, assert_not_self, has_module, has_role, manages
from empora.core.bsdate import bs_range
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (
    AttendanceDay, Branch, BsCalendar, Employee, EmployeeAssignment, Location, Roster, Shift, ShiftAssignment, ShiftSwap,
)
from empora.notifications.service import notify, user_id_for_employee
# The TS shifts routes used the workflow helper (assertManages): 'not allowed to act for this employee'.
from empora.workflow.service import assert_manages

from . import holidays as holiday_admin
from .holiday_rules import candidate_holidays, holiday_map
from . import versions
from .serializers import (
    AssignIn, CalendarQueryIn, CopyWeekIn, LocationIn, PublishIn, RosterDeleteIn, RosterPutIn, RosterQueryIn, ShiftIn,
    ShiftPatchIn, ShiftVersionIn, WorkCategoryQueryIn,
)

ACTIVE = Employee.Status.ACTIVE

# ---------------------------------------------------------------- access helpers


def _require(user: AuthUser, *roles: str) -> None:
    if not has_role(user, *roles):
        raise ForbiddenError(f'requires role {" or ".join(roles)}')


def _require_module(user: AuthUser, module: str) -> None:
    _require(user, *MODULE_ROLES[module])


def _company_of(user: AuthUser) -> str:
    if not user or not user.company_id:
        raise ForbiddenError('user is not attached to a company')
    return str(user.company_id)


def _iso(v) -> str:
    return v.isoformat() if isinstance(v, date) else str(v)[:10]


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _today() -> str:
    return npt_today().isoformat()


def _assert_branch(company_id: str | None, branch_id: str | None) -> None:
    """A branch id from the body must belong to the caller's company."""
    if branch_id and not Branch.objects.for_company(company_id).filter(pk=branch_id).exists():
        raise NotFoundError('branch not found')


def _changes(b: dict, columns: list[tuple[str, str]], nullable: tuple[str, ...] = ()) -> dict:
    """PATCH: the columns of the keys that were sent with a value (null keeps the column, as coalesce() did), plus
    the `nullable` keys, which are written whenever they are present (null clears them)."""
    out = {col: b[k] for k, col in columns if b.get(k) is not None}
    out.update({col: b[k] for k, col in columns if k in nullable and k in b})
    return out


# ---------------------------------------------------------------- holidays (plan §5.7)

# Adding, changing and cancelling holidays, with their calendar, source and scope, is holidays.py.
# One holiday in GET /shifts/calendar: the TS keys, plus whether it is a day off for the person (applies), whether they
# elected it (an optional holiday) and its status (a provisional holiday is shown as such).
CALENDAR_HOLIDAY_KEYS = ('local_date', 'name_en', 'name_ne', 'gender_scope', 'optional', 'branch_id', 'applies', 'elected',
                         'status')
#: An optional holiday a person takes, as their manager's view of that person's calendar shows it: a day off, not which
#: holiday (observing a festival can reveal a religious belief). Optional holidays they do not take are left out.
DAY_OFF = {'name_en': 'Day off', 'name_ne': 'बिदा', 'gender_scope': 'all', 'optional': False, 'branch_id': None,
           'elected': False}


def _without_elections(rows: list[dict]) -> list[dict]:
    return [r if not r['optional'] else {**r, **DAY_OFF} for r in rows if not r['optional'] or r['applies']]


def holidays(user: AuthUser, query: dict | None = None) -> list[dict]:
    return holiday_admin.list_holidays(user, query)


def get_holiday(user: AuthUser, holiday_id: str) -> dict:
    return holiday_admin.get_holiday(user, holiday_id)


def create_holiday(user: AuthUser, body: dict) -> dict:
    return holiday_admin.create_holiday(user, body)


def update_holiday(user: AuthUser, holiday_id: str, body: dict) -> dict:
    return holiday_admin.update_holiday(user, holiday_id, body)


def delete_holiday(user: AuthUser, holiday_id: str, body: dict | None = None) -> dict:
    """Cancels the holiday (the row is kept)."""
    return holiday_admin.cancel_holiday(user, holiday_id, body)


def import_default_holidays(user: AuthUser, body: dict) -> dict:
    """POST /shifts/holidays/import-default {bsYear}: add the official list's holidays the company does not have yet
    (holidays.py; the list and its sources are holiday_catalog.py)."""
    return holiday_admin.import_defaults(user, body)


# ---------------------------------------------------------------- locations (mobile geofence, plan §5.2)

_LOCATION_COLUMNS = [('name', 'name'), ('lat', 'lat'), ('lng', 'lng'), ('radiusM', 'radius_m'), ('branchId', 'branch_id')]


def locations(user: AuthUser) -> list[dict]:
    return list(Location.objects.for_company(user.company_id).order_by('name', 'id')
                .values('id', 'branch_id', 'name', 'lat', 'lng', 'radius_m'))


def create_location(user: AuthUser, body: dict) -> dict:
    _require_module(user, 'attendance')
    b = plain(validate(LocationIn, body))
    with transaction.atomic():
        _assert_branch(user.company_id, b.get('branchId'))
        loc = Location.objects.create(company_id=user.company_id, branch_id=b.get('branchId'), name=b['name'], lat=b['lat'],
                                      lng=b['lng'], radius_m=b['radiusM'])
        audit('create', 'location', actor_id=user.id, row_id=loc.id, after=b)
    return {'id': str(loc.id)}


def update_location(user: AuthUser, location_id: str, body: dict) -> dict:
    _require_module(user, 'attendance')
    lid = parse_uuid(location_id)
    b = plain(validate(LocationIn, body, partial=True))
    with transaction.atomic():
        _assert_branch(user.company_id, b.get('branchId'))
        found = Location.objects.for_company(user.company_id).filter(pk=lid)
        changes = _changes(b, _LOCATION_COLUMNS, nullable=('branchId',))
        if not (found.update(**changes) if changes else found.exists()):
            raise NotFoundError('location not found')
        audit('update', 'location', actor_id=user.id, row_id=lid, after=b)
    return {'ok': True}


def delete_location(user: AuthUser, location_id: str) -> dict:
    _require_module(user, 'attendance')
    lid = parse_uuid(location_id)
    with transaction.atomic():
        deleted, _ = Location.objects.for_company(user.company_id).filter(pk=lid).delete()
        if not deleted:
            raise NotFoundError('location not found')
        audit('delete', 'location', actor_id=user.id, row_id=lid)
    return {'ok': True}


# ---------------------------------------------------------------- calendar for the UI (holidays + weekly offs)

def calendar(user: AuthUser, query: dict) -> dict:
    """{'days': [{date, bsDate, weekday, weeklyOff, holidays: [{local_date, name_en, name_ne, gender_scope, optional,
    branch_id, applies, elected, status}]}]}"""
    q = plain(validate(CalendarQueryIn, query))
    if q['to'] < q['from'] or (date.fromisoformat(q['to']) - date.fromisoformat(q['from'])).days >= 400:
        raise BadRequestError('range must be 1 to 400 days')
    dates = date_range(q['from'], q['to'])
    emp = None
    if q.get('employeeId'):
        emp = Employee.objects.for_company(user.company_id).filter(pk=q['employeeId']).values('weekly_off_days', 'gender').first()
        if not emp:
            raise NotFoundError('employee not found')
        assert_manages(user, q['employeeId'], 'attendance', scope=('leave', 'attendance', 'overtime'))  # self, manager, HR, proxy
        weekly_off_days = sorted(emp['weekly_off_days'] or [])
        # One person's days off follow their roster first, then their weekly-off weekdays (attendance/weekly_off.py).
        off = weekly_offs([q['employeeId']], dates, weekly_off_days={q['employeeId']: weekly_off_days})
        is_off = {d: off[(q['employeeId'], d)] for d in dates}
    else:
        weekly_off_days = _shared_weekly_off_days(user)
        is_off = {d: weekday_of(d) in weekly_off_days for d in dates}
    by_day: dict[str, list[dict]] = {}
    if emp is not None:
        # One person's calendar shows the holidays that apply to them, by the attendance engine's rule
        # (shifts/holiday_rules.py): company-wide or their branch on that day, for everyone or their gender, and an
        # optional holiday when they elected it. Optional ones they could still elect stay, flagged (applies false).
        found = holiday_map(user.company_id, [{'id': q['employeeId'], 'gender': emp['gender']}], q['from'], q['to'],
                            include_unelected=True)
        # Which optional holidays someone takes is theirs and HR's to see; their manager sees a day off.
        sees_elections = user.employee_id == q['employeeId'] or has_role(user, 'hr') or has_module(user, 'attendance')
        for (_e, d), rows in sorted(found.items()):
            shown = [{k: r[k] for k in CALENDAR_HOLIDAY_KEYS} for r in rows]
            by_day[d] = shown if sees_elections else _without_elections(shown)
    else:
        # The company or team calendar lists every holiday; `applies` is true when it is a day off for everyone it
        # covers (an optional one is a day off only for those who elect it).
        for h in (candidate_holidays(user.company_id, q['from'], q['to']).order_by('local_date', 'id')
                  .values('local_date', 'name_en', 'name_ne', 'gender_scope', 'optional', 'branch_id', 'status')):
            row = {**h, 'local_date': _iso(h['local_date']), 'applies': not h['optional'], 'elected': False}
            by_day.setdefault(row['local_date'], []).append(row)
    bs = {_iso(ad): b for ad, b in BsCalendar.objects.filter(ad_date__range=(q['from'], q['to'])).values_list('ad_date', 'bs_date')}
    return {'days': [{'date': d, 'bsDate': bs.get(d), 'weekday': weekday_of(d), 'weeklyOff': is_off[d],
                      'holidays': by_day.get(d, [])} for d in dates],
            'weeklyOffDays': weekly_off_days}


def _shared_weekly_off_days(user: AuthUser) -> list[int]:
    """The weekdays that are a weekly off for every active employee this user's calendar covers (the company for HR,
    a manager's team), from their weekly-off settings: what a team or company calendar can shade as a day off for
    everyone. Saturday (Nepal's public weekly holiday) when there is nobody to go by."""
    people = Employee.objects.for_company(user.company_id).filter(status=ACTIVE)
    if not has_module(user, 'attendance') and user.employee_id:
        people = people.filter(manages(user.employee_id) | Q(pk=user.employee_id))
    shared = None
    for days in people.values_list('weekly_off_days', flat=True).distinct():
        shared = set(days or []) if shared is None else shared & set(days or [])
        if not shared:
            break
    return [6] if shared is None else sorted(shared)


# ---------------------------------------------------------------- roster (plan §5.3)

def _roster_roles(user: AuthUser) -> None:
    _require(user, *MODULE_ROLES['attendance'], 'manager')


OWN_ROSTER = 'someone else must change your own roster (your manager or HR)'


def _manageable(user: AuthUser, employee_ids: set[str]) -> set[str]:
    """Which of these employees (already known to be in the active company) the user may roster: HR and admin every
    one, a manager the people they manage today. Nobody rosters themselves (SEC-A-10: a day rostered off is never
    loss of pay), administrators and HR included."""
    others = set(employee_ids) - ({user.employee_id} if user.employee_id else set())
    if has_role(user, 'hr'):
        return others
    if has_role(user, 'manager') and user.employee_id and others:
        return {str(i) for i in Employee.objects.filter(pk__in=others).filter(manages(user.employee_id)).values_list('id', flat=True)}
    return set()


def _team_rosters(user: AuthUser, *, include_self: bool = False):
    """Roster cells of the active company; for a line manager (no attendance module) only the people they manage
    today (and, with include_self, their own row)."""
    qs = Roster.objects.for_company(user.company_id)
    if has_module(user, 'attendance'):
        return qs
    mine = manages(user.employee_id, F('employee_id'))
    return qs.filter(mine | Q(employee_id=user.employee_id) if include_self else mine)


def _locked_days(company_id: str, pairs) -> set[tuple[str, str]]:
    """The (employee_id, 'YYYY-MM-DD') pairs of the company whose newest attendance version is locked by payroll
    (v_attendance_latest with locked_at set), in one query."""
    pairs = {(str(e), _iso(d)) for e, d in pairs}
    if not pairs:
        return set()
    newer = AttendanceDay.objects.filter(employee_id=OuterRef('employee_id'), local_date=OuterRef('local_date'), version__gt=OuterRef('version'))
    locked = (AttendanceDay.objects.for_company(company_id).filter(employee_id__in={e for e, _ in pairs}, local_date__in={d for _, d in pairs}, locked_at__isnull=False)
              .exclude(Exists(newer)).values_list('employee_id', 'local_date'))
    return {(str(e), _iso(d)) for e, d in locked} & pairs


def _upsert_cells(cells: dict[tuple[str, str], str | None], source: str = Roster.Source.MANUAL) -> None:
    """INSERT ... ON CONFLICT (employee_id, local_date) DO UPDATE SET shift_id, source. A cell set here by hand is
    'manual', so re-applying a rotation (workforce/rotation.py, source 'pattern') leaves it alone."""
    Roster.objects.bulk_create([Roster(employee_id=e, local_date=d, shift_id=s, source=source) for (e, d), s in cells.items()],
                               update_conflicts=True, unique_fields=['employee', 'local_date'], update_fields=['shift', 'source'])


def roster(user: AuthUser, query: dict) -> dict:
    """Line managers roster their own reports only (and themselves); HR sees the company."""
    _roster_roles(user)
    q = plain(validate(RosterQueryIn, query))
    today = npt_today()
    emps = Employee.objects.for_company(user.company_id).filter(status=ACTIVE)
    if q.get('branchId'):
        emps = emps.filter(Exists(EmployeeAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=today, branch_id=q['branchId'])))
    if not has_module(user, 'attendance'):
        emps = emps.filter(manages(user.employee_id) | Q(pk=user.employee_id))
    default_shift = ShiftAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=_day(q['from'])).values('shift_id')[:1]
    employees = list(emps.annotate(default_shift_id=default_shift).order_by('emp_code', 'id')
                     .values('id', 'emp_code', 'name_en', 'name_ne', 'weekly_off_days', 'default_shift_id'))
    cells = list(_team_rosters(user, include_self=True).filter(local_date__range=(q['from'], q['to']))
                 .values('employee_id', 'local_date', 'shift_id'))
    for e in employees:
        e['id'] = str(e['id'])
        e['default_shift_id'] = str(e['default_shift_id']) if e['default_shift_id'] else None
        e['weekly_off_days'] = list(e['weekly_off_days'] or [])
    for c in cells:
        c['employee_id'] = str(c['employee_id'])
        c['local_date'] = _iso(c['local_date'])
        c['shift_id'] = str(c['shift_id']) if c['shift_id'] else None
    return {'employees': employees, 'roster': cells}


def save_roster(user: AuthUser, body: dict) -> dict:
    """PUT /shifts/roster: upsert cells (shiftId null = rostered off). All or nothing."""
    _roster_roles(user)
    b = plain(validate(RosterPutIn, body))
    cid = user.company_id
    rows = b['rows']
    with transaction.atomic():
        # Three queries for the whole body (not three per employee); the checks still run row by row so the first
        # problem in body order is the one reported, as before.
        emp_ids = {r['employeeId'] for r in rows}
        known_emps = {str(i) for i in Employee.objects.for_company(cid).filter(pk__in=emp_ids).values_list('id', flat=True)}
        allowed = _manageable(user, known_emps)
        known_shifts = {str(i) for i in Shift.objects.for_company(cid).filter(pk__in={r['shiftId'] for r in rows if r['shiftId']})
                        .values_list('id', flat=True)}
        locked = _locked_days(cid, ((r['employeeId'], r['localDate']) for r in rows))
        for row in rows:
            if row['employeeId'] not in known_emps:
                raise NotFoundError(f"employee {row['employeeId']} not found")
            if row['employeeId'] == user.employee_id:
                raise ForbiddenError(OWN_ROSTER)
            if row['employeeId'] not in allowed:
                raise ForbiddenError('not allowed to act for this employee')
            if row['shiftId'] and row['shiftId'] not in known_shifts:
                raise NotFoundError(f"shift {row['shiftId']} not found")
            if (row['employeeId'], row['localDate']) in locked:
                raise ConflictError(f"attendance for {row['localDate']} is locked by payroll")
        _upsert_cells({(r['employeeId'], r['localDate']): r['shiftId'] for r in rows})   # a repeated cell: the last wins
        enqueue_recompute([(x['employeeId'], x['localDate']) for x in rows], 'roster_changed')
        audit('update', 'roster', actor_id=user.id, after={'rows': len(rows)})
    return {'upserted': len(rows)}


def clear_roster(user: AuthUser, body: dict) -> dict:
    """DELETE /shifts/roster: the cell goes back to the person's normal shift. Not for your own row, and not on a day
    payroll has locked (SEC-A-10)."""
    _roster_roles(user)
    b = plain(validate(RosterDeleteIn, body))
    assert_manages(user, b['employeeId'], 'attendance')
    if b['employeeId'] == user.employee_id:
        raise ForbiddenError(OWN_ROSTER)
    if _locked_days(user.company_id, [(b['employeeId'], b['localDate'])]):
        raise ConflictError(f"attendance for {b['localDate']} is locked by payroll")
    with transaction.atomic():
        n, _ = Roster.objects.for_company(user.company_id).filter(employee_id=b['employeeId'], local_date=b['localDate']).delete()
        if n:
            enqueue_recompute([(b['employeeId'], b['localDate'])], 'roster_removed')
    return {'deleted': n or 0}


def copy_week(user: AuthUser, body: dict) -> dict:
    """Copy last week's roster rows onto the week starting weekStart (plan §5.3 "copy last week")."""
    _roster_roles(user)
    b = plain(validate(CopyWeekIn, body))
    start = date.fromisoformat(b['weekStart'])
    with transaction.atomic():
        # Never your own row (SEC-A-10): HR and attendance users see the whole company here.
        src = list(_team_rosters(user).filter(local_date__gte=start - timedelta(days=7), local_date__lt=start)
                   .exclude(employee_id=user.employee_id).values_list('employee_id', 'local_date', 'shift_id'))
        targets = [(str(e), (d + timedelta(days=7)).isoformat(), s) for e, d, s in src]
        locked = _locked_days(user.company_id, ((e, d) for e, d, _ in targets))
        copy = {(e, d): s for e, d, s in targets if (e, d) not in locked}
        skipped = len(targets) - len(copy)
        if copy:
            _upsert_cells(copy)
        items = list(copy)
        enqueue_recompute(items, 'roster_copied')
        audit('copy_week', 'roster', actor_id=user.id, after={'weekStart': b['weekStart'], 'copied': len(items), 'skippedLocked': skipped})
    return {'copied': len(items), 'skippedLocked': skipped}


def publish_roster(user: AuthUser, body: dict) -> dict:
    """Publish: tell each rostered employee their shifts for the range. A line manager publishes only their own team."""
    _roster_roles(user)
    b = plain(validate(PublishIn, body))
    with transaction.atomic():
        per = list(_team_rosters(user).filter(local_date__range=(b['from'], b['to']))
                   .values('employee_id').annotate(n=Count('local_date')).order_by('employee_id'))
        for row in per:
            emp = str(row['employee_id'])
            notify(company_id=user.company_id, user_id=user_id_for_employee(emp), employee_id=emp, template='roster.published',
                   title='Roster published', body=f"Your shifts for {bs_range(b['from'], b['to'])} have been published ({row['n']} days).",
                   payload={'from': b['from'], 'to': b['to']}, channels=['push'])
        audit('publish', 'roster', actor_id=user.id, after=b)
    return {'notified': len(per)}


# ---------------------------------------------------------------- assignments

def assign_shift(user: AuthUser, body: dict) -> dict:
    """Effective-dated: the person's shift from `from` onwards; later assignments are replaced. A start in the past
    recalculates every day from `from` (or the join date, if later) to today (B6); days payroll has locked are left as
    they are and counted in the answer."""
    _require_module(user, 'attendance')
    b = plain(validate(AssignIn, body))
    assert_not_self(user, b['employeeId'], 'someone else must change your own shift')
    cid = user.company_id
    emp = Employee.objects.for_company(cid).filter(pk=b['employeeId']).values('join_date').first()
    shift = Shift.objects.for_company(cid).filter(pk=b['shiftId']).values('archived_at').first()
    if not (emp and shift):
        raise NotFoundError('employee or shift not found')
    if shift['archived_at']:
        raise ConflictError('this shift is archived; restore it before assigning it')
    frm = date.fromisoformat(b['from'])
    with transaction.atomic():
        mine = ShiftAssignment.objects.for_company(cid).filter(employee_id=b['employeeId'])
        mine.filter(valid__startswith__gte=frm).delete()
        # The assignment running on `from` now ends the day before: daterange(lower(valid), from).
        mine.filter(valid__contains=frm, valid__startswith__lt=frm).update(
            valid=Func(Func(F('valid'), function='lower'), Value(frm), function='daterange', output_field=DateRangeField()))
        ShiftAssignment.objects.create(employee_id=b['employeeId'], shift_id=b['shiftId'], valid=DateRange(frm, None))
        audit('assign', 'shift_assignment', actor_id=user.id, row_id=b['employeeId'], after=b)
    today = _today()
    if b['from'] > today:
        return {'ok': True, 'recalculated': 0, 'locked': 0}
    start = max(b['from'], emp['join_date'].isoformat()) if emp['join_date'] else b['from']
    if start > today:
        return {'ok': True, 'recalculated': 0, 'locked': 0}
    locked = set(latest_days().filter(employee_id=b['employeeId'], local_date__range=(start, today), locked_at__isnull=False)
                 .values_list('local_date', flat=True))
    days = [d for d in date_range(start, today) if date.fromisoformat(d) not in locked]
    enqueue_recompute([(b['employeeId'], d) for d in days], 'shift_assigned')
    return {'ok': True, 'recalculated': len(days), 'locked': len(locked)}


# ---------------------------------------------------------------- employee work category (AT-13)

# RigoHR's Employee Work Category columns. "Shift type" is Rigo's: Fixed hours, or Roster when the person's days come
# from the roster (roster rows from today on).
WORK_CATEGORY_COLUMNS = (('emp_code', 'EID'), ('name_en', 'Employee name'), ('branch', 'Branch'), ('department', 'Department'),
                         ('shift', 'Assigned shift'), ('shift_type', 'Shift type'), ('effective_from', 'Effective from', 'date'))
HISTORY_COLUMNS = WORK_CATEGORY_COLUMNS + (('effective_to', 'Effective to', 'date'),)
FIXED_HOURS, ROSTER = 'Fixed hours', 'Roster'


def _lower(field: str = 'valid'):
    return Func(F(field), function='lower', output_field=DateField())


def _upper(field: str = 'valid'):
    return Func(F(field), function='upper', output_field=DateField())


def work_category(user: AuthUser, query: dict | None = None):
    """Who is on which shift and since when (RigoHR Employee Work Category): one row per active employee with the
    branch and department and the shift in force today, or with `history` every shift period of the people listed.
    Attendance admins and HR. `format=csv` answers a Table for a CSV download."""
    from empora.reports.csv import Table, cols
    _require_module(user, 'attendance')
    cid = _company_of(user)
    q = plain(validate(WorkCategoryQueryIn, query or {}))
    today = npt_today()
    post = EmployeeAssignment.objects.for_company(cid).filter(employee=OuterRef('pk'), valid__contains=today)
    people = (Employee.objects.for_company(cid).filter(status=ACTIVE)
              .annotate(branch_id_now=Subquery(post.values('branch_id')[:1]), branch=Subquery(post.values('branch__name_en')[:1]),
                        org_unit_id_now=Subquery(post.values('org_unit_id')[:1]),
                        department=Subquery(post.values('org_unit__name_en')[:1]),
                        rostered=Exists(Roster.objects.for_company(cid).filter(employee=OuterRef('pk'), local_date__gte=today))))
    if q.get('employeeId'):
        people = people.filter(pk=q['employeeId'])
    if q.get('branchId'):
        people = people.filter(branch_id_now=q['branchId'])
    if q.get('orgUnitId'):
        people = people.filter(org_unit_id_now=q['orgUnitId'])
    base = ('id', 'emp_code', 'name_en', 'branch_id_now', 'branch', 'org_unit_id_now', 'department', 'rostered')

    def row(p: dict, shift_code, shift_name, frm, to=None) -> dict:
        r = {'employee_id': str(p['id']), 'emp_code': p['emp_code'], 'name_en': p['name_en'],
             'branch_id': str(p['branch_id_now']) if p['branch_id_now'] else None, 'branch': p['branch'],
             'org_unit_id': str(p['org_unit_id_now']) if p['org_unit_id_now'] else None, 'department': p['department'],
             'shift_code': shift_code, 'shift_name': shift_name,
             'shift': f'{shift_name} ({shift_code})' if shift_code else None,
             'shift_type': ROSTER if p['rostered'] else FIXED_HOURS, 'effective_from': frm}
        if q['history']:
            r['effective_to'] = to
        return r

    if q['history']:
        by_id = {str(p['id']): p for p in people.values(*base)}
        periods = (ShiftAssignment.objects.for_company(cid).filter(employee_id__in=list(by_id))
                   .annotate(since=_lower(), until=_upper())
                   .order_by('employee__emp_code', F('since').asc(nulls_first=True))
                   .values('employee_id', 'shift__code', 'shift__name_en', 'since', 'until'))
        # A period's upper bound is exclusive: the last day on it is the day before.
        rows = [row(by_id[str(x['employee_id'])], x['shift__code'], x['shift__name_en'], x['since'],
                    x['until'] - timedelta(days=1) if x['until'] else None) for x in periods]
        columns = HISTORY_COLUMNS
    else:
        now = ShiftAssignment.objects.for_company(cid).filter(employee=OuterRef('pk'), valid__contains=today)
        found = (people.annotate(shift_code=Subquery(now.values('shift__code')[:1]),
                                 shift_name=Subquery(now.values('shift__name_en')[:1]),
                                 since=Subquery(now.annotate(since=_lower()).values('since')[:1]))
                 .order_by('emp_code').values(*base, 'shift_code', 'shift_name', 'since'))
        rows = [row(p, p['shift_code'], p['shift_name'], p['since']) for p in found]
        columns = WORK_CATEGORY_COLUMNS
    if q['format'] == 'csv':
        name = 'employee-work-category-history' if q['history'] else 'employee-work-category'
        return Table(cols(*columns), rows, name)
    return {'rows': rows, 'columns': [c.to_dict() for c in cols(*columns)]}


# ---------------------------------------------------------------- shift CRUD

SHIFT_VALUES = ('id', 'code', 'name_en', 'name_ne', 'start', 'end', 'grace_in_min', 'grace_out_min', 'early_in_window_min',
                'late_out_window_min', 'break_minutes', 'half_day_threshold_min', 'absent_threshold_min', 'pairing_mode',
                'rounding_min', 'rounding_direction', 'crosses_midnight', 'assigned_employees', 'cutoff', 'kind', 'is_default',
                'archived_at', 'break_from', 'break_to', 'target_min')

# Changed in place (not dated): the shift's name, code and type.
_IN_PLACE = [('code', 'code'), ('nameEn', 'name_en'), ('nameNe', 'name_ne'), ('kind', 'kind')]
# The dated hours and rules (an office time version): the body key and the column.
_HOURS = list(versions.HOUR_KEYS)
_COLUMN_OF = _IN_PLACE + _HOURS
# Sent as null, these clear the column (the others keep it).
_NULLABLE = ('nameNe', 'halfDayCutoff', 'breakStart', 'breakEnd', 'targetMin')


def _shift_rows(company_id: str | None, include_archived: bool = True):
    """The company's shifts in the TS row shape: start/end as 'HH:MM:SS' text, whether the shift runs past midnight
    and how many people are on it today. The hour columns are the ones in force today (shifts/versions.py)."""
    qs = Shift.objects.for_company(company_id)
    if not include_archived:
        qs = qs.filter(archived_at__isnull=True)
    return (qs.annotate(start=Cast('start_time', TextField()), end=Cast('end_time', TextField()),
                        cutoff=Cast('half_day_cutoff', TextField()), break_from=Cast('break_start', TextField()),
                        break_to=Cast('break_end', TextField()),
                        crosses_midnight=ExpressionWrapper(Q(end_time__lte=F('start_time')), output_field=BooleanField()),
                        assigned_employees=Count('shift_assignments', filter=Q(shift_assignments__valid__contains=npt_today())))
            .values(*SHIFT_VALUES))


def _hm5(v) -> str | None:
    return str(v)[:5] if v else None


def _shift_row(r: dict) -> dict:
    """The row with the half-day leave cut-off as set (`half_day_cutoff`, 'HH:MM' or null for the middle of the shift)
    and as used (`half_day_cutoff_in_use`), the break times, the type, the default flag and when it was archived."""
    r['id'] = str(r['id'])
    r['half_day_cutoff'] = _hm5(r.pop('cutoff', None))
    r['half_day_cutoff_in_use'] = r['half_day_cutoff'] or middle_of_shift(r['start'][:5], r['end'][:5])
    r['break_start'], r['break_end'] = _hm5(r.pop('break_from', None)), _hm5(r.pop('break_to', None))
    return r


def _minute(hhmm) -> int:
    h, m = str(hhmm)[:5].split(':')
    return int(h) * 60 + int(m)


def check_cutoff(start, end, cutoff) -> None:
    """A half-day leave cut-off must fall strictly inside the shift (after its start, before its end; a shift whose end
    is not after its start runs past midnight)."""
    if cutoff is None:
        return
    a, b, c = _minute(start), _minute(end), _minute(cutoff)
    span = b - a if b > a else b + 1440 - a
    if not 0 < (c - a) % 1440 < span:
        raise BadRequestError(f'the half-day leave cut-off {str(cutoff)[:5]} must fall inside the shift '
                              f'({str(start)[:5]} to {str(end)[:5]})')


def _kind_for(start, end, kind: str | None) -> str:
    """RigoHR's shift type for the hours: Overnight ends at or before its start, Regular after it; Flexi is kept. A
    type that contradicts the hours is refused."""
    overnight = _minute(end) <= _minute(start)
    if kind in (None, Shift.Kind.REGULAR, Shift.Kind.OVERNIGHT):
        derived = Shift.Kind.OVERNIGHT if overnight else Shift.Kind.REGULAR
        if kind is not None and kind != derived:
            raise BadRequestError('an Overnight shift ends at or before it starts' if kind == Shift.Kind.OVERNIGHT
                                  else 'a Regular shift ends after it starts; one that ends the next day is Overnight')
        return derived
    return kind


def _check_hours(h: dict) -> None:
    """Hours as a version holds them (columns): the cut-off inside the shift, the break times both or neither."""
    check_cutoff(h['start_time'], h['end_time'], h.get('half_day_cutoff'))
    if (h.get('break_start') is None) != (h.get('break_end') is None):
        raise BadRequestError('give the break start and end, or neither')


def list_shifts(company_id: str | None, include_archived: bool = False) -> list[dict]:
    """The company's shifts; archived ones only when asked (pickers never offer them)."""
    return [_shift_row(r) for r in _shift_rows(company_id, include_archived).order_by('code')]


def shifts(user: AuthUser, include_archived: bool = False) -> list[dict]:
    """GET /shifts: every signed-in user of the company (home page, correction forms); ?archived=true adds archived
    shifts (the Shifts page)."""
    return list_shifts(user.company_id, include_archived)


def get_shift(user: AuthUser, shift_id: str) -> dict:
    sid = parse_uuid(shift_id)
    r = _shift_rows(user.company_id).filter(pk=sid).first()
    if not r:
        raise NotFoundError('shift not found')
    return _shift_row(r)


def default_shift_id(company_id) -> str | None:
    """The company's default shift (RigoHR "Default Shift"), for a new employee created without one."""
    sid = (Shift.objects.for_company(company_id).filter(is_default=True, archived_at__isnull=True)
           .values_list('id', flat=True).first())
    return str(sid) if sid else None


def _set_default(company_id, sid, on: bool) -> None:
    mine = Shift.objects.for_company(company_id)
    if on:
        mine.filter(is_default=True).exclude(pk=sid).update(is_default=False)
    mine.filter(pk=sid).update(is_default=on)


def create_shift(user: AuthUser, body: dict) -> dict:
    _require_module(user, 'attendance')
    b = plain(validate(ShiftIn, body))
    hours = {col: b.get(k) for k, col in _HOURS}
    _check_hours(hours)
    kind = _kind_for(b['start'], b['end'], b.get('kind'))
    with transaction.atomic():
        s = Shift.objects.create(company_id=user.company_id, code=b['code'], name_en=b['nameEn'], name_ne=b.get('nameNe'),
                                 kind=kind, **hours)
        if b.get('isDefault'):
            _set_default(user.company_id, s.id, True)
        audit('create', 'shift', actor_id=user.id, row_id=s.id, after=b)
    return {'id': str(s.id)}


def _queue_from(company_id, sid, frm: date, until: date | None) -> dict:
    """Recalculate the days measured with a shift from `frm` to today (or the day the new hours end): payroll-locked
    days are left as they are and counted."""
    today = npt_today()
    hi = min(today, until) if until else today
    days, locked = versions.days_on_shift(company_id, sid, frm, hi)
    enqueue_recompute(days, 'shift_rules_changed')
    return {'recalculated': len(days), 'locked': locked, 'recomputeQueued': len({e for e, _ in days})}


def update_shift(user: AuthUser, shift_id: str, body: dict) -> dict:
    """The name, code, type, default flag and archive change in place. New hours and rules apply from `from` (today
    when left out) as a new office time version: the days before keep the hours they were measured with, and the
    unlocked days from `from` to today are recalculated (B5)."""
    _require_module(user, 'attendance')
    sid = parse_uuid(shift_id)
    b = plain(validate(ShiftPatchIn, body, partial=True))
    cid = user.company_id
    out = {'ok': True, 'recomputeQueued': 0, 'recalculated': 0, 'locked': 0, 'version': None}
    with transaction.atomic():
        before = _shift_rows(cid).filter(pk=sid).first()
        if not before:
            raise NotFoundError('shift not found')
        frm = date.fromisoformat(b['from']) if b.get('from') else npt_today()
        changes = _changes(b, _HOURS, _NULLABLE)
        # The hours the type is checked against: the ones being written, else today's.
        hours = Shift.objects.for_company(cid).filter(pk=sid).values('start_time', 'end_time', 'kind').get()
        if changes:
            on = versions.version_on(sid, frm)
            merged = {**on, **{c: versions.as_time(v) if c in versions.TIME_COLUMNS else v for c, v in changes.items()}}
            _check_hours(merged)
            hours = {**hours, 'start_time': merged['start_time'], 'end_time': merged['end_time']}
            made = versions.put_hours(sid, frm, changes, actor_id=user.id)
            if made:
                out.update(_queue_from(cid, sid, frm, made['until']))
                out['version'] = {'id': made['id'], 'from': made['from'].isoformat(),
                                  'until': made['until'].isoformat() if made['until'] else None}
        in_place = _changes(b, _IN_PLACE, ('nameNe',))
        if 'kind' in in_place or changes:
            keep = hours['kind'] if hours['kind'] == Shift.Kind.FLEXI else None
            in_place['kind'] = _kind_for(hours['start_time'], hours['end_time'], in_place.get('kind') or keep)
        if in_place:
            Shift.objects.for_company(cid).filter(pk=sid).update(**in_place)
        if 'archived' in b:
            _archive(cid, sid, b['archived'], before)
        if 'isDefault' in b:
            archived = b['archived'] if 'archived' in b else before['archived_at'] is not None
            if b['isDefault'] and archived:
                raise ConflictError('an archived shift cannot be the default shift')
            _set_default(cid, sid, b['isDefault'])
        audit('update', 'shift', actor_id=user.id, row_id=sid, before=_shift_row(before), after=b)
    return out


def _archive(company_id, sid, on: bool, before: dict) -> None:
    """Archive (hidden from pickers, cannot be assigned, stays on the days it measured) or restore. Nobody may be on
    the shift from today on, and the default shift is never archived."""
    mine = Shift.objects.for_company(company_id).filter(pk=sid)
    if not on:
        mine.update(archived_at=None)
        return
    if before['is_default']:
        raise ConflictError('the default shift cannot be archived; make another shift the default first')
    today = npt_today()
    people = (ShiftAssignment.objects.for_company(company_id).filter(shift_id=sid)
              .filter(Q(valid__upper_inf=True) | Q(valid__endswith__gt=today)).values('employee_id').distinct().count())
    future = Roster.objects.for_company(company_id).filter(shift_id=sid, local_date__gte=today).count()
    if people or future:
        raise ConflictError(f'{people} employee(s) and {future} roster day(s) are on this shift from today on; move them first')
    mine.filter(archived_at__isnull=True).update(archived_at=Now())


def shift_versions(user: AuthUser, shift_id: str) -> dict:
    """GET /shifts/<id>/versions: the office time history (RigoHR Office Time, Current and History), oldest first."""
    _require_module(user, 'attendance')
    sid = parse_uuid(shift_id)
    if not Shift.objects.for_company(user.company_id).filter(pk=sid).exists():
        raise NotFoundError('shift not found')
    today = npt_today()
    out = []
    for v in versions.history(sid):
        row = {k: (_hm5(v[k]) if k in versions.TIME_COLUMNS else v[k]) for k in versions.HOUR_COLUMNS}
        out.append({'id': v['id'], 'from': v['from'].isoformat() if v['from'] else None,
                    'to': v['to'].isoformat() if v['to'] else None,
                    'current': (v['from'] is None or v['from'] <= today) and (v['to'] is None or v['to'] >= today),
                    'created_at': v['created_at'], **row})
    return {'versions': out}


def add_shift_version(user: AuthUser, shift_id: str, body: dict) -> dict:
    """POST /shifts/<id>/versions {from, ...}: new hours from a date (RigoHR Office Time "Starting from"); fields left
    out carry over. The days from `from` to today are recalculated, except days payroll has locked."""
    b = plain(validate(ShiftVersionIn, body, partial=True))
    if not b.get('from'):
        raise BadRequestError('from: give the date the new hours start')
    hours = {k: v for k, v in b.items() if k != 'from'}
    if not hours:
        raise BadRequestError('give at least one of the hours or rules to change')
    return update_shift(user, shift_id, {**hours, 'from': b['from']})


def delete_shift(user: AuthUser, shift_id: str) -> dict:
    """Refuse to delete a shift that employees still use; the UI reassigns first (plan §13.8 destructive-action rule)."""
    _require_module(user, 'attendance')
    sid = parse_uuid(shift_id)
    mine = Shift.objects.for_company(user.company_id).filter(pk=sid)
    with transaction.atomic():
        if not mine.exists():
            raise NotFoundError('shift not found')
        from empora.db.models import ShiftPatternDay
        patterns = (ShiftPatternDay.objects.for_company(user.company_id).filter(shift_id=sid)
                    .values('pattern_id').distinct().count())
        if patterns:
            raise ConflictError(f'shift is used by {patterns} rotation pattern(s); change them first')
        assignments = ShiftAssignment.objects.for_company(user.company_id).filter(shift_id=sid, valid__upper_inf=True).count()
        future = Roster.objects.for_company(user.company_id).filter(shift_id=sid, local_date__gte=npt_today()).count()
        if assignments > 0 or future > 0:
            raise ConflictError(f'shift is assigned to {assignments} employee(s) and {future} future roster day(s); reassign first')
        used = (Exists(ShiftAssignment.objects.filter(shift=OuterRef('pk'))) | Exists(Roster.objects.filter(shift=OuterRef('pk')))
                | Exists(AttendanceDay.objects.filter(shift=OuterRef('pk'))))
        deleted, _ = mine.exclude(used).delete()
        if not deleted:
            if not mine.exists():
                raise NotFoundError('shift not found')
            raise ConflictError('shift has historical assignments or attendance; it cannot be deleted')
        audit('delete', 'shift', actor_id=user.id, row_id=sid)
    return {'ok': True}


# ---------------------------------------------------------------- shift swaps shown on the roster page (read only)

SWAP_VALUES = dict(
    requester_name=F('requester__name_en'), requester_code=F('requester__emp_code'), colleague_name=F('colleague__name_en'),
    colleague_code=F('colleague__emp_code'), requester_shift_code=F('requester_shift__code'),
    requester_shift_name=F('requester_shift__name_en'), colleague_shift_code=F('colleague_shift__code'),
    colleague_shift_name=F('colleague_shift__name_en'))


def team_swaps(user: AuthUser, from_: str | None, to: str | None) -> list[dict]:
    """The field module's GET /field/swaps?scope=team, for the roster page: HR company-wide, managers their people."""
    if not has_role(user, *MODULE_ROLES['attendance'], 'manager'):
        raise ForbiddenError('only managers and HR see team swaps')
    qs = ShiftSwap.objects.for_company(_company_of(user))
    if from_:
        qs = qs.filter(local_date__gte=from_)
    if to:
        qs = qs.filter(local_date__lte=to)
    if not has_module(user, 'attendance'):
        qs = qs.filter(manages(user.employee_id, F('requester_id'), F('local_date'))
                       | manages(user.employee_id, F('colleague_id'), F('local_date')))
    return list(qs.order_by('-local_date', '-created_at').values(
        'id', 'local_date', 'status', 'reason', 'colleague_note', 'created_at', 'decided_at', 'requester_id', 'colleague_id',
        **SWAP_VALUES)[:500])
