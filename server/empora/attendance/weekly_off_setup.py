"""
Weekly off rule and per-employee overrides by date (LV-15), as Rigo's Weekly Off Days and Employee Weekly Off.

- `company_weekly_off`: the company's weekdays from a date (0 = Sunday ... 6 = Saturday), with its history.
- `employee_weekly_off`: one person's own weekdays from a date; it wins over the company's. Changing someone's weekly off
  from a date leaves earlier days as they were, and a company change applies from its date to everyone without an
  override. The resolver is attendance/weekly_off.py.
- Nothing is written for a company until HR first changes a weekly off: the first write seeds the company's rule (the
  weekdays most employees have on their record, from 2000-01-01) and gives each person whose record differs their own
  rule from the same date, so nobody's days move (`ensure_seeded`). Until then the record's `weekly_off_days` decides.
- `Employee.weekly_off_days` is kept equal to the weekdays in force today after each change, for the code that still
  reads the column (reminders); a rule that starts in the future applies through the resolver from its date.
- Every change queues a recompute of the affected days from the change date to today (at most 62 days back); a day
  payroll has locked is never rewritten (the recompute leaves locked days as they are).
"""
from __future__ import annotations

import csv
import io
from collections import Counter
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef

from empora.core.audit import audit
from empora.core.auth import MODULE_ROLES, AuthUser, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid
from empora.db.models import CompanyWeeklyOff, Employee, EmployeeAssignment, EmployeeWeeklyOff

from .service import enqueue_recompute
from .weekly_off import HALVES, WeeklyOffSchedule, half_map

SEED_FROM = date(2000, 1, 1)
DAY_NAMES = ('Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday')
MAX_RECOMPUTE_DAYS = 62


def _require(user: AuthUser) -> str:
    if not has_role(user, *MODULE_ROLES['attendance']):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['attendance'])}")
    return user.company_id


def _days(v) -> list[int]:
    """Weekdays from a list of numbers or names: sorted, unique, 0..6."""
    if v is None or isinstance(v, (str, bytes)) or not isinstance(v, (list, tuple)):
        raise BadRequestError('days must be a list of weekdays (0 = Sunday ... 6 = Saturday)')
    out = set()
    for x in v:
        if isinstance(x, bool) or not isinstance(x, int) or not 0 <= x <= 6:
            raise BadRequestError('days must be whole numbers from 0 (Sunday) to 6 (Saturday)')
        out.add(x)
    return sorted(out)


def _half_days(v, days: list[int]) -> dict[str, str]:
    """Half-day weekdays from {weekday: 'first' | 'second'} (Rigo's half day off): a weekday is either a full day off or a
    half day off, never both. Stored with string keys."""
    if v in (None, {}, []):
        return {}
    if not isinstance(v, dict):
        raise BadRequestError("halfDays must be an object like {'6': 'first'}")
    out = {}
    for k, half in v.items():
        try:
            wd = int(k)
        except (TypeError, ValueError):
            raise BadRequestError('halfDays weekdays must be 0 (Sunday) to 6 (Saturday)') from None
        if not 0 <= wd <= 6:
            raise BadRequestError('halfDays weekdays must be 0 (Sunday) to 6 (Saturday)')
        if half not in HALVES:
            raise BadRequestError("a half day off is the 'first' or the 'second' half")
        if wd in days:
            raise BadRequestError(f'{DAY_NAMES[wd]} is already a full day off; it cannot also be a half day off')
        out[str(wd)] = half
    return out


def _date(v, what='effectiveFrom') -> date:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise BadRequestError(f'{what} must be a date (YYYY-MM-DD)') from None


def day_names(days, half_days=None) -> str:
    names = [DAY_NAMES[d] for d in days]
    names += [f"{DAY_NAMES[d]} ({h} half)" for d, h in sorted(half_map(half_days).items())]
    return ', '.join(names) if names else 'None'


