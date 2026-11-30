"""
Office time versions (AT-12, B5): a shift's hours and rules from a date, RigoHR's Office Time "Starting from".

A day is measured with the version valid on it (attendance/repo.py), so new hours from the 15th leave the days before
as they were. Versions of a shift never overlap and leave no gap. A shift without versions (one made before versions
existed, until its hours first change) is measured with its own columns; the first change keeps those as the version
that runs up to the day before. The shift row's hour columns always mirror the version in force today (set when a
version is written, and by the daily job for versions that start later), so the pages and modules that only show a
shift's hours keep reading the row.
"""
from __future__ import annotations

from datetime import date, time, timedelta

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange

from empora.attendance.repo import latest_days
from empora.core.clock import npt_today
from empora.db.models import RegularisationRequest as Reg, Roster, Shift, ShiftAssignment, ShiftVersion

# The versioned columns, with the body keys of the shift API.
HOUR_KEYS = (('start', 'start_time'), ('end', 'end_time'), ('breakStart', 'break_start'), ('breakEnd', 'break_end'),
             ('breakMinutes', 'break_minutes'), ('graceInMin', 'grace_in_min'), ('graceOutMin', 'grace_out_min'),
             ('earlyInWindowMin', 'early_in_window_min'), ('lateOutWindowMin', 'late_out_window_min'),
             ('halfDayThresholdMin', 'half_day_threshold_min'), ('absentThresholdMin', 'absent_threshold_min'),
             ('pairingMode', 'pairing_mode'), ('roundingMin', 'rounding_min'), ('roundingDirection', 'rounding_direction'),
             ('halfDayCutoff', 'half_day_cutoff'),
             # A flexi shift's target minutes a day (AT-22; flexi settlement, attendance/flexi.py).
             ('targetMin', 'target_min'))
HOUR_COLUMNS = tuple(col for _, col in HOUR_KEYS)
TIME_COLUMNS = ('start_time', 'end_time', 'break_start', 'break_end', 'half_day_cutoff')


def as_time(v) -> time | None:
    """'HH:MM' (or 'HH:MM:SS') or a time -> time; None stays None."""
    if v is None or isinstance(v, time):
        return v
    h, m = str(v)[:5].split(':')
    return time(int(h), int(m))


def _norm(values: dict) -> dict:
    return {c: as_time(values.get(c)) if c in TIME_COLUMNS else values.get(c) for c in HOUR_COLUMNS}


def row_hours(shift_id) -> dict:
    """The shift row's hour columns. Tenancy: callers pass a shift of the active company."""
    return Shift.objects.filter(pk=shift_id).values(*HOUR_COLUMNS).get()


def history(shift_id) -> list[dict]:
    """Every version of a shift, oldest first, with `from` and `to` (inclusive; None = open). A shift without versions
    has one: its own columns, always."""
    rows = list(ShiftVersion.objects.filter(shift_id=shift_id).order_by('valid')
                .values('id', 'valid', 'created_at', *HOUR_COLUMNS))
    if not rows:
        return [{'id': None, 'from': None, 'to': None, 'created_at': None, **row_hours(shift_id)}]
    out = []
    for r in rows:
        rng = r.pop('valid')
        out.append({'id': str(r.pop('id')), 'from': rng.lower,
                    'to': rng.upper - timedelta(days=1) if rng.upper else None, **r})
    return out


def version_on(shift_id, d: date) -> dict | None:
    """The hour columns valid on a date: the version covering it, else (no versions) the shift row."""
    v = ShiftVersion.objects.filter(shift_id=shift_id, valid__contains=d).values(*HOUR_COLUMNS).first()
    return v if v is not None else Shift.objects.filter(pk=shift_id).values(*HOUR_COLUMNS).first()


def sync_row(shift_id, today: date | None = None) -> bool:
    """Copy the version in force today onto the shift row (a shift without versions keeps its row). True if it changed."""
    today = today or npt_today()
    v = ShiftVersion.objects.filter(shift_id=shift_id, valid__contains=today).values(*HOUR_COLUMNS).first()
    if v is None:
        return False
    return bool(Shift.objects.filter(pk=shift_id).exclude(**v).update(**v))


def sync_all(today: date | None = None) -> int:
    """sync_row for every shift with versions (the daily job: a version that starts today takes over the row).
    Install-wide, like the other daily jobs."""
    today = today or npt_today()
    ids = ShiftVersion.objects.values_list('shift_id', flat=True).distinct()
    return sum(1 for sid in ids if sync_row(sid, today))


