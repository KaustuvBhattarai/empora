"""
Manual attendance record (AT-21), as Rigo's Manual Attendance Record: month-level attendance for the people whose
attendance is not taken from punches. Only employees whose ATT Mode is Manual in their attendance rules (rules.py,
Rigo's "Manual Attendance Upload") are listed and may have a record; anyone else is refused.

One record per employee and BS month (manual_attendance_month): Deducted days (required; Pay days = Month days -
Deducted days), and the optional records Present days, Paid leave days, Unpaid leave days and Absent days, which are
kept as entered ("Data validation is not checked for optional records"), and overtime hours by overtime type.

The pay run (payroll/runs.py) counts a manual employee's Deducted days as the month's loss of pay in place of their
attendance days, whatever the punches say; their days are not checked for missing attendance. A manual employee with
no record for the month is named in pre-flight. A month whose payroll is locked can no longer change.

HR and attendance admins add or edit one record at a time (Add Time Record) or upload a CSV with Rigo's column names.

Public interface:
- deducted_days_by_employee(company_id, bs_year, bs_month) -> {employee_id: Decimal} (manual employees with a record)
- manual_without_record(company_id, bs_year, bs_month, employee_ids) -> [employee ids]
- list_month(user, query), save_record(user, body), MANUAL_TEMPLATE, check_csv(...), csv_check(user, body),
  csv_import(user, body)
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_module
from empora.core.bsdate import bs_month_name
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee, EmployeeAttendanceRule, ManualAttendanceMonth

# (API key, column, Rigo's name)
DAY_FIELDS = (
    ('deductedDays', 'deducted_days', 'Deducted days'),
    ('presentDays', 'present_days', 'Present days'),
    ('paidLeaveDays', 'paid_leave_days', 'Paid leave days'),
    ('unpaidLeaveDays', 'unpaid_leave_days', 'Unpaid leave days'),
    ('absentDays', 'absent_days', 'Absent days'),
)
MAX_DAYS = 32


def _days(required: bool = False) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0), max_value=Decimal(MAX_DAYS),
                                    required=required, default=None if not required else serializers.empty,
                                    allow_null=not required, coerce_to_string=False)


class MonthQuery(serializers.Serializer):
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    branchId = serializers.UUIDField(required=False)
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)


class RecordIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    deductedDays = _days(required=True)
    presentDays = _days()
    paidLeaveDays = _days()
    unpaidLeaveDays = _days()
    absentDays = _days()
    # Overtime hours by overtime type id (AT-17); an empty or zero entry is left out.
    otHours = serializers.DictField(child=serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal(0),
                                                                   max_value=Decimal(400), coerce_to_string=False),
                                    required=False, default=dict)


class CsvIn(serializers.Serializer):
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    csv = serializers.CharField(min_length=1, max_length=1_000_000, trim_whitespace=False)
    filename = serializers.CharField(max_length=200, required=False, allow_blank=True, trim_whitespace=False)


# ---------------------------------------------------------------- reading

def manual_ids(company_id: str) -> set[str]:
    """Employees whose ATT Mode is Manual."""
    return {str(i) for i in EmployeeAttendanceRule.objects.for_company(company_id)
            .filter(attendance_mode=EmployeeAttendanceRule.Mode.MANUAL).values_list('employee_id', flat=True)}


def deducted_days_by_employee(company_id: str, bs_year: int, bs_month: int) -> dict[str, Decimal]:
    """The month's Deducted days of each manual employee with a record (what the pay run counts as loss of pay)."""
    manual = manual_ids(company_id)
    return {str(e): d for e, d in ManualAttendanceMonth.objects.for_company(company_id)
            .filter(bs_year=bs_year, bs_month=bs_month, employee_id__in=manual)
            .values_list('employee_id', 'deducted_days') if str(e) in manual}


def record_ot_minutes(company_id: str, employee_id: str, bs_year: int, bs_month: int) -> dict[str, int]:
    """The overtime minutes by type of the person's record for the month (paid by type, AT-17)."""
    v = (ManualAttendanceMonth.objects.for_company(company_id).filter(employee_id=employee_id, bs_year=bs_year,
                                                                      bs_month=bs_month)
         .values_list('ot_minutes', flat=True).first())
    return {str(k): int(m) for k, m in (v or {}).items() if int(m) > 0}


