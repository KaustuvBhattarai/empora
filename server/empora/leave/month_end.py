"""
Leave balances as of a date (docs/rigo-parity/05-leave.md LV-6), as RigoHR's Leave & Time › Leave Adjustment does it:
choose an ended BS month and one leave type (never unpaid leave), see every employee's figures for the leave year up
to that month's end, and enter the New EoM (closing balance) with a required reason. The same rule loads balances from
a file, which is how Rigo's balances come over at cut-over.

- The grid (`month_end_grid`): per employee BoY (the balance the leave year opened with, carried forward included),
  Accrual (accrued, allotted and substitute credits), Taken (net of cancellations), Adjusted, Lapsed, Encashed, CFwd
  (carried out at the year end) and EoM, the balance on the month's last day. EoM = BoY + Accrual − Taken + Adjusted
  − Lapsed − Encashed − CFwd, always: every ledger row lands in one column.
- Setting a closing balance posts one adjustment of New EoM − EoM dated the month end (ref_type balance_set), so the
  next month opens with the new figure; nothing is posted when they are equal, so saving twice changes nothing. Each
  posting is audited with the figures before and after and the reason.
- A balance set as of a date already holds every accrual up to it: the monthly accrual skips the months that end on
  or before it, and an annual type is not granted again in that fiscal year (accrual.py). That is what makes a cut-over
  load from Rigo safe: later accrual runs do not add the months Rigo already gave.
- The import (`import_balances`, an .xlsx or .csv with a header row): employee code, leave type code, as-of date (AD
  or BS: a year from 2070 is read as BS), balance or change, reason. A balance sets the balance as of the date (the
  same rule as the grid, so the same file imported twice gives the same balances); a change adds days. The dry run
  lists every row with its before and after and every problem by row, and posts nothing; the import posts all rows
  or none.

Guards: only months that have ended; a date inside a leave year already closed by the year end is refused (what was
carried stays as carried); unpaid types and leave counted per event have no balance to set; HR never sets their own
balance (another HR user does). A balance correction does not change any day's attendance or pay, so a month whose
pay is locked can still be corrected, as in RigoHR.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Case, Max, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce

from engines.bs_calendar import (BsDate, BsRangeError, ad_to_bs, bs_month_bounds, bs_to_ad, fiscal_year_of, is_valid_bs_date,
                                 supported_bs_years)

from empora.core.audit import audit
from empora.core.auth import AuthUser, is_self
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import Employee, EmployeeAssignment, LeaveLedger, LeaveType

from .accrual import BALANCE_SET
from .adjustments import closed_through
from .serializers import MonthEndQueryIn, MonthEndSetIn

Reason = LeaveLedger.Reason
ZERO = Decimal(0)
THOUSANDTH = Decimal('0.001')
MAX_ROWS = 5000
COLUMNS = [
    {'key': 'empCode', 'header': 'EID'}, {'key': 'nameEn', 'header': 'Name'}, {'key': 'branch', 'header': 'Branch'},
    {'key': 'department', 'header': 'Department'}, {'key': 'boy', 'header': 'BoY'}, {'key': 'accrual', 'header': 'Accrual'},
    {'key': 'taken', 'header': 'Taken'}, {'key': 'adjusted', 'header': 'Adjusted'}, {'key': 'lapsed', 'header': 'Lapsed'},
    {'key': 'encashed', 'header': 'Encashed'}, {'key': 'carried', 'header': 'CFwd'}, {'key': 'eom', 'header': 'EoM'},
]
# Which ledger reasons land in which column (a carry-forward row goes to BoY when it comes in, CFwd when it goes out).
ACCRUED = (Reason.ACCRUAL, Reason.ALLOCATION, Reason.COMP_OFF)
TAKEN = (Reason.USAGE, Reason.CANCELLATION)


def _d(v) -> str:
    return f'{Decimal(v or 0).quantize(THOUSANDTH)}'


def balance_type(company_id: str, type_id: str) -> dict:
    """The leave type, refused when it has no balance to set (unpaid, or counted per event)."""
    t = (LeaveType.objects.for_company(company_id).filter(pk=type_id)
         .values('id', 'code', 'name_en', 'paid', 'event_days', 'gender_scope').first())
    if not t:
        raise NotFoundError('leave type not found')
    if not t['paid']:
        raise BadRequestError(f"{t['name_en']} is unpaid leave: it has no balance to set")
    if t['event_days'] is not None:
        raise BadRequestError(f"{t['name_en']} is counted per event: it has no balance to set")
    return t


def ended_month(bs_year: int, bs_month: int) -> tuple[date, date]:
    """(first day, last day) of a BS month that has ended (refused otherwise)."""
    try:
        b = bs_month_bounds(bs_year, bs_month)
    except BsRangeError as e:
        raise BadRequestError(str(e)) from e
    start, end = date.fromisoformat(str(b['startAd'])), date.fromisoformat(str(b['endAd']))
    if end >= npt_today():
        raise BadRequestError('choose a month that has ended')
    return start, end


def _employees(company_id: str, t: dict, start: date, end: date, q: dict):
    """Everyone employed during the month whom the type applies to, in the chosen branch and department at its end."""
    from empora.reports.service import placed_in
    qs = (Employee.objects.for_company(company_id)
          .filter(Q(join_date__isnull=True) | Q(join_date__lte=end), Q(exit_date__isnull=True) | Q(exit_date__gte=start)))
    if t['gender_scope'] != LeaveType.GenderScope.ALL:
        qs = qs.filter(gender=t['gender_scope'])
    qs = qs.filter(placed_in(company_id, q, on=end))
    on = EmployeeAssignment.objects.for_company(company_id).filter(employee=OuterRef('pk'), valid__contains=end)
    return (qs.annotate(branch=Subquery(on.values('branch__name_en')[:1]), department=Subquery(on.values('org_unit__name_en')[:1]))
            .order_by('emp_code', 'id').values('id', 'emp_code', 'name_en', 'branch', 'department'))


def _figures(company_id: str, employee_ids: list, type_id: str, fy_start: date, end: date) -> dict[str, dict]:
    """{employee id: {boy, accrual, taken, adjusted, lapsed, encashed, carried, eom}} as Decimals, from the ledger."""
    col = Case(When(effective_date__lt=fy_start, then=Value('boy')),
               When(reason=Reason.CARRY_FORWARD, delta_days__gt=0, then=Value('boy')),
               When(reason=Reason.CARRY_FORWARD, then=Value('carried')),
               When(reason__in=ACCRUED, then=Value('accrual')),
               When(reason__in=TAKEN, then=Value('taken')),
               When(reason=Reason.EXPIRY, then=Value('lapsed')),
               When(reason=Reason.ENCASHMENT, then=Value('encashed')),
               default=Value('adjusted'))
    out: dict[str, dict] = defaultdict(lambda: {k: ZERO for k in ('boy', 'accrual', 'taken', 'adjusted', 'lapsed', 'encashed',
                                                                   'carried', 'eom')})
    for eid, c, total in (LeaveLedger.objects.for_company(company_id)
                          .filter(employee_id__in=employee_ids, leave_type_id=type_id, effective_date__lte=end)
                          .annotate(col=col).values('employee_id', 'col')
                          .annotate(total=Sum('delta_days')).order_by().values_list('employee_id', 'col', 'total')):
        f = out[str(eid)]
        # Debits are shown as positive days in their column (taken, lapsed, encashed, carried out).
        f[c] += total if c in ('boy', 'accrual', 'adjusted') else -total
        f['eom'] += total
    return out


def month_end_grid(user: AuthUser, query: dict) -> dict:
    """GET /leave/adjustments: the Leave Adjustment grid. {'type', 'month', 'rows', 'columns'}"""
    q = plain(validate(MonthEndQueryIn, query))
    cid = str(user.company_id)
    t = balance_type(cid, q['typeId'])
    start, end = ended_month(q['bsYear'], q['bsMonth'])
    fy = fiscal_year_of(ad_to_bs(end))
    emps = list(_employees(cid, t, start, end, q))
    figs = _figures(cid, [e['id'] for e in emps], t['id'], date.fromisoformat(fy.start_ad), end)
    # Leave years already closed by the year end: their balances stay as carried.
    closed = dict(LeaveLedger.objects.for_company(cid)
                  .filter(employee_id__in=[e['id'] for e in emps], leave_type_id=t['id'], ref_type='year_end', delta_days__lt=0)
                  .values('employee_id').annotate(d=Max('effective_date')).order_by().values_list('employee_id', 'd'))
    rows = []
    for e in emps:
        f = figs.get(str(e['id'])) or {k: ZERO for k in ('boy', 'accrual', 'taken', 'adjusted', 'lapsed', 'encashed', 'carried', 'eom')}
        rows.append({'employeeId': str(e['id']), 'empCode': e['emp_code'], 'nameEn': e['name_en'], 'branch': e['branch'],
                     'department': e['department'], **{k: _d(v) for k, v in f.items()},
                     'closed': bool(closed.get(e['id']) and closed[e['id']] >= end), 'self': is_self(user, e['id'])})
    return {'type': {'id': str(t['id']), 'code': t['code'], 'name': t['name_en']},
            'month': {'bsYear': q['bsYear'], 'bsMonth': q['bsMonth'], 'start': start.isoformat(), 'end': end.isoformat(),
                      'fiscalYear': fy.label},
            'columns': COLUMNS, 'rows': rows, 'format': q.get('format') or 'json',
            'filename': f"leave-month-end-{t['code']}-{q['bsYear']}-{q['bsMonth']:02d}"}


# ---------------------------------------------------------------- setting a balance as of a date

def _check_row(user: AuthUser, cid: str, employee_id: str, t: dict, as_of: date) -> str | None:
    """Why this balance cannot be set (None when it can)."""
    if is_self(user, employee_id):
        return 'another HR user must set your own leave balance'
    closed = closed_through(cid, employee_id, str(t['id']))
    if closed and as_of <= closed:
        return f'the leave year to {closed.isoformat()} is closed and its balance carried forward; use a later date'
    return None


def _balance_on(company_id: str, employee_id: str, type_id: str, as_of: date) -> Decimal:
    return Decimal(LeaveLedger.objects.for_company(company_id)
                   .filter(employee_id=employee_id, leave_type_id=type_id, effective_date__lte=as_of)
                   .aggregate(s=Coalesce(Sum('delta_days'), Value(ZERO)))['s']).quantize(THOUSANDTH)


def _post(user: AuthUser, *, employee_id: str, t: dict, as_of: date, target: Decimal | None = None,
          change: Decimal | None = None, reason: str, source: str) -> dict:
    """Set (target) or change the balance as of a date under the employee's lock; one audited ledger row, or none when
    the balance already is the target. {'before', 'after', 'delta', 'ledgerId'}"""
    with transaction.atomic():
        cid = str(user.company_id)
        list(Employee.objects.for_company(cid).select_for_update(no_key=True).filter(pk=employee_id).values_list('pk', flat=True))
        before = _balance_on(cid, employee_id, t['id'], as_of)
        delta = (target - before) if target is not None else change
        delta = delta.quantize(THOUSANDTH)
        if delta == 0:
            return {'before': _d(before), 'after': _d(before), 'delta': _d(0), 'ledgerId': None}
        note = (f"{'Closing balance' if source == 'month_end' else 'Balance'} set to {_d(target)} on {as_of.isoformat()}: {reason}"
                if target is not None else reason)
        row = LeaveLedger.objects.create(employee_id=employee_id, leave_type_id=t['id'], effective_date=as_of, delta_days=delta,
                                         reason=Reason.ADJUSTMENT, ref_type=BALANCE_SET if target is not None else 'balance_import',
                                         note=note[:500], posted_by_id=user.id)
        after = before + delta
        audit('set_balance' if target is not None else 'adjust', 'leave_ledger', actor_id=user.id, row_id=str(row.pk),
              before={'employeeId': str(employee_id), 'leaveTypeId': str(t['id']), 'asOf': as_of.isoformat(), 'balance': _d(before)},
              after={'balance': _d(after), 'delta': _d(delta), 'reason': reason, 'source': source})
    return {'before': _d(before), 'after': _d(after), 'delta': _d(delta), 'ledgerId': str(row.pk)}


def set_closing_balances(user: AuthUser, body: dict) -> dict:
    """POST /leave/adjustments: the New EoM of each listed employee, dated the month end. All rows or none are
    accepted; rows already at the figure post nothing. {'posted', 'unchanged', 'rows'}"""
    b = plain(validate(MonthEndSetIn, body or {}))
    cid = str(user.company_id)
    t = balance_type(cid, b['typeId'])
    start, end = ended_month(b['bsYear'], b['bsMonth'])
    reason = b['reason'].strip()
    if len(reason) < 3:
        raise BadRequestError('give the reason (at least 3 characters)')
    ids = [r['employeeId'] for r in b['rows']]
    if len(set(ids)) != len(ids):
        raise BadRequestError('an employee is listed twice')
    allowed = {str(e['id']) for e in _employees(cid, t, start, end, {})}
    problems = []
    for r in b['rows']:
        if r['employeeId'] not in allowed:
            problems.append(f"{r['employeeId']}: not an employee of this month the leave type applies to")
            continue
        why = _check_row(user, cid, r['employeeId'], t, end)
        if why:
            problems.append(why)
    if problems:
        if any(p.startswith('another HR user') for p in problems):
            raise ForbiddenError('another HR user must set your own leave balance')
        raise ConflictError(problems[0])
    out, posted = [], 0
    with transaction.atomic():
        for r in b['rows']:
            target = Decimal(str(r['newEom'])).quantize(THOUSANDTH)
            done = _post(user, employee_id=r['employeeId'], t=t, as_of=end, target=target, reason=reason, source='month_end')
            posted += 1 if done['ledgerId'] else 0
            out.append({'employeeId': r['employeeId'], **done})
    return {'posted': posted, 'unchanged': len(out) - posted, 'asOf': end.isoformat(), 'rows': out}


# ---------------------------------------------------------------- the import (cut-over and corrections)

HEADERS = {
    'empCode': ('employee code', 'emp code', 'emp_code', 'employee id', 'eid', 'code'),
    'typeCode': ('leave type', 'leave type code', 'leave_type_code', 'leave code', 'type', 'type code'),
    'asOf': ('as of', 'as_of', 'as-of date', 'as of date', 'date'),
    'balance': ('balance', 'closing balance', 'new eom', 'eom'),
    'change': ('change', 'days', 'delta'),
    'reason': ('reason', 'note'),
}
_DATE = re.compile(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$')


def _norm(h: str) -> str:
    return re.sub(r'\s+', ' ', (h or '').replace('_', ' ').strip().lower())


def parse_as_of(text: str) -> date:
    """'YYYY-MM-DD' in AD, or in BS when the year is 2070 or later (Rigo's dates)."""
    m = _DATE.match((text or '').strip())
    if not m:
        raise ValueError('must be a date like 2083-07-30 (BS) or 2026-11-15 (AD)')
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    if y >= 2070:
        years = supported_bs_years()
        if not years['min'] <= y <= years['max']:
            raise ValueError('is outside the BS calendar Empora knows')
        bs = BsDate(y, mo, d)
        try:
            if not is_valid_bs_date(bs):
                raise ValueError('is not a real BS date')
            return date.fromisoformat(bs_to_ad(bs))
        except BsRangeError as e:
            raise ValueError('is not a real BS date') from e
    try:
        return date(y, mo, d)
    except ValueError as e:
        raise ValueError('is not a real date') from e


def parse_days(text: str) -> Decimal:
    """Days to 3 decimals. A float artefact from Rigo (0.01000000000000001) is rounded to 3 decimals."""
    try:
        v = Decimal((text or '').replace(',', '').strip())
    except InvalidOperation as e:
        raise ValueError('must be a number of days') from e
    if not v.is_finite() or abs(v) >= 10000:
        raise ValueError('must be a number of days')
    return v.quantize(THOUSANDTH)


def _header(cells: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, h in enumerate(cells):
        n = _norm(h)
        for key, names in HEADERS.items():
            if n in names and key not in cols:
                cols[key] = i
    missing = [k for k in ('empCode', 'typeCode', 'asOf') if k not in cols]
    if missing or ('balance' not in cols and 'change' not in cols):
        raise BadRequestError('the first row must name the columns: Employee code, Leave type, As of, Balance (or Change), '
                              'Reason')
    return cols


def _read(data: bytes, filename: str) -> list[list[str]]:
    from empora.payroll.sheet_reader import SheetError, read_grid
    try:
        return read_grid(filename or 'balances.csv', data)
    except SheetError as e:
        raise BadRequestError(str(e)) from e


def import_balances(user: AuthUser, filename: str, data: bytes, *, dry_run: bool, default_reason: str = '') -> dict:
    """POST /leave/adjustments/import (multipart: file, dryRun, reason). {'dryRun', 'ok', 'rows', 'errors', 'totals',
    'posted', 'unchanged'}; the real import refuses the whole file when any row has a problem."""
    cid = str(user.company_id)
    grid = [r for r in _read(data, filename)]
    while grid and not any(c.strip() for c in grid[0]):
        grid.pop(0)
    if not grid:
        raise BadRequestError('the file is empty')
    cols = _header(grid[0])
    body = [(i + 2, r) for i, r in enumerate(grid[1:]) if any((c or '').strip() for c in r)]
    if not body:
        raise BadRequestError('the file has no rows under the header')
    if len(body) > MAX_ROWS:
        raise BadRequestError(f'the file has more than {MAX_ROWS:,} rows; split it')
    emps = {c.strip().lower(): (str(i), n, g) for i, c, n, g in Employee.objects.for_company(cid)
            .values_list('id', 'emp_code', 'name_en', 'gender')}
    types = {t['code'].strip().lower(): t for t in LeaveType.objects.for_company(cid)
             .values('id', 'code', 'name_en', 'paid', 'event_days', 'gender_scope')}
    today = npt_today()
    rows, seen = [], set()

    def cell(r: list[str], key: str) -> str:
        i = cols.get(key)
        return (r[i] if i is not None and i < len(r) else '').strip()

    for num, r in body:
        item = {'row': num, 'empCode': cell(r, 'empCode'), 'typeCode': cell(r, 'typeCode'), 'asOf': None, 'mode': None,
                'value': None, 'reason': cell(r, 'reason') or default_reason.strip(), 'errors': []}
        errs = item['errors']
        emp = emps.get(item['empCode'].lower())
        if not item['empCode']:
            errs.append('employee code is empty')
        elif not emp:
            errs.append(f"no employee has the code {item['empCode']}")
        t = types.get(item['typeCode'].lower())
        if not item['typeCode']:
            errs.append('leave type is empty')
        elif not t:
            errs.append(f"no leave type has the code {item['typeCode']}")
        elif not t['paid']:
            errs.append(f"{t['name_en']} is unpaid leave: it has no balance to set")
        elif t['event_days'] is not None:
            errs.append(f"{t['name_en']} is counted per event: it has no balance to set")
        elif emp and t['gender_scope'] not in (LeaveType.GenderScope.ALL, emp[2]):
            errs.append(f"{t['name_en']} is not for this employee ({t['gender_scope']} only)")
        try:
            as_of = parse_as_of(cell(r, 'asOf'))
            if as_of > today:
                errs.append('the as-of date is in the future')
            item['asOf'] = as_of.isoformat()
        except ValueError as e:
            errs.append(f'as-of date {e}')
        bal, chg = cell(r, 'balance'), cell(r, 'change')
        if bal and chg:
            errs.append('give a balance or a change, not both')
        elif not bal and not chg:
            errs.append('give the balance (or the change)')
        else:
            try:
                item['mode'], item['value'] = ('balance', parse_days(bal)) if bal else ('change', parse_days(chg))
                if item['mode'] == 'change' and item['value'] == 0:
                    errs.append('a change of 0 days changes nothing')
            except ValueError as e:
                errs.append(f"{'balance' if bal else 'change'} {e}")
        if len(item['reason']) < 3:
            errs.append('give the reason (at least 3 characters)')
        if emp and t and item['asOf']:
            key = (emp[0], str(t['id']), item['asOf'])
            if key in seen:
                errs.append('the same employee, leave type and date are on an earlier row')
            seen.add(key)
            why = _check_row(user, cid, emp[0], t, date.fromisoformat(item['asOf']))
            if why:
                errs.append(why)
        item['employeeId'] = emp[0] if emp else None
        item['nameEn'] = emp[1] if emp else None
        item['leaveTypeId'] = str(t['id']) if t else None
        if not errs and item['employeeId']:
            before = _balance_on(cid, item['employeeId'], item['leaveTypeId'], date.fromisoformat(item['asOf']))
            after = item['value'] if item['mode'] == 'balance' else before + item['value']
            item.update(before=_d(before), after=_d(after), delta=_d(after - before))
        rows.append(item)
    errors = sum(1 for r in rows if r['errors'])
    totals: dict[str, dict] = {}
    for r in rows:
        if r['errors']:
            continue
        x = totals.setdefault(r['typeCode'].upper(), {'code': r['typeCode'].upper(), 'rows': 0, 'before': ZERO, 'after': ZERO})
        x['rows'] += 1
        x['before'] += Decimal(r['before'])
        x['after'] += Decimal(r['after'])
    result = {'dryRun': dry_run, 'ok': errors == 0, 'errors': errors, 'count': len(rows),
              'totals': [{**x, 'before': _d(x['before']), 'after': _d(x['after'])} for x in totals.values()],
              'rows': [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]}
    if dry_run:
        return {**result, 'posted': 0, 'unchanged': 0}
    if errors:
        raise ConflictError(f'{errors} row(s) have problems; nothing was imported. Run the check (dry run) to see them')
    posted = 0
    with transaction.atomic():
        # In date order, so a later as-of date for the same person and type builds on an earlier one.
        for r in sorted(rows, key=lambda x: (x['asOf'], x['row'])):
            t = types[r['typeCode'].lower()]
            done = _post(user, employee_id=r['employeeId'], t=t, as_of=date.fromisoformat(r['asOf']),
                         target=r['value'] if r['mode'] == 'balance' else None,
                         change=r['value'] if r['mode'] == 'change' else None, reason=r['reason'], source='import')
            r.update(before=done['before'], after=done['after'], delta=done['delta'], ledgerId=done['ledgerId'])
            posted += 1 if done['ledgerId'] else 0
        audit('import', 'leave_ledger', actor_id=user.id, row_id=cid,
              after={'file': filename, 'rows': len(rows), 'posted': posted, 'unchanged': len(rows) - posted})
    return {**result, 'rows': [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows],
            'posted': posted, 'unchanged': len(rows) - posted}