def put_hours(shift_id, frm: date, changes: dict, actor_id=None) -> dict | None:
    """New hours from `frm`: the version valid on `frm` ends the day before (or, starting that very day, is replaced),
    and the new one runs to where it ran (a later version is kept). `changes` holds hour columns; the others carry over.
    Returns {'id', 'from', 'until'} (until: the last day, None = open), or None when nothing changes. Call it inside a
    transaction; the shift row is locked so two changes never interleave."""
    Shift.objects.select_for_update().filter(pk=shift_id).values_list('id', flat=True).get()
    mine = ShiftVersion.objects.filter(shift_id=shift_id)
    if not mine.exists():
        # The first change: the row's hours become the version that runs up to the day before (none if nothing changes).
        row = row_hours(shift_id)
        if {**_norm(row), **{c: v for c, v in _norm({**row, **changes}).items() if c in changes}} == _norm(row):
            return None
        ShiftVersion.objects.create(shift_id=shift_id, valid=DateRange(None, None), created_by_id=actor_id, **row)
    cur = mine.filter(valid__contains=frm).values('id', 'valid', *HOUR_COLUMNS).first()
    if cur is None:
        # Only before the first version's start (versions written elsewhere): the new one runs up to that start.
        first = mine.order_by('valid').values('valid', *HOUR_COLUMNS).first()
        base, upper, cur_id = {c: first[c] for c in HOUR_COLUMNS}, first['valid'].lower, None
    else:
        base, upper, cur_id = {c: cur[c] for c in HOUR_COLUMNS}, cur['valid'].upper, cur['id']
    new = {**_norm(base), **{c: v for c, v in _norm({**base, **changes}).items() if c in changes}}
    if new == _norm(base):
        return None
    if cur is not None and cur['valid'].lower == frm:
        ShiftVersion.objects.filter(pk=cur_id).update(**new, created_by_id=actor_id)
        vid = cur_id
    else:
        if cur is not None:
            mine.filter(pk=cur_id).update(valid=DateRange(cur['valid'].lower, frm))
        vid = ShiftVersion.objects.create(shift_id=shift_id, valid=DateRange(frm, upper), created_by_id=actor_id, **new).pk
    sync_row(shift_id)
    return {'id': str(vid), 'from': frm, 'until': upper - timedelta(days=1) if upper else None}


def days_on_shift(company_id, shift_id, lo: date, hi: date) -> tuple[list[tuple[str, str]], int]:
    """(employee, date) pairs in [lo, hi] measured with this shift: its assignments, roster days and approved shift
    changes. Days payroll has locked are left out and counted: (days, locked)."""
    days: set[tuple[str, str]] = set()
    if hi < lo:
        return [], 0
    span = DateRange(lo, hi, '[]')
    for emp, rng in (ShiftAssignment.objects.for_company(company_id).filter(shift_id=shift_id, valid__overlap=span)
                     .values_list('employee_id', 'valid')):
        d = max(lo, rng.lower) if rng.lower else lo
        end = min(hi, rng.upper - timedelta(days=1)) if rng.upper else hi
        while d <= end:
            days.add((str(emp), d.isoformat()))
            d += timedelta(days=1)
    for model, kw in ((Roster, {}), (Reg, {'kind': Reg.Kind.SHIFT_CHANGE, 'status': Reg.Status.APPROVED})):
        for emp, d in (model.objects.for_company(company_id).filter(shift_id=shift_id, local_date__range=(lo, hi), **kw)
                       .values_list('employee_id', 'local_date')):
            days.add((str(emp), d.isoformat()))
    if not days:
        return [], 0
    locked = {(str(e), d.isoformat()) for e, d in latest_days().filter(
        employee_id__in={e for e, _ in days}, local_date__range=(lo, hi), locked_at__isnull=False)
        .values_list('employee_id', 'local_date')}
    kept = sorted(days - locked)
    return kept, len(days & locked)


@transaction.atomic
def push_hours(shift_id, values: dict) -> None:
    """A group policy push (group_admin): the pushed hours apply from today as a new version, so the days before keep
    the hours they were measured with. Call it before the row is overwritten."""
    put_hours(shift_id, npt_today(), {c: v for c, v in values.items() if c in HOUR_COLUMNS})
