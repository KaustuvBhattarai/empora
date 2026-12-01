"""
Opening leave balances at go-live (AD-3, Rigo's Initial Setup › Opening Leaves and Workdays: Previous Year Balance,
Current Year Balance, Total Leaves Taken, Total Opening Leaves). The import is modelled on the payroll opening import
(payroll/compliance.import_openings): all rows or none, at most 5,000 rows, errors listed by row; here with a dry run
that previews the rows and the totals per leave type first.

The go-live month is a BS month ('YYYY-MM', leave.policy.accrualStartsBsMonth): Empora runs leave from its first day.
Each row of the file (emp_code, leave_type_code, previous_year_balance, current_year_balance, taken) becomes ledger
rows with ref_type 'opening', posted by the importer:

- previous_year_balance: dated the last day of the employee's previous leave year, so it shows as Opening. It is a
  carry-forward row, with the type's expiry when its carried leave expires (as year_end does), and its note marks that
  year end as closed for the type, so the year-end job does not carry or lapse it a second time;
- current_year_balance (earned this leave year up to go-live): an allocation for annual types, which stops a second
  grant this fiscal year (accrual.allocate_annual_leave), else an accrual; dated the day before go-live;
- taken (this leave year up to go-live): a usage row (negative) dated the day before go-live.

Accrual (accrual.run_monthly_accrual, run_leave_catch_up) skips months before the go-live month: Rigo's figures
already hold them. Importing again replaces an employee's opening rows for that type, so the same file gives the same
balances; it is refused for an employee who already has leave requests, accruals or a year end in Empora from
go-live on, or a month-end balance set at any date (LV-6; later fixes are leave adjustments). Every imported row is
audited.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction

from engines.bs_calendar import BsDate, ad_to_bs, bs_month_bounds, fiscal_year_of, format_bs

from empora.core.audit import audit
from empora.core.auth import MODULE_ROLES, AuthUser, has_module, is_self
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.settings_store import get_setting, put_setting
from empora.db.models import Employee, LeaveLedger, LeaveRequest, LeaveType

from .accrual import BALANCE_SET
from .service import Reason, dec, num, round2
from .year_end import leave_year_mode, year_end_of

REF = 'opening'
MAX_ROWS = 5000
MAX_DAYS = Decimal('999')
COLUMNS = ('emp_code', 'leave_type_code', 'previous_year_balance', 'current_year_balance', 'taken')
_MONTH = re.compile(r'^(\d{4})-(0[1-9]|1[0-2])$')
# Rigo's headers in its template, and spellings HR may type, for each column.
_ALIASES = {
    'emp_code': ('emp_code', 'employee_code', 'ein', 'code', 'employee_id'),
    'leave_type_code': ('leave_type_code', 'leave_type', 'leave', 'type'),
    'previous_year_balance': ('previous_year_balance', 'previous_balance', 'prev_year_balance', 'opening_balance'),
    'current_year_balance': ('current_year_balance', 'current_balance', 'earned'),
    'taken': ('taken', 'total_leaves_taken', 'leaves_taken', 'used'),
}


def _company(user: AuthUser) -> str:
    if user.must_change_password:
        raise ForbiddenError('password change required')
    if not has_module(user, 'attendance'):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['attendance'])}")
    if not user.company_id:
        raise ForbiddenError('user is not attached to a company')
    return user.company_id


def accrual_starts(company_id) -> tuple[int, int] | None:
    """The go-live BS (year, month) from leave.policy.accrualStartsBsMonth, or None."""
    policy = get_setting(str(company_id), 'leave.policy') or {}
    m = _MONTH.match(str(policy.get('accrualStartsBsMonth') or '')) if isinstance(policy, dict) else None
    return (int(m.group(1)), int(m.group(2))) if m else None


def _month(text: str | None) -> tuple[int, int] | None:
    m = _MONTH.match((text or '').strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def _go_live(company_id: str, asked: str | None) -> tuple[int, int]:
    stored = accrual_starts(company_id)
    wanted = _month(asked) if asked else None
    if asked and wanted is None:
        raise BadRequestError('goLiveMonth must be a BS month as YYYY-MM')
    if stored and wanted and stored != wanted:
        raise BadRequestError(f'the go-live month is already {stored[0]}-{stored[1]:02d} (Leave settings); '
                              'import with that month')
    if not (stored or wanted):
        raise BadRequestError('choose the go-live month (the BS month Empora starts leave from)')
    return stored or wanted


def _dates(go: tuple[int, int]) -> dict:
    start = date.fromisoformat(bs_month_bounds(*go)['startAd'])
    fy = fiscal_year_of(BsDate(go[0], go[1], 1))
    return {'goLive': start, 'dayBefore': start - timedelta(days=1), 'fyStart': date.fromisoformat(fy.start_ad),
            'firstMonthOfYear': start == date.fromisoformat(fy.start_ad)}


def _locked(company_id: str, employee_ids, go_live: date) -> set[str]:
    """Employees with leave activity in Empora from go-live on: a request, an accrual, a year end or any other posting."""
    ids = list(employee_ids)
    ledger = LeaveLedger.objects.for_company(company_id).filter(employee_id__in=ids)
    posted = ledger.filter(effective_date__gte=go_live).exclude(ref_type=REF).values_list('employee_id', flat=True)
    asked = (LeaveRequest.objects.for_company(company_id).filter(employee_id__in=ids, to_date__gte=go_live)
             .exclude(status=LeaveRequest.Status.CANCELLED).values_list('employee_id', flat=True))
    year_end = (ledger.filter(ref_type='year_end', effective_date__gte=go_live - timedelta(days=1))
                .values_list('employee_id', flat=True))
    # A balance set or imported as of a month end (LV-6, month_end.py) at any date: it was worked out from the rows
    # before it, so opening rows added under it would count Rigo's figures twice.
    month_end = ledger.filter(ref_type__in=(BALANCE_SET, 'balance_import')).values_list('employee_id', flat=True)
    return {str(x) for x in (*posted, *asked, *year_end, *month_end)}


def _column(h: str) -> str | None:
    key = re.sub(r'[^a-z0-9]+', '_', (h or '').strip().lstrip('﻿').lower()).strip('_')
    return next((c for c, names in _ALIASES.items() if key in names), None)


def _days(text: str, label: str, errors: list, row: int) -> Decimal | None:
    t = (text or '').replace(',', '').strip() or '0'
    try:
        v = Decimal(t)
    except InvalidOperation:
        errors.append({'row': row, 'message': f'{label}: "{text}" is not a number'})
        return None
    if not v.is_finite() or v < 0 or v > MAX_DAYS:
        errors.append({'row': row, 'message': f'{label}: must be between 0 and {MAX_DAYS} days'})
        return None
    if v != v.quantize(Decimal('0.001')):
        errors.append({'row': row, 'message': f'{label}: at most 3 decimals'})
        return None
    return v


def _parse(company_id: str, user: AuthUser, text: str | None, go: tuple[int, int]) -> tuple[list[dict], list[dict]]:
    if not text or not text.strip():
        raise BadRequestError('send the CSV as a text/csv body or {"csv": "..."}')
    rows = list(csv.reader(io.StringIO(text.lstrip('﻿'))))
    if len(rows) < 2:
        raise BadRequestError('the CSV needs a header row and at least one data row')
    if len(rows) > MAX_ROWS + 1:
        raise BadRequestError(f'the CSV has more than {MAX_ROWS:,} data rows; split the file')
    header = [_column(h) for h in rows[0]]
    missing = [c for c in ('emp_code', 'leave_type_code') if c not in header]
    if missing:
        raise BadRequestError(f"missing column {', '.join(missing)}")
    dates = _dates(go)
    emps = {e['emp_code'].strip().lower(): e for e in Employee.objects.for_company(company_id)
            .values('id', 'emp_code', 'name_en', 'gender', 'join_date', 'exit_date', 'status')}
    types = {t['code'].strip().lower(): t for t in LeaveType.objects.for_company(company_id)
             .values('id', 'code', 'name_en', 'accrual_basis', 'gender_scope', 'carry_forward', 'expiry_days', 'event_days')}
    mode = leave_year_mode(company_id)
    errors: list[dict] = []
    valid: list[dict] = []
    seen: dict[tuple[str, str], int] = {}
    for i in range(1, len(rows)):
        n = i + 1
        rec = {h: (rows[i][j].strip() if j < len(rows[i]) else '') for j, h in enumerate(header) if h}
        if not any(rec.values()):
            continue
        e = emps.get(rec.get('emp_code', '').lower())
        t = types.get(rec.get('leave_type_code', '').lower())
        if e is None:
            errors.append({'row': n, 'message': f"no employee with code {rec.get('emp_code', '')}"})
        if t is None:
            errors.append({'row': n, 'message': f"no leave type with code {rec.get('leave_type_code', '')}"})
        prev = _days(rec.get('previous_year_balance', ''), 'previous_year_balance', errors, n)
        cur = _days(rec.get('current_year_balance', ''), 'current_year_balance', errors, n)
        taken = _days(rec.get('taken', ''), 'taken', errors, n)
        if e is None or t is None or None in (prev, cur, taken):
            continue
        eid, tid = str(e['id']), str(t['id'])
        key = (eid, tid)
        if key in seen:
            errors.append({'row': n, 'message': f"{e['emp_code']} {t['code']} is already on row {seen[key]}"})
            continue
        seen[key] = n
        if is_self(user, eid):
            errors.append({'row': n, 'message': 'your own opening balances are imported by another HR user'})
            continue
        if t['event_days'] is not None:
            errors.append({'row': n, 'message': f"{t['code']} is granted per event and has no balance"})
            continue
        if t['gender_scope'] not in (LeaveType.GenderScope.ALL, e['gender']):
            errors.append({'row': n, 'message': f"{t['code']} does not apply to {e['emp_code']}"})
            continue
        if e['exit_date'] and e['exit_date'] < dates['goLive']:
            errors.append({'row': n, 'message': f"{e['emp_code']} left before go-live"})
            continue
        prev_end = year_end_of(mode, e['join_date'], dates['dayBefore'])
        if prev and prev_end is None:
            errors.append({'row': n, 'message': f"{e['emp_code']} has no earlier leave year: previous_year_balance must be 0"})
            continue
        if dates['firstMonthOfYear'] and (cur or taken):
            errors.append({'row': n, 'message': 'go-live is the first month of the leave year: current_year_balance and '
                                                'taken must be 0 (put the balance in previous_year_balance)'})
            continue
        expires = (prev_end + timedelta(days=1 + t['expiry_days'])
                   if prev and prev_end and t['carry_forward'] and t['expiry_days'] else None)
        if expires and expires < dates['goLive']:
            expires = None      # already past in Rigo: its figure is what is left after the lapse
        valid.append({'row': n, 'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'leaveTypeId': tid,
                      'code': t['code'], 'typeName': t['name_en'], 'annual': t['accrual_basis'] == LeaveType.AccrualBasis.ANNUAL,
                      'previous': prev, 'current': cur, 'taken': taken, 'total': prev + cur - taken,
                      'previousDate': prev_end, 'previousExpiresOn': expires})
    locked = _locked(company_id, {r['employeeId'] for r in valid}, dates['goLive'])
    for r in valid:
        if r['employeeId'] in locked:
            errors.append({'row': r['row'], 'message': f"{r['empCode']} already has leave in Empora from go-live on, "
                                                       'or a month-end balance; correct the balance with a leave '
                                                       'adjustment'})
    return valid, sorted(errors, key=lambda x: x['row'])


def _out(r: dict) -> dict:
    return {'row': r['row'], 'employeeId': r['employeeId'], 'empCode': r['empCode'], 'name': r['name'],
            'leaveTypeId': r['leaveTypeId'], 'code': r['code'], 'typeName': r['typeName'],
            'previous': float(r['previous']), 'current': float(r['current']), 'taken': float(r['taken']),
            'total': float(r['total'])}


def _totals(rows: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for r in rows:
        t = by.setdefault(r['code'], {'code': r['code'], 'typeName': r['typeName'], 'employees': 0, 'previous': 0.0,
                                      'current': 0.0, 'taken': 0.0, 'total': 0.0})
        t['employees'] += 1
        for k in ('previous', 'current', 'taken', 'total'):
            t[k] = round2(t[k] + float(r[k]))
    return sorted(by.values(), key=lambda x: x['code'])


def import_openings(user: AuthUser, text: str | None, *, dry_run: bool, go_live_month: str | None = None) -> dict:
    """
    POST /leave/openings/import?dryRun=1&goLiveMonth=YYYY-MM (CSV). The dry run answers {'dryRun': True, 'goLiveMonth',
    'goLive', 'rows', 'totals', 'errors'} and posts nothing. Without it, any error rejects the whole file (400 with
    the errors by row); otherwise every row is posted in one transaction -> {'imported', 'goLiveMonth', 'totals'}.
    The go-live month is saved to leave.policy.accrualStartsBsMonth when it is not set yet.
    """
    company_id = _company(user)
    go = _go_live(company_id, go_live_month)
    valid, errors = _parse(company_id, user, text, go)
    dates = _dates(go)
    month = f'{go[0]}-{go[1]:02d}'
    head = {'goLiveMonth': month, 'goLive': dates['goLive'].isoformat(),
            'goLiveBs': format_bs(ad_to_bs(dates['goLive'])), 'postedOn': dates['dayBefore'].isoformat()}
    if dry_run:
        return {'dryRun': True, **head, 'rows': [_out(r) for r in valid], 'totals': _totals(valid), 'errors': errors}
    if errors:
        raise BadRequestError('some rows have errors; nothing was imported', {'errors': errors})
    with transaction.atomic():
        # Checked again under the employees' locks: a leave request may have come in since the preview.
        ids = sorted({r['employeeId'] for r in valid})
        list(Employee.objects.for_company(company_id).select_for_update(no_key=True).filter(pk__in=ids)
             .values_list('pk', flat=True))
        late = _locked(company_id, ids, dates['goLive'])
        if late:
            raise BadRequestError('some employees have leave in Empora from go-live on; nothing was imported',
                                  {'errors': [{'row': r['row'], 'message': f"{r['empCode']} already has leave in Empora"}
                                              for r in valid if r['employeeId'] in late]})
        policy = get_setting(company_id, 'leave.policy') or {}
        if accrual_starts(company_id) is None:
            put_setting(company_id, 'leave.policy', {**policy, 'accrualStartsBsMonth': month}, updated_by=user.id)
            audit('update', 'company_setting', actor_id=user.id, row_id='leave.policy', before=policy or None,
                  after={**policy, 'accrualStartsBsMonth': month})
        for r in valid:
            _post(company_id, user, r, dates)
    return {'imported': len(valid), **head, 'totals': _totals(valid)}


def _post(company_id: str, user: AuthUser, r: dict, dates: dict) -> None:
    mine = LeaveLedger.objects.for_company(company_id).filter(employee_id=r['employeeId'], leave_type_id=r['leaveTypeId'],
                                                              ref_type=REF)
    before = _figures(mine)
    mine.delete()
    common = {'employee_id': r['employeeId'], 'leave_type_id': r['leaveTypeId'], 'ref_type': REF, 'posted_by_id': user.id}
    if r['previous']:
        end = r['previousDate']
        # The year-end key marks that year end as done for this type (year_end._plan_rows).
        LeaveLedger.objects.create(**common, effective_date=end, delta_days=dec(r['previous']), reason=Reason.CARRY_FORWARD,
                                   expires_on=r['previousExpiresOn'],
                                   note=f"year_end:{r['employeeId']}:{r['leaveTypeId']}:{end.isoformat()}:in")
    if r['current']:
        LeaveLedger.objects.create(**common, effective_date=dates['dayBefore'], delta_days=dec(r['current']),
                                   reason=Reason.ALLOCATION if r['annual'] else Reason.ACCRUAL,
                                   note=f"opening:{r['employeeId']}:{r['leaveTypeId']}:current")
    if r['taken']:
        LeaveLedger.objects.create(**common, effective_date=dates['dayBefore'], delta_days=dec(-r['taken']),
                                   reason=Reason.USAGE, note=f"opening:{r['employeeId']}:{r['leaveTypeId']}:taken")
    audit('import', 'leave_ledger', actor_id=user.id, row_id=r['employeeId'], before=before or None,
          after={'leaveTypeId': r['leaveTypeId'], 'code': r['code'], 'previous': float(r['previous']),
                 'current': float(r['current']), 'taken': float(r['taken']), 'goLive': dates['goLive'].isoformat()})


def _figures(rows) -> dict:
    """The three figures of an employee's opening rows of one type (empty when there are none)."""
    out = {}
    for reason, delta, note in rows.values_list('reason', 'delta_days', 'note'):
        if reason == Reason.CARRY_FORWARD:
            out['previous'] = num(delta)
        elif reason == Reason.USAGE:
            out['taken'] = -num(delta)
        else:
            out['current'] = num(delta)
    return out


