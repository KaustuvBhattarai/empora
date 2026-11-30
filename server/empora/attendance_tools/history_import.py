"""
Attendance history import: load RigoHR's past attendance (one day code per person per day) as the historical result for
those dates, marked as imported.

The file is a CSV in either of two layouts:
- wide, like Rigo's Salary Attendance: EID, then one column per day (the header is the date: BS or AD "YYYY-MM-DD", BS
  "MM/DD" or "M/D" with the BS year chosen, or the day number 1..32 with the BS year and month chosen), then the optional
  month totals P, Leave, ABS, UPL and DED;
- long: EID, Date, Code (one row per person per day).
The codes are those of attendance/imported.py (P, WH, NH, AL, SL, UPL, ABS, halves "AL/2", hours "AL(0.183)").

What it does: checks every row, previews, and (only when every row is clean) writes imported_attendance_day. It creates no
punch, penalty, deduction, leave posting, approval or notification. It refuses future dates and dates in a payroll period
whose attendance is locked or whose run is calculated. Importing a day again replaces that day's imported result and
nothing else. The month totals in the file are compared with the days read; a difference is shown as a warning.

Public interface: TEMPLATE, check(company_id, csv, ...), history_check(user, body), history_import(user, body),
batches(user).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction

from rest_framework import serializers

from engines.bs_calendar import BsRangeError, bs_to_ad, parse_bs

from empora.attendance.imported import parse_code
from empora.attendance.summary import TOTALS, number
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.validation import validate
from empora.db.models import (AttendanceImportBatch, Employee, ImportedAttendanceDay, LeaveType, PayrollPeriod, PayrollRun)

from .services import read_csv

MAX_PEOPLE = 3000
MAX_DAYS = 3660
TEMPLATE = ('EID,Employee Name,2083-07-01,2083-07-02,2083-07-03,2083-07-04,P,Leave,ABS,UPL,DED\r\n'
            'E001,Sita Sharma,P,P,AL/2,WH,2.5,0.5,0,0,0\r\n'
            'E002,Ram Thapa,P,NH,UPL,AL(0.5),1.5,0.5,0,1,1\r\n')
CALCULATED = (PayrollRun.Status.COMPUTED, PayrollRun.Status.REVIEWED, PayrollRun.Status.APPROVED, PayrollRun.Status.LOCKED,
              PayrollRun.Status.DISBURSED, PayrollRun.Status.FILED)

_EID = {'eid', 'empcode', 'employeecode', 'employeeid', 'employeeno'}
_DATE = {'date', 'day', 'datebs', 'datead'}
_CODE = {'code', 'daycode', 'attendance', 'status'}
_TOTALS = {'p': 'present', 'present': 'present', 'leave': 'leave', 'abs': 'absent', 'absent': 'absent', 'upl': 'upl',
           'unpaidleave': 'upl', 'ded': 'ded', 'deducted': 'ded', 'deduction': 'ded', 'deducteddays': 'ded',
           'totaldeduction': 'ded'}
_FULL = re.compile(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$')
_MD = re.compile(r'^(\d{1,2})[-/](\d{1,2})$')
_DAYNO = re.compile(r'^(\d{1,2})$')


class CheckIn(serializers.Serializer):
    csv = serializers.CharField(min_length=1, max_length=3_000_000, trim_whitespace=False)
    filename = serializers.CharField(max_length=200, required=False, allow_blank=True, trim_whitespace=False)
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12, required=False)


class ImportIn(CheckIn):
    reason = serializers.CharField(min_length=5, max_length=300)


def _key(h: str) -> str:
    return re.sub(r'[^a-z0-9]', '', (h or '').lower())


# ---------------------------------------------------------------- reading the header

def _resolve_date(h: str, bs_year, bs_month) -> date | None:
    """The AD date a header names, None when it is not a date at all; raises ValueError when it is one that cannot be read."""
    h = h.strip()
    m = _FULL.match(h)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        try:
            if y >= 2070:
                return date.fromisoformat(bs_to_ad(parse_bs(f'{y:04d}-{mo:02d}-{d:02d}')))
            return date(y, mo, d)
        except (BsRangeError, ValueError):
            raise ValueError(f'{h} is not a real date') from None
    m = _MD.match(h)
    if m:
        if not bs_year:
            raise ValueError(f'{h} needs the BS year: choose it above the file')
        try:
            return date.fromisoformat(bs_to_ad(parse_bs(f'{bs_year:04d}-{int(m[1]):02d}-{int(m[2]):02d}')))
        except (BsRangeError, ValueError):
            raise ValueError(f'{h} is not a real BS date in {bs_year}') from None
    m = _DAYNO.match(h)
    if m:
        if not (bs_year and bs_month):
            raise ValueError(f'{h} is a day number: choose the BS year and month above the file')
        try:
            return date.fromisoformat(bs_to_ad(parse_bs(f'{bs_year:04d}-{bs_month:02d}-{int(m[1]):02d}')))
        except (BsRangeError, ValueError):
            raise ValueError(f'day {h} is not in that BS month') from None
    return None


def _date_text(d: date) -> str:
    return f'{bs_label(d)} ({d.isoformat()})'


# ---------------------------------------------------------------- blocked dates

def blocked_dates(company_id: str, dates: set[date]) -> dict[date, str]:
    """Dates that cannot take imported attendance: in a period whose attendance is locked, or whose regular run is
    calculated (computed or later and not cancelled)."""
    if not dates:
        return {}
    lo, hi = min(dates), max(dates)
    periods = list(PayrollPeriod.objects.for_company(company_id).filter(start_ad__lte=hi, end_ad__gte=lo)
                   .values('id', 'bs_year', 'bs_month', 'start_ad', 'end_ad', 'attendance_locked_at', 'attendance_cutoff'))
    calculated = set(PayrollRun.objects.for_company(company_id).filter(period_id__in=[p['id'] for p in periods], run_type=PayrollRun.RunType.REGULAR,
                                               status__in=CALCULATED).values_list('period_id', flat=True))
    out: dict[date, str] = {}
    for d in dates:
        for p in periods:
            if not p['start_ad'] <= d <= p['end_ad']:
                continue
            locked = p['attendance_locked_at'] is not None and (p['attendance_cutoff'] is None
                                                                 or d <= p['attendance_cutoff'])
            if locked:
                out[d] = 'its payroll period has locked attendance'
            elif p['id'] in calculated:
                out[d] = 'its payroll period is already calculated'
    return out


# ---------------------------------------------------------------- checking a file

def _leave_codes(company_id: str) -> set[str]:
    return {c.strip().upper() for c in LeaveType.objects.for_company(company_id).values_list('code', flat=True) if c}


def check(company_id: str, csv: str, *, bs_year: int | None = None, bs_month: int | None = None,
          self_employee_id: str | None = None) -> dict:
    """Read every row. Returns {'rows': [...], 'errors': [file-level problems], 'warnings': [...], 'people', 'days',
    'replaces'}; each row carries its parsed days under '_cells' (the caller strips them for the preview)."""
    table = read_csv(csv)
    if not table:
        return {'rows': [], 'errors': ['The file is empty.'], 'warnings': [], 'people': 0, 'days': 0, 'replaces': 0}
    header = table[0]
    keys = [_key(h) for h in header]
    i_eid = next((i for i, k in enumerate(keys) if k in _EID), -1)
    if i_eid < 0:
        return _fail('The first column must be EID (the employee code). Download the template.')
    i_date = next((i for i, k in enumerate(keys) if k in _DATE), -1)
    i_code = next((i for i, k in enumerate(keys) if k in _CODE), -1)
    long = i_date >= 0 and i_code >= 0
    errors: list[str] = []
    day_cols: dict[int, date] = {}
    total_cols: dict[int, str] = {}
    if not long:
        for i, h in enumerate(header):
            if i == i_eid:
                continue
            if keys[i] in _TOTALS:
                total_cols[i] = _TOTALS[keys[i]]
                continue
            try:
                d = _resolve_date(h, bs_year, bs_month)
            except ValueError as e:
                errors.append(str(e))
                continue
            if d is not None:
                if d in day_cols.values():
                    errors.append(f'The date {_date_text(d)} has two columns.')
                day_cols[i] = d
        if not day_cols and not errors:
            return _fail('No day columns found. The header of each day must be its date (for example 2083-07-01), or '
                         'use the EID, Date, Code layout. Download the template.')
    if errors:
        return {'rows': [], 'errors': errors[:20], 'warnings': [], 'people': 0, 'days': 0, 'replaces': 0}

    leave_codes = _leave_codes(company_id)
    today = npt_today()
    by_emp: dict[str, dict] = {}                       # EID -> {'line', 'cells': {date: (code, shares)}, 'totals', 'errors'}
    order: list[str] = []
    for n, cells in enumerate(table[1:], start=2):
        def cell(i, cells=cells):
            return cells[i].strip() if 0 <= i < len(cells) else ''
        code = cell(i_eid)
        if not code:
            if any(c.strip() for c in cells):
                by_emp.setdefault(f'#{n}', {'line': n, 'empCode': '', 'cells': {}, 'totals': {}, 'errors': ['EID is empty'],
                                            'warnings': []})
                order.append(f'#{n}')
            continue
        if code in by_emp and not long:
            by_emp[code]['errors'].append(f'EID {code} is in the file twice (line {n})')
            continue
        row = by_emp.get(code)
        if row is None:
            row = by_emp[code] = {'line': n, 'empCode': code, 'cells': {}, 'totals': {}, 'errors': [], 'warnings': []}
            order.append(code)
        pairs = []
        if long:
            raw_date = cell(i_date)
            try:
                d = _resolve_date(raw_date, bs_year, bs_month)
            except ValueError as e:
                d = None
                row['errors'].append(f'line {n}: {e}')
            else:
                if d is None:
                    row['errors'].append(f'line {n}: {raw_date or "the date"} is not a date')
            if d is not None:
                pairs.append((d, cell(i_code)))
        else:
            pairs = [(d, cell(i)) for i, d in day_cols.items()]
            for i, name in total_cols.items():
                text = cell(i)
                if text and text not in ('-', '–', '—'):
                    try:
                        row['totals'][name] = Decimal(text)
                    except InvalidOperation:
                        row['errors'].append(f'{header[i]} must be a number of days')
        for d, text in pairs:
            try:
                parsed = parse_code(text, leave_codes)
            except ValueError as e:
                row['errors'].append(f'{_date_text(d)}: {e}')
                continue
            if parsed is None:
                continue
            if d in row['cells']:
                row['errors'].append(f'{_date_text(d)} is in the file twice')
                continue
            if d > today:
                row['errors'].append(f'{_date_text(d)} is in the future')
                continue
            row['cells'][d] = parsed

    if len(by_emp) > MAX_PEOPLE:
        return _fail(f'The file has more than {MAX_PEOPLE} people; split it.')
    all_dates = {d for r in by_emp.values() for d in r['cells']}
    if len(all_dates) > MAX_DAYS:
        return _fail('The file spans too many dates; split it.')
    blocked = blocked_dates(company_id, all_dates)
    people = {e['emp_code']: e for e in Employee.objects.for_company(company_id)
              .filter(emp_code__in=[r['empCode'] for r in by_emp.values() if r['empCode']])
              .values('id', 'emp_code', 'name_en', 'join_date', 'exit_date')}
    existing: dict[str, set[date]] = {}
    if all_dates:
        for eid, d in (ImportedAttendanceDay.objects.for_company(company_id)
                       .filter(employee_id__in=[p['id'] for p in people.values()], local_date__range=(min(all_dates), max(all_dates)))
                       .values_list('employee_id', 'local_date')):
            existing.setdefault(str(eid), set()).add(d)

    rows, warnings = [], []
    for key in order:
        r = by_emp[key]
        e = people.get(r['empCode'])
        r['employeeId'] = str(e['id']) if e else None
        r['name'] = e['name_en'] if e else None
        if r['empCode'] and not e:
            r['errors'].append(f"no employee with EID {r['empCode']}")
        elif e and self_employee_id and str(e['id']) == str(self_employee_id):
            r['errors'].append('your own attendance must be imported by another HR user')
        if e:
            for d in sorted(r['cells']):
                if e['join_date'] and d < e['join_date']:
                    r['warnings'].append(f'{_date_text(d)} is before the employee joined: not imported')
                    del r['cells'][d]
                elif e['exit_date'] and d > e['exit_date']:
                    r['warnings'].append(f'{_date_text(d)} is after the employee left: not imported')
                    del r['cells'][d]
        gone = sorted(d for d in r['cells'] if d in blocked)
        for d in gone[:5]:
            r['errors'].append(f'{_date_text(d)}: {blocked[d]}')
        if len(gone) > 5:
            r['errors'].append(f'{len(gone) - 5} more dates are in locked or calculated payroll periods')
        sums = dict.fromkeys(TOTALS, Decimal(0))
        for _, shares in r['cells'].values():
            for k in TOTALS:
                sums[k] += shares[k]
        # The file's own month totals against the days read (shown, never blocking: Rigo counts some days its own way).
        for name, mine in (('present', sums['present']), ('leave', sums['leave']), ('absent', sums['absent']),
                           ('upl', sums['upl']), ('ded', sums['absent'] + sums['upl'])):
            if name in r['totals'] and abs(r['totals'][name] - mine) > Decimal('0.01'):
                label = {'present': 'P', 'leave': 'Leave', 'absent': 'ABS', 'upl': 'UPL', 'ded': 'DED'}[name]
                r['warnings'].append(f"{label} in the file is {number(r['totals'][name])}; the days add up to {number(mine)}")
        ds = sorted(r['cells'])
        rows.append({'line': r['line'], 'empCode': r['empCode'], 'employeeId': r['employeeId'], 'name': r['name'],
                     'days': len(ds), 'from': ds[0].isoformat() if ds else None, 'to': ds[-1].isoformat() if ds else None,
                     'replaces': len(set(ds) & existing.get(r['employeeId'] or '', set())),
                     'totals': {k: number(sums[k]) for k in TOTALS},
                     'codes': {d.isoformat(): r['cells'][d][0] for d in ds[:40]},
                     'errors': r['errors'], 'warnings': r['warnings'], '_cells': r['cells']})
        if r['empCode'] and e and not r['cells'] and not r['errors']:
            rows[-1]['errors'].append('no day has a code')
    warnings = [f"Line {r['line']} {r['empCode']}: {w}" for r in rows for w in r['warnings']][:50]
    return {'rows': rows, 'errors': [], 'warnings': warnings, 'people': sum(1 for r in rows if r['days']),
            'days': sum(r['days'] for r in rows), 'replaces': sum(r['replaces'] for r in rows)}


def _fail(message: str) -> dict:
    return {'rows': [], 'errors': [message], 'warnings': [], 'people': 0, 'days': 0, 'replaces': 0}


# ---------------------------------------------------------------- actions

def _require(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _self(user: AuthUser) -> str | None:
    return str(user.employee_id) if user.employee_id else None


def _preview(out: dict) -> dict:
    rows = [{k: v for k, v in r.items() if k != '_cells'} for r in out['rows']]
    return {**{k: v for k, v in out.items() if k != 'rows'}, 'rows': rows,
            'valid': sum(1 for r in rows if not r['errors']), 'invalid': sum(1 for r in rows if r['errors'])}


def history_check(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/history-import/check: the preview. Writes nothing."""
    company_id = _require(user)
    b = validate(CheckIn, body)
    return _preview(check(company_id, b['csv'], bs_year=b.get('bsYear'), bs_month=b.get('bsMonth'),
                          self_employee_id=_self(user)))


