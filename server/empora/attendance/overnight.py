"""
RigoHR's Overnight Attendance Check (AT-15), the "Night shifts" page.

- check(): for a date, the people on a night shift that day, with a time issue, or whose punches HR moved; for one
  employee and a period, each of their days. Every row has the punches of the day before, the day and the day after
  (by the Nepal calendar day of the punch), the day's status and its state: Time issue (an incomplete day, a missing
  check-out or an unpaired punch) or Edited (HR moved a punch to or from it).
- move(): HR assigns a punch to This day check-in, Previous day check-out or This day check-out. It writes a punch_event
  that supersedes the old one (source 'moved', raw.movedTo the day), so it belongs to that day whatever the shift
  windows say (engines.attendance: Punch.day). It is audited, the days involved are recalculated, and a day payroll
  has locked is refused.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db import connection, transaction
from django.db.models import F, Q
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.clock import NPT
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import AttendanceDay, Employee, PunchEvent
from empora.punch.services import insert_punch

from .api import superseded
from .repo import MOVED, from_ms, latest_days, live_punches, local_midnight_ms
from .service import is_attendance_locked, recompute_day

STATES = ('all', 'time_issue', 'edited')
TIME_ISSUE_FLAGS = ('MissingOut', 'UnpairedPunch')
MAX_DAYS = 62


def _day(d: str | date, n: int) -> str:
    return ((date.fromisoformat(d) if isinstance(d, str) else d) + timedelta(days=n)).isoformat()


class OvernightIn(serializers.Serializer):
    """?date= (date-wise) or ?employeeId=&from=&to= (employee-wise, at most 62 days); state all | time_issue | edited."""
    employeeId = serializers.UUIDField(required=False)
    state = serializers.ChoiceField(STATES, required=False, default='all')

    def get_fields(self):
        return {**super().get_fields(), 'date': IsoDateField(required=False), 'from': IsoDateField(required=False),
                'to': IsoDateField(required=False)}

    def validate(self, attrs):
        if attrs.get('date'):
            if attrs.get('employeeId') or attrs.get('from') or attrs.get('to'):
                raise serializers.ValidationError('choose a date, or an employee with a period, not both')
            return attrs
        if not (attrs.get('employeeId') and attrs.get('from') and attrs.get('to')):
            raise serializers.ValidationError('choose a date, or an employee with a period')
        span = (date.fromisoformat(attrs['to']) - date.fromisoformat(attrs['from'])).days
        if span < 0 or span >= MAX_DAYS:
            raise serializers.ValidationError(f'choose at most {MAX_DAYS} days, the end on or after the start')
        return attrs


class MoveIn(serializers.Serializer):
    localDate = IsoDateField()
    direction = serializers.ChoiceField(('in', 'out'))
    reason = serializers.CharField(min_length=3, max_length=300)


def _require_hr(user: AuthUser) -> None:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires the attendance team')


def _hhmm(at) -> str:
    return at.astimezone(NPT).strftime('%H:%M')


def _calendar_day(at) -> str:
    return at.astimezone(NPT).date().isoformat()


def _time_issue(day: dict) -> bool:
    return day['status'] == AttendanceDay.Status.INCOMPLETE or any(
        isinstance(f, dict) and f.get('kind') in TIME_ISSUE_FLAGS for f in day['flags'] or [])


def check(user: AuthUser, query: dict) -> dict:
    """{rows: [{employeeId, empCode, name, date, shift, status, state, previous, this, next}]}; a punch is
    {id, time, direction, source, movedTo}."""
    _require_hr(user)
    cid = company_id_of(user)
    q = plain(validate(OvernightIn, query))
    lo, hi = (q['date'], q['date']) if q.get('date') else (q['from'], q['to'])
    if q.get('employeeId') and not Employee.objects.for_company(cid).filter(pk=q['employeeId']).exists():
        raise NotFoundError('employee not found')
    # Every punch of the day before the first row's date to the day after the last.
    lo_ms, hi_ms = local_midnight_ms(_day(lo, -1)), local_midnight_ms(_day(hi, 2))
    moved = list(PunchEvent.objects.for_company(cid)
                 .filter(source=MOVED, punched_at__gte=from_ms(lo_ms), punched_at__lt=from_ms(hi_ms))
                 .values('employee_id', 'local_date', 'punched_at'))
    edited = ({(str(m['employee_id']), m['local_date'].isoformat()) for m in moved}
              | {(str(m['employee_id']), _calendar_day(m['punched_at'])) for m in moved})

    days = latest_days().for_company(cid).filter(local_date__range=(lo, hi))
    if q.get('employeeId'):
        days = days.filter(employee_id=q['employeeId'])
    else:
        night = Q(shift__end_time__lte=F('shift__start_time'))
        issue = (Q(status=AttendanceDay.Status.INCOMPLETE) | Q(flags__contains=[{'kind': 'MissingOut'}]) | Q(
            flags__contains=[{'kind': 'UnpairedPunch'}])) & ~Q(flags__contains=[{'kind': 'DayOpen'}])
        touched = Q(employee_id__in=[e for e, d in edited if d == lo])
        days = days.filter(night | issue | touched, employee__status=Employee.Status.ACTIVE)
    found = list(days.order_by('employee__emp_code', 'local_date').values(
        'employee_id', 'local_date', 'status', 'flags', emp_code=F('employee__emp_code'), name=F('employee__name_en'),
        shift_name=F('shift__name_en'), shift_start=F('shift__start_time'), shift_end=F('shift__end_time')))

    people = {str(d['employee_id']) for d in found}
    by_day: dict[tuple[str, str], list[dict]] = {}
    punches = (live_punches(lo_ms, hi_ms).filter(employee_id__in=people).order_by('punched_at', 'id')
               .values('id', 'employee_id', 'punched_at', 'direction', 'source', 'raw'))
    for p in punches:
        by_day.setdefault((str(p['employee_id']), _calendar_day(p['punched_at'])), []).append({
            'id': str(p['id']), 'time': _hhmm(p['punched_at']), 'direction': p['direction'], 'source': p['source'],
            'movedTo': (p['raw'] or {}).get('movedTo') if p['source'] == MOVED else None,
        })

    rows = []
    for d in found:
        e, day = str(d['employee_id']), d['local_date'].isoformat()
        state = 'edited' if (e, day) in edited else 'time_issue' if _time_issue(d) else None
        if q['state'] != 'all' and state != q['state']:
            continue
        rows.append({
            'employeeId': e, 'empCode': d['emp_code'], 'name': d['name'], 'date': day, 'status': d['status'],
            'shift': ({'name': d['shift_name'], 'start': d['shift_start'].strftime('%H:%M'),
                       'end': d['shift_end'].strftime('%H:%M'), 'overnight': d['shift_end'] <= d['shift_start']}
                      if d['shift_name'] else None),
            'state': state,
            'previous': by_day.get((e, _day(day, -1)), []), 'this': by_day.get((e, day), []),
            'next': by_day.get((e, _day(day, 1)), []),
        })
    return {'rows': rows}


def move(user: AuthUser, punch_id: str, body: dict) -> dict:
    """POST /attendance/punches/<id>/move {localDate, direction, reason}: {punchId, dates}."""
    _require_hr(user)
    cid = company_id_of(user)
    pid = parse_uuid(punch_id)
    b = plain(validate(MoveIn, body))
    with transaction.atomic():
        with connection.cursor() as cur:
            # Raw SQL: an advisory lock, so two moves of one punch cannot both supersede it.
            cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [f'punch-move:{pid}'])
        p = (PunchEvent.objects.for_company(cid).filter(id=pid, employee__isnull=False).annotate(gone=superseded())
             .values('id', 'employee_id', 'punched_at', 'local_date', 'direction', 'source', 'raw', 'device_id', 'device_sn',
                     'vendor', 'device_user_pin', 'device_local_time', 'verify_mode', 'gone').first())
        if not p:
            raise NotFoundError('punch not found')
        if p['gone']:
            raise ConflictError('this punch was changed already; reload the page')
        employee_id = str(p['employee_id'])
        if user.employee_id and employee_id == str(user.employee_id):
            raise ForbiddenError('someone else must change your own attendance')
        own = _calendar_day(p['punched_at'])
        if b['localDate'] not in (own, _day(own, -1)):
            raise BadRequestError('a punch can only go to its own day or the day before')
        if b['localDate'] == (p['raw'] or {}).get('movedTo') == p['local_date'].isoformat() and b['direction'] == p['direction']:
            raise BadRequestError('the punch is already there')
        dates = sorted({b['localDate'], own, _day(own, -1)})
        locked = [d for d in dates if is_attendance_locked(employee_id, d)]
        if locked:
            raise ConflictError(f"payroll has locked {', '.join(locked)}, so this punch can no longer move")
        new = insert_punch(
            device_id=p['device_id'], device_sn=p['device_sn'], vendor=p['vendor'], device_user_pin=p['device_user_pin'],
            employee_id=employee_id, punched_at=p['punched_at'], device_local_time=p['device_local_time'],
            local_date=b['localDate'], direction=b['direction'], verify_mode=p['verify_mode'], source=MOVED,
            raw={'movedTo': b['localDate'], 'reason': b['reason'], 'movedBy': str(user.id),
                 'was': {'localDate': p['local_date'].isoformat(), 'direction': p['direction'], 'source': p['source']}},
            idempotency_key=f"move|{pid}|{b['localDate']}|{b['direction']}", supersedes_id=pid)
        if new is None:
            raise ConflictError('this punch was changed already; reload the page')
        audit('move_punch', 'punch_event', actor_id=user.id, row_id=str(new.id),
              before={'punchId': str(pid), 'localDate': p['local_date'].isoformat(), 'direction': p['direction'],
                      'source': p['source']},
              after={'punchId': str(new.id), 'employeeId': employee_id, 'localDate': b['localDate'],
                     'direction': b['direction'], 'reason': b['reason']})
    for d in dates:
        recompute_day(employee_id, d)
    return {'punchId': str(new.id), 'dates': dates}