def parse_day_names(text: str) -> list[int]:
    """'Sat, Wed' or 'Saturday/Wednesday' -> [3, 6]; empty -> no weekly off."""
    out = set()
    for tok in text.replace('/', ',').replace(';', ',').replace(' ', ',').split(','):
        tok = tok.strip().lower()
        if not tok:
            continue
        hit = [i for i, n in enumerate(DAY_NAMES) if n.lower().startswith(tok[:3]) and len(tok) >= 3]
        if not hit:
            raise BadRequestError(f'not a weekday: {tok}')
        out.add(hit[0])
    return sorted(out)


# ---------------------------------------------------------------- seeding

def ensure_seeded(company_id: str, actor_id: str | None) -> bool:
    """Write the company's baseline rule and each differing person's own rule, once (idempotent). True when it wrote."""
    if CompanyWeeklyOff.objects.for_company(company_id).exists():
        return False
    people = list(Employee.objects.for_company(company_id).values_list('id', 'weekly_off_days'))
    counts = Counter(tuple(sorted(set(w or []))) for _, w in people)
    base = list(counts.most_common(1)[0][0]) if counts else [6]
    CompanyWeeklyOff.objects.create(company_id=company_id, effective_from=SEED_FROM, days=base, note='From the employee records',
                                    created_by_id=actor_id)
    own = [EmployeeWeeklyOff(company_id=company_id, employee_id=i, effective_from=SEED_FROM, days=sorted(set(w or [])),
                             note='From the employee record', created_by_id=actor_id)
           for i, w in people if sorted(set(w or [])) != base]
    EmployeeWeeklyOff.objects.bulk_create(own)
    audit('create', 'company_weekly_off', actor_id=actor_id, after={'seeded': True, 'days': base, 'overrides': len(own)})
    return True


def _is_seeded(company_id: str) -> bool:
    return CompanyWeeklyOff.objects.for_company(company_id).exists()


# ---------------------------------------------------------------- effects

def _today() -> date:
    return npt_today()


def _sync_and_recompute(company_id: str, employee_ids, since: date, reason: str) -> int:
    """Set each person's record weekdays to what is in force today and recompute their days from `since` to today."""
    today = _today()
    cr = list(CompanyWeeklyOff.objects.for_company(company_id).values_list('effective_from', 'days', 'half_days'))
    own: dict[str, list] = {}
    for eid, frm, days, half in (EmployeeWeeklyOff.objects.for_company(company_id).filter(employee_id__in=list(employee_ids))
                                 .values_list('employee_id', 'effective_from', 'days', 'half_days')):
        own.setdefault(str(eid), []).append((frm, days, half))
    people = list(Employee.objects.for_company(company_id).filter(pk__in=list(employee_ids)).values_list('id', 'weekly_off_days'))
    for eid, col in people:
        now_days = WeeklyOffSchedule(col, cr, own.get(str(eid), ())).days_on(today)
        if sorted(col or []) != now_days:
            Employee.objects.for_company(company_id).filter(pk=eid).update(weekly_off_days=now_days)
    lo = max(since, today - timedelta(days=MAX_RECOMPUTE_DAYS))
    if lo > today:
        return 0
    span = [(lo + timedelta(days=i)).isoformat() for i in range((today - lo).days + 1)]
    pairs = [(str(e), d) for e, _ in people for d in span]
    enqueue_recompute(pairs, reason)
    return len(pairs)


# ---------------------------------------------------------------- the company's rule

def _rule_json(r) -> dict:
    return {'id': str(r.pk), 'effectiveFrom': r.effective_from.isoformat(), 'days': list(r.days), 'halfDays': r.half_days or {},
            'dayNames': day_names(r.days, r.half_days), 'note': r.note, 'createdAt': r.created_at.isoformat() if r.created_at else None}


