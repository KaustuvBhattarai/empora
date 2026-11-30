"""
Daily attendance details (AT-7, RigoHR's Daily Attendance): what a day shows besides its status, for the Who's in page
and the daily report. Per employee on one date: the shift and its office time that day, the day type, the leave taken,
early-in and late-out minutes, the first break, where each check-in and check-out came from (source, place or IP, note)
and whether a punch was on or off site.

Early in and late out are read off the stored day and the office time valid that day (shift versions, AT-12); the
engine's results and inputs hashes are not changed by them.
"""
from __future__ import annotations

from django.db.models import Q

from engines.attendance import DAY_MIN, MIN_MS, local_time_ms
from empora.db.models import LeaveRequest, Location, Shift as ShiftRow, WorkBreak

from . import repo

# RigoHR's attendance sources ("mode"): Web, Mobile, Device, Out Attendance and Time Request; Empora adds the kiosk.
# A terminal's punches carry its vendor as their source, so "device" is every source not named here.
SOURCE_GROUPS = {
    'web': ('web',),
    'mobile': ('mobile',),
    'kiosk': ('kiosk',),
    'field': ('field',),
    'time_request': ('manual', 'regularisation', 'hr_edit'),
}
NOT_DEVICE = tuple(s for group in SOURCE_GROUPS.values() for s in group) + ('auto_clock_out', 'void')
SOURCES = ('device', *SOURCE_GROUPS)


def source_group(source: str | None) -> str | None:
    """The RigoHR source group of a punch source ('device' for a terminal's vendor); None for no punch."""
    if not source:
        return None
    for group, members in SOURCE_GROUPS.items():
        if source in members:
            return group
    return None if source in ('auto_clock_out', 'void') else 'device'


def source_q(group: str, field: str = 'source') -> Q:
    """Punches of a source group."""
    if group == 'device':
        return ~Q(**{f'{field}__in': NOT_DEVICE})
    return Q(**{f'{field}__in': SOURCE_GROUPS[group]})


def day_type(status: str | None) -> str | None:
    """RigoHR's day type: Working Day, Weekly Off or Holiday (None before the day is calculated)."""
    if status is None:
        return None
    return {'Holiday': 'holiday', 'WeeklyOff': 'weekly_off'}.get(status, 'working')


def _hm(v) -> str:
    return str(v)[:5]


def _ms(dt) -> int:
    return int(dt.timestamp() * 1000)


def _place(raw: dict | None, names: dict) -> str | None:
    """Where a punch was made: its work location's name, else the address it came from."""
    raw = raw or {}
    if raw.get('locationId') and names.get(str(raw['locationId'])):
        return names[str(raw['locationId'])]
    return raw.get('ip') or None


def _note(raw: dict | None) -> str | None:
    raw = raw or {}
    return raw.get('reason') or raw.get('note') or None


def day_details(company_id, d: str, stored: dict) -> dict[str, dict]:
    """The details of each employee's day. `stored` maps employee id -> their latest attendance_day values (status,
    shift_id, first_in, last_out, flags); the employees are the caller's, already scoped to the company."""
    ids = list(stored)
    if not ids:
        return {}
    lo, hi = repo.local_dates_window(d, d)
    punches: dict[str, list[dict]] = {}
    # Tenancy: the caller's employees of this company.
    for p in (repo.live_punches(lo, hi).filter(employee_id__in=ids, local_date=d).exclude(source='void')
              .order_by('punched_at', 'id').values('employee_id', 'punched_at', 'source', 'raw')):
        punches.setdefault(str(p['employee_id']), []).append(p)
    leave = {}
    for r in (LeaveRequest.objects.for_company(company_id).filter(employee_id__in=ids, status=LeaveRequest.Status.APPROVED,
                                                                  from_date__lte=d, to_date__gte=d)
              .order_by('from_time', '-decided_at').values('employee_id', 'leave_type__name_en', 'half_day', 'from_time')):
        leave.setdefault(str(r['employee_id']), r)
    breaks = {}
    for b in WorkBreak.objects.for_company(company_id).filter(employee_id__in=ids, local_date=d).order_by('started_at').values(
            'employee_id', 'started_at', 'ended_at'):
        breaks.setdefault(str(b['employee_id']), b)
    loc_ids = {str((p['raw'] or {}).get('locationId')) for ps in punches.values() for p in ps
               if isinstance(p['raw'], dict) and p['raw'].get('locationId')}
    names = {str(i): n for i, n in Location.objects.for_company(company_id).filter(pk__in=loc_ids).values_list('id', 'name')}
    shift_ids = {str(v['shift_id']) for v in stored.values() if v.get('shift_id')}
    shift_names = {str(i): n for i, n in ShiftRow.objects.for_company(company_id).filter(pk__in=shift_ids)
                   .values_list('id', 'name_en')}
    shifts = {sid: repo.get_shift(sid, d) for sid in shift_ids}

    out: dict[str, dict] = {}
    for eid, v in stored.items():
        k = str(eid)
        sid = str(v['shift_id']) if v.get('shift_id') else None
        sh = shifts.get(sid) if sid else None
        mine = punches.get(k, [])
        first_in, last_out = v.get('first_in'), v.get('last_out')
        at_in = next((p for p in mine if first_in and p['punched_at'] == first_in), mine[0] if mine and first_in else None)
        at_out = next((p for p in reversed(mine) if last_out and p['punched_at'] == last_out), None)
        early_in = late_out = 0
        if sh is not None:
            start_ms = local_time_ms(d, sh.start)
            end_ms = local_time_ms(d, sh.end) + (DAY_MIN * MIN_MS if sh.end <= sh.start else 0)
            if first_in:
                early_in = max(0, (start_ms - _ms(first_in)) // MIN_MS)
            if last_out:
                late_out = max(0, (_ms(last_out) - end_ms) // MIN_MS)
        lv = leave.get(k)
        event = None
        if lv:
            half = {'first_half': ' (first half)', 'second_half': ' (second half)'}.get(lv['half_day'] or '', '')
            event = f"{lv['leave_type__name_en']}{half}{' (hours)' if lv['from_time'] else ''}"
        elif any(f.get('kind') == 'Travel' for f in (v.get('flags') or [])):
            event = 'Travel'
        br = breaks.get(k) or {}
        raws = [p['raw'] if isinstance(p['raw'], dict) else {} for p in mine]
        out[eid] = {
            'shift_code': sh.code if sh else None,
            'shift_name': shift_names.get(sid) if sid else None,
            'office_time': f'{_hm(sh.start)}–{_hm(sh.end)}' if sh else None,
            'day_type': day_type(v.get('status')),
            'leave_type': event,
            'early_in_min': int(early_in),
            'late_out_min': int(late_out),
            'break_out': br.get('started_at'),
            'break_in': br.get('ended_at'),
            'in_source': source_group(at_in['source']) if at_in else None,
            'out_source': source_group(at_out['source']) if at_out else None,
            'in_place': _place(at_in['raw'] if at_in else None, names),
            'out_place': _place(at_out['raw'] if at_out else None, names),
            'in_note': _note(at_in['raw'] if at_in else None),
            'out_note': _note(at_out['raw'] if at_out else None),
            'sources': sorted({g for g in (source_group(p['source']) for p in mine) if g}),
            'on_site': any(r.get('inside') is True for r in raws),
            'off_site': any('OutsideLocation' in (r.get('flags') or []) for r in raws),
        }
    return out