def history_import(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/history-import/import: write every day, only when every row is clean."""
    company_id = _require(user)
    b = validate(ImportIn, body)
    out = check(company_id, b['csv'], bs_year=b.get('bsYear'), bs_month=b.get('bsMonth'), self_employee_id=_self(user))
    if out['errors']:
        raise BadRequestError(out['errors'][0])
    bad = [r for r in out['rows'] if r['errors']]
    if bad:
        raise BadRequestError(f'{len(bad)} row(s) have problems; fix them and upload again',
                              {'rows': [{'line': r['line'], 'errors': r['errors']} for r in bad[:50]]})
    rows = [r for r in out['rows'] if r['_cells']]
    if not rows:
        raise BadRequestError('The file has no days to import.')
    dates = [d for r in rows for d in r['_cells']]
    with transaction.atomic():
        batch = AttendanceImportBatch.objects.create(
            company_id=company_id, filename=b.get('filename') or None, reason=b['reason'].strip(), people=len(rows),
            days=len(dates), replaced=out['replaces'], date_from=min(dates), date_to=max(dates), imported_by_id=user.id)
        for r in rows:
            mine = r['_cells']
            # Only these days of this person: whatever was imported for them before is replaced, nothing else is touched.
            ImportedAttendanceDay.objects.for_company(company_id).filter(employee_id=r['employeeId'],
                                                                         local_date__in=list(mine)).delete()
            ImportedAttendanceDay.objects.bulk_create([
                ImportedAttendanceDay(employee_id=r['employeeId'], local_date=d, code=code, batch=batch,
                                      **{k: shares[k] for k in TOTALS})
                for d, (code, shares) in mine.items()])
        audit('import', 'attendance_import_batch', actor_id=user.id, row_id=str(batch.id),
              after={'filename': b.get('filename') or None, 'reason': b['reason'].strip(), 'people': len(rows),
                     'days': len(dates), 'replaced': out['replaces'], 'from': min(dates).isoformat(),
                     'to': max(dates).isoformat()})
    return {'batchId': str(batch.id), 'people': len(rows), 'days': len(dates), 'replaced': out['replaces'],
            'from': min(dates).isoformat(), 'to': max(dates).isoformat()}


def batches(user: AuthUser) -> dict:
    """GET /attendance-tools/history-import/batches: the files loaded so far, newest first."""
    company_id = _require(user)
    rows = (AttendanceImportBatch.objects.for_company(company_id).order_by('-created_at')[:50]
            .values('id', 'filename', 'reason', 'people', 'days', 'replaced', 'date_from', 'date_to', 'created_at',
                    'imported_by__name'))
    return {'batches': [{'id': str(r['id']), 'filename': r['filename'], 'reason': r['reason'], 'people': r['people'],
                         'days': r['days'], 'replaced': r['replaced'], 'from': r['date_from'], 'to': r['date_to'],
                         'createdAt': r['created_at'], 'by': r['imported_by__name']} for r in rows]}