def company_rules(user: AuthUser) -> dict:
    """GET /attendance/weekly-off/company: the company's rule and its history, newest first, and the weekdays in force today.
    Before HR sets a rule: no history, and `current` is what most employee records have."""
    cid = _require(user)
    rules = list(CompanyWeeklyOff.objects.for_company(cid).order_by('-effective_from'))
    today = _today()
    if rules:
        cur = next((r for r in rules if r.effective_from <= today), None)
        days = list(cur.days) if cur else []
    else:
        counts = Counter(tuple(sorted(set(w or []))) for w in Employee.objects.for_company(cid).values_list('weekly_off_days', flat=True))
        days = list(counts.most_common(1)[0][0]) if counts else [6]
    half = (cur.half_days or {}) if rules and cur else {}
    return {'rules': [_rule_json(r) for r in rules], 'current': {'days': days, 'halfDays': half, 'dayNames': day_names(days, half)},
            'seeded': bool(rules)}


def set_company_rule(user: AuthUser, body: dict) -> dict:
    """POST /attendance/weekly-off/company {effectiveFrom, days, note?}: the company's weekdays from a date; a rule already
    on that date is replaced. It applies to everyone without their own rule."""
    cid = _require(user)
    frm, days = _date(body.get('effectiveFrom')), _days(body.get('days'))
    half = _half_days(body.get('halfDays'), days)
    note = (body.get('note') or '').strip() or None
    with transaction.atomic():
        ensure_seeded(cid, user.id)
        existing = CompanyWeeklyOff.objects.for_company(cid).filter(effective_from=frm).first()
        before = _rule_json(existing) if existing else None
        if existing:
            existing.days, existing.half_days, existing.note = days, half, note
            existing.save(update_fields=['days', 'half_days', 'note'])
            row = existing
        else:
            row = CompanyWeeklyOff.objects.create(company_id=cid, effective_from=frm, days=days, half_days=half, note=note,
                                                  created_by_id=user.id)
        audit('update' if existing else 'create', 'company_weekly_off', actor_id=user.id, row_id=row.pk, before=before,
              after=_rule_json(row))
        everyone = list(Employee.objects.for_company(cid).values_list('id', flat=True))
        queued = _sync_and_recompute(cid, everyone, frm, 'weekly_off_changed')
    return {'id': str(row.pk), 'recomputeQueued': queued}


def delete_company_rule(user: AuthUser, rule_id: str) -> dict:
    """DELETE /attendance/weekly-off/company/<id>: remove a rule that has not started yet (history is kept)."""
    cid = _require(user)
    row = CompanyWeeklyOff.objects.for_company(cid).filter(pk=parse_uuid(rule_id)).first()
    if not row:
        raise NotFoundError('weekly off rule not found')
    if row.effective_from <= _today():
        raise ConflictError('a rule that has started is history and cannot be removed; add a new rule from a date instead')
    with transaction.atomic():
        before = _rule_json(row)
        row.delete()
        audit('delete', 'company_weekly_off', actor_id=user.id, row_id=rule_id, before=before)
    return {'ok': True}


# ---------------------------------------------------------------- employee overrides

def _placement(company_id: str, today: date) -> dict[str, dict]:
    rows = (EmployeeAssignment.objects.for_company(company_id).filter(valid__contains=today)
            .values('employee_id', 'branch__name_en', 'org_unit__name_en'))
    return {str(r['employee_id']): {'branch': r['branch__name_en'], 'department': r['org_unit__name_en']} for r in rows}