def list_openings(user: AuthUser, query: dict | None = None) -> dict:
    """GET /leave/openings?leaveTypeId&employeeId: the imported figures per employee and type, each Imported or
    Locked (the employee has leave in Empora from go-live on, so a new import is refused)."""
    company_id = _company(user)
    q = query or {}
    go = accrual_starts(company_id)
    rows = (LeaveLedger.objects.for_company(company_id).filter(ref_type=REF)
            .values('employee_id', 'employee__emp_code', 'employee__name_en', 'leave_type_id', 'leave_type__code',
                    'leave_type__name_en', 'reason', 'delta_days'))
    if q.get('leaveTypeId'):
        rows = rows.filter(leave_type_id=q['leaveTypeId'])
    if q.get('employeeId'):
        rows = rows.filter(employee_id=q['employeeId'])
    by: dict[tuple, dict] = {}
    for x in rows:
        r = by.setdefault((str(x['employee_id']), str(x['leave_type_id'])), {
            'employeeId': str(x['employee_id']), 'empCode': x['employee__emp_code'], 'name': x['employee__name_en'],
            'leaveTypeId': str(x['leave_type_id']), 'code': x['leave_type__code'], 'typeName': x['leave_type__name_en'],
            'previous': 0.0, 'current': 0.0, 'taken': 0.0})
        d = num(x['delta_days'])
        if x['reason'] == Reason.CARRY_FORWARD:
            r['previous'] = round2(r['previous'] + d)
        elif x['reason'] == Reason.USAGE:
            r['taken'] = round2(r['taken'] - d)
        else:
            r['current'] = round2(r['current'] + d)
    out = sorted(by.values(), key=lambda r: (r['empCode'], r['code']))
    locked = _locked(company_id, {r['employeeId'] for r in out}, _dates(go)['goLive']) if go and out else set()
    for r in out:
        r['total'] = round2(r['previous'] + r['current'] - r['taken'])
        r['state'] = 'locked' if r['employeeId'] in locked else 'imported'
    return {'goLiveMonth': f'{go[0]}-{go[1]:02d}' if go else None, 'rows': out}


def template_rows(user: AuthUser) -> tuple[list[dict], list[dict]]:
    """GET /leave/openings/template.csv: the columns, and a row per active employee and balance leave type with the
    numbers left empty for HR to fill from Rigo."""
    company_id = _company(user)
    columns = [{'key': c, 'header': c} for c in COLUMNS]
    types = list(LeaveType.objects.for_company(company_id).filter(event_days__isnull=True)
                 .order_by('sort_order', 'code').values('code', 'gender_scope'))
    emps = Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE).order_by('emp_code')
    rows = [{'emp_code': e['emp_code'], 'leave_type_code': t['code']}
            for e in emps.values('emp_code', 'gender') for t in types
            if t['gender_scope'] in (LeaveType.GenderScope.ALL, e['gender'])]
    return columns, rows[:MAX_ROWS]


def skips_month(company_id, bs_year: int, bs_month: int) -> bool:
    """True for a month before the go-live month: accrual posts nothing for it (Rigo's opening figures hold it)."""
    go = accrual_starts(company_id)
    return bool(go) and (bs_year, bs_month) < go


__all__ = ['accrual_starts', 'import_openings', 'list_openings', 'template_rows', 'skips_month', 'COLUMNS']