def manual_without_record(company_id: str, bs_year: int, bs_month: int, employee_ids) -> list[str]:
    """Of these employees, the manual ones with no record for the month."""
    wanted = {str(i) for i in employee_ids} & manual_ids(company_id)
    have = deducted_days_by_employee(company_id, bs_year, bs_month)
    return sorted(wanted - set(have))


def _require(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _num(v) -> float | None:
    if v is None:
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def _period(company_id: str, y: int, m: int) -> dict:
    from .services import month_locked
    b = bs_month_bounds(y, m)
    return {'bsYear': y, 'bsMonth': m, 'name': bs_month_name(y, m), 'monthDays': b['days'], 'startAd': b['startAd'],
            'endAd': b['endAd'], 'locked': month_locked(company_id, y, m)}


def _people(company_id: str):
    from .rules import _people as people
    return people(company_id).filter(pk__in=manual_ids(company_id))


def _record_out(r: dict | None, month_days: int) -> dict | None:
    if not r:
        return None
    return {**{k: _num(r[c]) for k, c, _ in DAY_FIELDS}, 'payDays': _num(Decimal(month_days) - r['deducted_days']),
            'otHours': {k: _num(Decimal(v) / 60) for k, v in (r['ot_minutes'] or {}).items()},
            'updatedAt': r['updated_at'], 'updatedBy': r['updated_by_name']}


def list_month(user: AuthUser, query: dict) -> dict:
    """GET /attendance-tools/manual-month?bsYear&bsMonth: every employee on manual attendance with their record."""
    company_id = _require(user)
    q = plain(validate(MonthQuery, query))
    y, m = q['bsYear'], q['bsMonth']
    period = _period(company_id, y, m)
    people = _people(company_id)
    if q.get('branchId'):
        people = people.filter(branch_id=q['branchId'])
    if (q.get('q') or '').strip():
        s = q['q'].strip()
        from django.db.models import Q
        people = people.filter(Q(name_en__icontains=s) | Q(emp_code__icontains=s))
    people = list(people.values('id', 'emp_code', 'name_en', 'branch_name', 'unit_name'))
    records = {str(r['employee_id']): r for r in ManualAttendanceMonth.objects.for_company(company_id)
               .filter(bs_year=y, bs_month=m, employee_id__in=[p['id'] for p in people])
               .values('employee_id', *(c for _, c, _ in DAY_FIELDS), 'ot_minutes', 'updated_at',
                       updated_by_name=F('updated_by__name'))}
    rows = [{'employeeId': str(p['id']), 'empCode': p['emp_code'], 'name': p['name_en'], 'branch': p['branch_name'],
             'department': p['unit_name'], 'monthDays': period['monthDays'],
             'record': plain(_record_out(records.get(str(p['id'])), period['monthDays']))} for p in people]
    rows.sort(key=lambda r: collate_key(r['empCode']))
    return {'period': period, 'rows': rows,
            'counts': {'people': len(rows), 'recorded': sum(1 for r in rows if r['record'])}}


# ---------------------------------------------------------------- saving

def _ot_minutes(company_id: str, hours: dict) -> dict:
    """Overtime hours by type id as whole minutes, for known overtime types only (AT-17)."""
    if not hours:
        return {}
    from empora.db.models import OtType
    known = {str(i) for i in OtType.objects.for_company(company_id).filter(pk__in=[k for k in hours if _uuid_like(k)])
             .values_list('id', flat=True)}
    unknown = [k for k in hours if k not in known]
    if unknown:
        raise BadRequestError('unknown overtime type', {'fields': {'otHours': 'unknown overtime type'}})
    return {k: int((Decimal(str(v)) * 60).to_integral_value()) for k, v in hours.items() if Decimal(str(v)) > 0}


def _uuid_like(s: str) -> bool:
    return bool(re.fullmatch(r'[0-9a-fA-F-]{36}', str(s)))


def _write(company_id: str, employee_id: str, y: int, m: int, values: dict, ot: dict, actor_id: str) -> None:
    month_days = bs_month_bounds(y, m)['days']
    if values['deducted_days'] > month_days:
        raise BadRequestError(f'Deducted days cannot be more than the {month_days} days of {bs_month_name(y, m)}',
                              {'fields': {'deductedDays': f'at most {month_days}'}})
    before = (ManualAttendanceMonth.objects.for_company(company_id).filter(employee_id=employee_id, bs_year=y, bs_month=m)
              .values(*(c for _, c, _ in DAY_FIELDS), 'ot_minutes').first())
    ManualAttendanceMonth.objects.for_company(company_id).update_or_create(
        employee_id=employee_id, bs_year=y, bs_month=m,
        defaults={**values, 'ot_minutes': ot, 'updated_by_id': actor_id, 'updated_at': Now()})
    after = {**values, 'ot_minutes': ot}
    if plain(before) != plain(after):
        audit('update' if before else 'create', 'manual_attendance_month', actor_id=actor_id,
              row_id=f'{employee_id}:{y}-{m:02d}', before=plain(before), after=plain({**after, 'employeeId': employee_id}))


def _assert_open(company_id: str, y: int, m: int) -> None:
    from .services import month_locked
    if month_locked(company_id, y, m):
        raise ConflictError(f'{bs_month_name(y, m)} payroll is locked; its attendance can no longer change')


def _assert_manual(company_id: str, employee_id: str) -> dict:
    e = (Employee.objects.for_company(company_id).filter(pk=employee_id, status=Employee.Status.ACTIVE)
         .values('id', 'emp_code', 'name_en').first())
    if not e:
        raise NotFoundError('employee not found')
    if str(e['id']) not in manual_ids(company_id):
        raise BadRequestError(f"{e['name_en']} ({e['emp_code']}) takes attendance from punches (ATT Mode Auto). Set ATT "
                              'Mode to Manual in their attendance rules first.', {'code': 'not_manual'})
    return e


def save_record(user: AuthUser, body: dict) -> dict:
    """PUT /attendance-tools/manual-month: add or change one person's record for a month."""
    company_id = _require(user)
    b = validate(RecordIn, body)
    y, m = b['bsYear'], b['bsMonth']
    eid = str(parse_uuid(str(b['employeeId'])))
    e = _assert_manual(company_id, eid)
    assert_not_self(user, eid)
    _assert_open(company_id, y, m)
    values = {c: (b.get(k) if b.get(k) is not None else Decimal(0)) for k, c, _ in DAY_FIELDS}
    with transaction.atomic():
        _write(company_id, eid, y, m, values, _ot_minutes(company_id, b.get('otHours') or {}), user.id)
    out = list_month(user, {'bsYear': y, 'bsMonth': m})
    return {'row': next(r for r in out['rows'] if r['employeeId'] == str(e['id'])), 'period': out['period']}


# ---------------------------------------------------------------- CSV

MANUAL_TEMPLATE = ('EID,Employee Name,Deducted days,Present days,Paid leave days,Unpaid leave days,Absent days\r\n'
                   'E001,Sita Sharma,2,26,1,1,1\r\n')
_EMPTY = {'', '-', '–', '—'}


def _header_key(h: str) -> str:
    return re.sub(r'[^a-z0-9]', '', h.lower())


HEADER = {_header_key(name): key for key, _, name in DAY_FIELDS}
HEADER.update({_header_key(k): k for k, _, _ in DAY_FIELDS})
HEADER.update({'eid': 'empCode', 'empcode': 'empCode', 'employeecode': 'empCode', 'employeeid': 'empCode',
               'paidleave': 'paidLeaveDays', 'unpaidleave': 'unpaidLeaveDays', 'absent': 'absentDays',
               'present': 'presentDays', 'deducted': 'deductedDays'})


def check_csv(company_id: str, y: int, m: int, csv: str, self_employee_id: str | None = None) -> dict:
    """Read every row: the employee by EID (on manual attendance), Deducted days (required, at most the month's days)
    and the optional day columns."""
    from .services import read_csv
    table = read_csv(csv)
    if not table:
        return {'rows': [], 'errors': ['The file is empty.']}
    keys = [HEADER.get(_header_key(h)) for h in table[0]]
    if 'empCode' not in keys or 'deductedDays' not in keys:
        return {'rows': [], 'errors': ['The file needs the EID and Deducted days columns. Download the template.']}
    month_days = bs_month_bounds(y, m)['days']
    codes = {r[keys.index('empCode')].strip() for r in table[1:] if len(r) > keys.index('empCode')}
    people = {e['emp_code']: e for e in Employee.objects.for_company(company_id)
              .filter(emp_code__in=codes, status=Employee.Status.ACTIVE).values('id', 'emp_code', 'name_en')}
    manual = manual_ids(company_id)
    rows, seen = [], set()
    for n, cells in enumerate(table[1:], start=2):
        cell = {k: (cells[i] if i < len(cells) else '') for i, k in enumerate(keys) if k}
        code = cell.get('empCode', '').strip()
        errors: list[str] = []
        e = people.get(code)
        if not code:
            errors.append('EID is empty')
        elif not e:
            errors.append(f'no active employee with EID {code}')
        elif str(e['id']) not in manual:
            errors.append(f'{code} takes attendance from punches (ATT Mode Auto)')
        elif code in seen:
            errors.append(f'EID {code} is in the file twice')
        elif self_employee_id and str(e['id']) == str(self_employee_id):
            errors.append('your own attendance must be entered by another HR user')
        seen.add(code)
        values = {}
        for k, c, name in DAY_FIELDS:
            text = cell.get(k, '').strip()
            if text in _EMPTY:
                if k == 'deductedDays':
                    errors.append('Deducted days is empty')
                values[c] = Decimal(0)
                continue
            try:
                v = Decimal(text)
            except InvalidOperation:
                errors.append(f'{name} must be a number of days')
                continue
            if v < 0 or v > MAX_DAYS or v != v.quantize(Decimal('0.01')):
                errors.append(f'{name} must be between 0 and {MAX_DAYS} days, with at most two decimals')
                continue
            values[c] = v
        if values.get('deducted_days', Decimal(0)) > month_days:
            errors.append(f'Deducted days cannot be more than the {month_days} days of the month')
        rows.append({'line': n, 'empCode': code, 'employeeId': str(e['id']) if e else None,
                     'name': e['name_en'] if e else None,
                     'values': {k: _num(values.get(c)) for k, c, _ in DAY_FIELDS}, 'errors': errors})
    return {'rows': rows, 'errors': []}


def _self_of(user: AuthUser) -> str | None:
    return str(user.employee_id) if user.employee_id else None


def csv_check(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/manual-month/check: the preview of a monthly days file."""
    company_id = _require(user)
    b = validate(CsvIn, body)
    out = check_csv(company_id, b['bsYear'], b['bsMonth'], b['csv'], _self_of(user))
    return {**out, 'valid': sum(1 for x in out['rows'] if not x['errors']),
            'invalid': sum(1 for x in out['rows'] if x['errors'])}


def csv_import(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/manual-month/import: save every row, only when every row is clean."""
    company_id = _require(user)
    b = validate(CsvIn, body)
    y, m = b['bsYear'], b['bsMonth']
    _assert_open(company_id, y, m)
    out = check_csv(company_id, y, m, b['csv'], _self_of(user))
    if out['errors'] or not out['rows']:
        raise BadRequestError(out['errors'][0] if out['errors'] else 'The file has no rows.')
    bad = [r for r in out['rows'] if r['errors']]
    if bad:
        raise BadRequestError(f"{len(bad)} row(s) have problems; fix them and upload again",
                              {'rows': [{'line': r['line'], 'errors': r['errors']} for r in bad[:50]]})
    with transaction.atomic():
        for r in out['rows']:
            values = {c: Decimal(str(r['values'][k] or 0)) for k, c, _ in DAY_FIELDS}
            existing = (ManualAttendanceMonth.objects.for_company(company_id)
                        .filter(employee_id=r['employeeId'], bs_year=y, bs_month=m).values_list('ot_minutes', flat=True).first())
            _write(company_id, r['employeeId'], y, m, values, existing or {}, user.id)
        audit('import', 'manual_attendance_month', actor_id=user.id, row_id=f'{y}-{m:02d}',
              after={'rows': len(out['rows']), 'filename': b.get('filename') or None})
    return {'saved': len(out['rows']), 'period': _period(company_id, y, m)}