def employee_rules(user: AuthUser, query: dict | None = None) -> dict:
    """GET /attendance/weekly-off/employees?branchId=&orgUnitId=&employeeId=&history=true: people with their own weekly off,
    each rule with its date. Without `history`, the rule in force today and rules still to start."""
    cid = _require(user)
    q = query or {}
    today = _today()
    qs = EmployeeWeeklyOff.objects.for_company(cid).select_related('employee')
    if q.get('employeeId'):
        qs = qs.filter(employee_id=parse_uuid(q['employeeId']))
    for key, col in (('branchId', 'branch_id'), ('orgUnitId', 'org_unit_id')):
        if q.get(key):
            qs = qs.filter(Exists(EmployeeAssignment.objects.for_company(cid).filter(employee_id=OuterRef('employee_id'),
                                                                                valid__contains=today,
                                                                                **{col: parse_uuid(q[key])})))
    rows = list(qs.order_by('employee__emp_code', '-effective_from'))
    if str(q.get('history')).lower() not in ('1', 'true'):
        keep, seen = [], set()
        for r in rows:                                   # newest first per person
            if r.effective_from > today:
                keep.append(r)
            elif r.employee_id not in seen:
                seen.add(r.employee_id)
                keep.append(r)
        rows = keep
    place = _placement(cid, today)
    cur: dict[str, str] = {}
    for r in sorted(rows, key=lambda x: x.effective_from):
        if r.effective_from <= today:
            cur[str(r.employee_id)] = str(r.pk)
    return {'rows': [{'id': str(r.pk), 'employeeId': str(r.employee_id), 'empCode': r.employee.emp_code, 'name': r.employee.name_en,
                      **place.get(str(r.employee_id), {'branch': None, 'department': None}),
                      'effectiveFrom': r.effective_from.isoformat(), 'days': list(r.days), 'halfDays': r.half_days or {},
                      'dayNames': day_names(r.days, r.half_days), 'note': r.note, 'inForce': cur.get(str(r.employee_id)) == str(r.pk)} for r in rows]}


def employee_rules_csv(user: AuthUser, query: dict | None = None) -> tuple[str, str]:
    data = employee_rules(user, query)['rows']
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    w.writerow(['EID', 'Employee name', 'Branch', 'Department', 'Effective from', 'Weekly off days', 'Note'])
    for r in data:
        w.writerow([r['empCode'], r['name'], r['branch'] or '', r['department'] or '', r['effectiveFrom'], r['dayNames'], r['note'] or ''])
    return 'employee-weekly-off.csv', buf.getvalue()


def _set_one(cid: str, user: AuthUser, employee_id, frm: date, days: list[int], note: str | None,
             half: dict | None = None) -> EmployeeWeeklyOff:
    half = half or {}
    existing = EmployeeWeeklyOff.objects.for_company(cid).filter(employee_id=employee_id, effective_from=frm).first()
    if existing:
        before = {'days': list(existing.days), 'halfDays': existing.half_days, 'note': existing.note}
        existing.days, existing.half_days, existing.note = days, half, note
        existing.save(update_fields=['days', 'half_days', 'note'])
        audit('update', 'employee_weekly_off', actor_id=user.id, row_id=existing.pk, before=before,
              after={'days': days, 'halfDays': half, 'note': note, 'effectiveFrom': frm.isoformat()})
        return existing
    row = EmployeeWeeklyOff.objects.create(company_id=cid, employee_id=employee_id, effective_from=frm, days=days,
                                           half_days=half, note=note, created_by_id=user.id)
    audit('create', 'employee_weekly_off', actor_id=user.id, row_id=row.pk,
          after={'employeeId': str(employee_id), 'effectiveFrom': frm.isoformat(), 'days': days, 'halfDays': half, 'note': note})
    return row


def set_employee_rule(user: AuthUser, body: dict) -> dict:
    """POST /attendance/weekly-off/employees {employeeId, effectiveFrom, days, note?}: change one person's weekly off from a date."""
    cid = _require(user)
    eid = parse_uuid(body.get('employeeId'))
    if not Employee.objects.for_company(cid).filter(pk=eid).exists():
        raise NotFoundError('employee not found')
    frm, days = _date(body.get('effectiveFrom')), _days(body.get('days'))
    with transaction.atomic():
        ensure_seeded(cid, user.id)
        row = _set_one(cid, user, eid, frm, days, (body.get('note') or '').strip() or None,
                       _half_days(body.get('halfDays'), days))
        queued = _sync_and_recompute(cid, [eid], frm, 'weekly_off_changed')
    return {'id': str(row.pk), 'recomputeQueued': queued}


def delete_employee_rule(user: AuthUser, rule_id: str) -> dict:
    """DELETE /attendance/weekly-off/employees/<id>: remove one of a person's rules (to correct a mistake)."""
    cid = _require(user)
    row = EmployeeWeeklyOff.objects.for_company(cid).filter(pk=parse_uuid(rule_id)).first()
    if not row:
        raise NotFoundError('weekly off rule not found')
    with transaction.atomic():
        audit('delete', 'employee_weekly_off', actor_id=user.id, row_id=rule_id,
              before={'employeeId': str(row.employee_id), 'effectiveFrom': row.effective_from.isoformat(), 'days': list(row.days)})
        eid, since = row.employee_id, row.effective_from
        row.delete()
        queued = _sync_and_recompute(cid, [eid], since, 'weekly_off_changed')
    return {'ok': True, 'recomputeQueued': queued}


def import_employee_rules(user: AuthUser, body: dict) -> dict:
    """POST /attendance/weekly-off/employees/import {rows: [{empCode, effectiveFrom, days (names or numbers), note?}]}: all rows
    or none; the answer lists each row's problem when any is wrong."""
    cid = _require(user)
    rows = body.get('rows')
    if not isinstance(rows, list) or not rows:
        raise BadRequestError('rows must be a list with at least one row')
    if len(rows) > 2000:
        raise BadRequestError('at most 2000 rows at a time')
    by_code = {code: eid for eid, code in Employee.objects.for_company(cid).values_list('id', 'emp_code')}
    parsed, errors = [], []
    for n, r in enumerate(rows, start=1):
        try:
            code = str(r.get('empCode') or '').strip()
            if code not in by_code:
                raise BadRequestError(f'no employee with ID {code or "(blank)"}')
            raw = r.get('days')
            days = _days(raw) if isinstance(raw, list) else parse_day_names(str(raw or ''))
            parsed.append((by_code[code], _date(r.get('effectiveFrom')), days, (r.get('note') or '').strip() or None))
        except BadRequestError as e:
            errors.append({'row': n, 'error': str(e)})
    if errors:
        raise BadRequestError('the file has rows that cannot be imported; nothing was changed', details={'rows': errors})
    with transaction.atomic():
        ensure_seeded(cid, user.id)
        touched: dict = {}
        for eid, frm, days, note in parsed:
            _set_one(cid, user, eid, frm, days, note)
            touched[eid] = min(frm, touched.get(eid, frm))
        queued = 0
        for since in sorted(set(touched.values())):
            queued += _sync_and_recompute(cid, [e for e, f in touched.items() if f == since], since, 'weekly_off_changed')
    return {'imported': len(parsed), 'recomputeQueued': queued}


def column_edited(company_id: str, employee_id: str, days, actor_id: str | None) -> None:
    """The employee form saved new weekdays on the record. Once the company has rules by date, that is "change from
    today" for this person: their own rule from today, so the resolver agrees with the record."""
    if not _is_seeded(company_id):
        return
    today = _today()
    days = sorted(set(days or []))
    row = EmployeeWeeklyOff.objects.for_company(company_id).filter(employee_id=employee_id, effective_from=today).first()
    if row:
        row.days = days
        row.save(update_fields=['days'])
    else:
        EmployeeWeeklyOff.objects.create(company_id=company_id, employee_id=employee_id, effective_from=today, days=days,
                                         note='Changed on the employee form', created_by_id=actor_id)
    audit('create', 'employee_weekly_off', actor_id=actor_id, after={'employeeId': str(employee_id), 'effectiveFrom': today.isoformat(),
                                                                    'days': days, 'viaForm': True})
    _sync_and_recompute(company_id, [employee_id], today, 'weekly_off_changed')
