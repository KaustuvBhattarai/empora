"""
The pay run's inputs as a grid (docs/rigo-parity/07-payroll-processing.md PP-8; Rigo: Salary Processing step 4 Income
Import and step 5 Adjustments): one row per employee the run pays, one cell per chosen head.

- A cell is the employee's one-time input on that head in this run (the sum when several lines were added one by one).
  Setting a cell replaces that head's lines for the employee with one line; clearing it deletes them.
- Before is the head's amount in the last calculation; after calculating again, Adjusted = Before + input.
- Upload: an .xlsx or .csv grid, the employee code first and one column per head code (other columns such as the name
  are ignored), all rows or none; dryRun reports each row without saving. Blank cells leave the head as it is.
- The template lists the employees the run pays with the chosen heads (and the inputs already entered).
- Every change goes through the same checks as one-time inputs (PS-3): known heads in the employee's structure, not a
  formula or a head Empora works out, a non-zero amount, negative only where the head allows it, never one's own pay.
  Changing inputs moves a reviewed run back to calculated, as adding one does.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self
from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import Employee, EmployeeAssignment, PayrollInput, PayslipLine, SalaryComponent

from . import runs as svc
from .services import (ACTIVE_INPUT_TYPES, IGNORES_INPUTS, INPUT_STATUSES, _check_input_amounts, _check_input_heads, _cid,
                       _inputs_changed, get_input_run)
from .sheet_reader import SheetError, read_grid

CENT = Decimal('0.01')
INFO_COLUMNS = {'name', 'employee', 'branch', 'department', 'level', 'designation', 'code', 'total'}


def _open_run(user: AuthUser, run_id: str) -> tuple[str, dict]:
    run = get_input_run(user, run_id)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change"
                            + (' (reopen it first)' if run['status'] == 'approved' else ''))
    return _cid(user), run


def _people(cid: str, run: dict) -> list[dict]:
    """The employees the run pays, with code, name, branch, level and the heads they can take an input on."""
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    emps = [e for e in svc.active_employees(cid, p, run) if e['assignment']]
    ids = [e['id'] for e in emps]
    info = {str(r['id']): r for r in Employee.objects.for_company(cid).filter(pk__in=ids)
            .values('id', 'emp_code', 'name_en', 'job_level', 'designation')}
    end = date.fromisoformat(p['end_ad'])
    branch = {str(e): b for e, b in EmployeeAssignment.objects.for_company(cid).filter(employee_id__in=ids, valid__contains=end)
              .values_list('employee_id', 'branch__name_en')}
    heads_of: dict[str, list[str]] = {}
    out = []
    for e in emps:
        sv = str(e['assignment']['structure_version_id'])
        if sv not in heads_of:
            heads_of[sv] = [h['code'] for h in svc.components_for(cid, sv)
                            if h['type'] in ACTIVE_INPUT_TYPES and not h['formula'] and h['code'] not in IGNORES_INPUTS]
        i = info.get(e['id'], {})
        out.append({'employeeId': e['id'], 'empCode': i.get('emp_code'), 'name': i.get('name_en'), 'branch': branch.get(e['id']),
                    'level': i.get('job_level'), 'designation': i.get('designation'), 'heads': heads_of[sv]})
    out.sort(key=lambda r: r['empCode'] or '')
    return out


def _inputs(cid: str, run_id):
    return PayrollInput.objects.for_company(cid).filter(run_id=run_id)


def _cells(cid: str, run_id) -> dict[tuple[str, str], Decimal]:
    cells: dict[tuple[str, str], Decimal] = {}
    for r in _inputs(cid, run_id).values('employee_id', 'component_code', 'amount'):
        k = (str(r['employee_id']), r['component_code'])
        cells[k] = cells.get(k, Decimal(0)) + r['amount']
    return cells


def grid(user: AuthUser, run_id: str, codes: list[str] | None) -> dict:
    """GET /payroll/runs/:id/inputs/grid?codes=: the heads that can take inputs, the chosen ones (default: those with
    inputs), and per employee each chosen head's input and its amount in the last calculation (Before)."""
    run = get_input_run(user, run_id)
    cid = _cid(user)
    people = _people(cid, run)
    cells = _cells(cid, run['id'])
    names = dict(SalaryComponent.objects.for_company(cid).values_list('code', 'name_en'))
    available = sorted({c for p in people for c in p['heads']}, key=lambda c: names.get(c, c))
    chosen = [c for c in (codes or []) if c in available] or sorted({c for _, c in cells}, key=lambda c: names.get(c, c))
    before: dict[tuple[str, str], Decimal] = {}
    if run['computed_at']:
        for ln in (PayslipLine.objects.for_company(cid).filter(payslip__run_id=run['id'], component_code__in=chosen)
                   .values('component_code', 'amount', employee_id=F('payslip__employee_id'))):
            k = (str(ln['employee_id']), ln['component_code'])
            before[k] = before.get(k, Decimal(0)) + ln['amount']
    rows = []
    for p in people:
        rows.append({**{k: p[k] for k in ('employeeId', 'empCode', 'name', 'branch', 'level', 'designation')},
                     'heads': [c for c in chosen if c in p['heads']],
                     'cells': {c: f'{cells[(p["employeeId"], c)]:.2f}' for c in chosen if (p['employeeId'], c) in cells},
                     'before': {c: f'{before[(p["employeeId"], c)]:.2f}' for c in chosen if (p['employeeId'], c) in before}})
    return {'available': [{'code': c, 'name': names.get(c, c)} for c in available],
            'heads': [{'code': c, 'name': names.get(c, c)} for c in chosen], 'rows': rows,
            'calculated': bool(run['computed_at']), 'open': run['status'] in INPUT_STATUSES}


def _apply(user: AuthUser, cid: str, run: dict, cells: list[dict], how: str) -> dict:
    """Set each cell ({employeeId, code, amount or None}): its lines are replaced by one line, or removed when blank."""
    lines = [{'employeeId': c['employeeId'], 'componentCode': c['code'], 'amount': c['amount']} for c in cells if c['amount'] is not None]
    for c in cells:
        assert_not_self(user, c['employeeId'], 'another HR or payroll user must change pay inputs for you')
    if lines:
        _check_input_amounts(cid, lines)
        _check_input_heads(cid, run, lines)
    mine = {str(e) for e in Employee.objects.for_company(cid).filter(pk__in={c['employeeId'] for c in cells}).values_list('id', flat=True)}
    if len(mine) != len({c['employeeId'] for c in cells}):
        raise BadRequestError('one or more employees do not belong to this company')
    with transaction.atomic():
        removed = 0
        for c in cells:
            removed += _inputs(cid, run['id']).filter(employee_id=c['employeeId'], component_code=c['code']).delete()[0]
        PayrollInput.objects.bulk_create([PayrollInput(run_id=run['id'], employee_id=i['employeeId'], component_code=i['componentCode'],
                                                       amount=i['amount'], note=how, created_by_id=user.id) for i in lines])
        _inputs_changed(cid, run)
        audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'],
              after={'how': how, 'set': len(lines), 'cleared': len(cells) - len(lines), 'linesRemoved': removed})
    return {'set': len(lines), 'cleared': len(cells) - len(lines)}


def _amount(text) -> str | None:
    """A cell's amount as text with 2 decimals; None when blank. Raises ValueError when it is not a number."""
    if text is None or str(text).strip() == '':
        return None
    try:
        v = Decimal(str(text).replace(',', '').strip()).quantize(CENT)
    except InvalidOperation as e:
        raise ValueError(f'{text} is not an amount') from e
    return f'{v:.2f}'


def set_cells(user: AuthUser, run_id: str, cells: list[dict]) -> dict:
    """PUT /payroll/runs/:id/inputs/cells {cells: [{employeeId, code, amount|null}]}: the grid's edits, all or none."""
    cid, run = _open_run(user, run_id)
    clean = []
    for c in cells:
        try:
            amt = _amount(c.get('amount'))
        except ValueError as e:
            raise BadRequestError(str(e)) from e
        clean.append({'employeeId': str(c['employeeId']), 'code': c['code'], 'amount': None if amt is None or Decimal(amt).is_zero() else amt})
    return _apply(user, cid, run, clean, 'grid')


def clear_head(user: AuthUser, run_id: str, code: str) -> dict:
    """DELETE /payroll/runs/:id/inputs?code=: every input on one head in this run (Rigo's Delete Adjustments)."""
    cid, run = _open_run(user, run_id)
    with transaction.atomic():
        if user.employee_id and _inputs(cid, run['id']).filter(component_code=code, employee_id=user.employee_id).exists():
            raise BadRequestError('another HR or payroll user must change pay inputs for you')
        n = _inputs(cid, run['id']).filter(component_code=code).delete()[0]
        if n:
            _inputs_changed(cid, run)
        audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'], after={'clearedHead': code, 'linesRemoved': n})
    return {'removed': n}


def parse_upload(cid: str, run: dict, filename: str, data: bytes) -> tuple[list[dict], list[dict]]:
    """The cells an upload sets, and a report per row ({row, empCode, cells, errors})."""
    try:
        rows = read_grid(filename, data)
    except SheetError as e:
        raise BadRequestError(str(e)) from e
    rows_with_text = [(n, r) for n, r in enumerate(rows, start=1) if any(c.strip() for c in r)]
    if len(rows_with_text) < 2:
        raise BadRequestError('the file needs a header row and at least one employee row')
    if len(rows_with_text) > 5001:
        raise BadRequestError('the file has more than 5,000 rows; split it')
    _, header = rows_with_text[0]
    header = [h.strip() for h in header]
    known = {c.lower(): c for c in SalaryComponent.objects.for_company(cid).values_list('code', flat=True)}
    by_name = {n.lower(): c for c, n in SalaryComponent.objects.for_company(cid).values_list('code', 'name_en')}
    code_col = next((i for i, h in enumerate(header) if h.lower() in ('emp_code', 'employee code', 'emp code', 'code')), None)
    if code_col is None:
        raise BadRequestError('the first row needs an emp_code column')
    head_cols, unknown = {}, []
    for i, h in enumerate(header):
        if i == code_col or not h or h.lower() in INFO_COLUMNS or h.lower().startswith('before'):
            continue
        code = known.get(h.lower()) or by_name.get(h.lower())
        if code:
            head_cols[i] = code
        else:
            unknown.append(h)
    if unknown:
        raise BadRequestError(f"unknown head column(s): {', '.join(unknown)}; use the head codes from the template")
    if not head_cols:
        raise BadRequestError('the file has no head columns')
    people = {p['empCode'].lower(): p for p in _people(cid, run) if p['empCode']}
    report, cells, seen = [], [], set()
    for n, r in rows_with_text[1:]:
        emp_code = r[code_col].strip() if code_col < len(r) else ''
        item = {'row': n, 'empCode': emp_code, 'cells': {}, 'errors': []}
        p = people.get(emp_code.lower())
        if not p:
            item['errors'].append(f'{emp_code or "(blank)"} is not paid by this run')
        elif p['employeeId'] in seen:
            item['errors'].append(f'{emp_code} appears more than once')
        for i, code in head_cols.items():
            text = r[i] if i < len(r) else ''
            try:
                amt = _amount(text)
            except ValueError as e:
                item['errors'].append(f'{code}: {e}')
                continue
            if amt is None:
                continue
            if p and code not in p['heads']:
                item['errors'].append(f"{code}: not a head {emp_code} can take an input on in this run")
                continue
            item['cells'][code] = amt
            if p:
                cells.append({'employeeId': p['employeeId'], 'code': code,
                              'amount': None if Decimal(amt).is_zero() else amt, 'row': n})
        if p:
            seen.add(p['employeeId'])
        report.append(item)
    return cells, report


def import_upload(user: AuthUser, run_id: str, filename: str, data: bytes, dry_run: bool) -> dict:
    """POST /payroll/runs/:id/inputs/import: set the cells of an uploaded grid, all rows or none. dryRun reports each
    row (and the errors) without saving. A 0 clears the head; a blank cell leaves it."""
    cid, run = _open_run(user, run_id)
    cells, report = parse_upload(cid, run, filename, data)
    errors = [{'row': r['row'], 'message': '; '.join(r['errors'])} for r in report if r['errors']]
    if not errors and cells:
        lines = [{'employeeId': c['employeeId'], 'componentCode': c['code'], 'amount': c['amount']} for c in cells if c['amount']]
        try:
            if lines:
                _check_input_amounts(cid, lines)
                _check_input_heads(cid, run, lines)
        except BadRequestError as e:
            rows_of = [c['row'] for c in cells if c['amount']]
            for d in (e.details or []) if isinstance(e.details, list) else []:
                errors.append({'row': rows_of[d['line'] - 1], 'message': f"{d['code']}: {d['reason']}"})
            if not errors:
                errors.append({'row': None, 'message': e.message})
    summary = {'rows': len(report), 'cells': len(cells), 'employees': len({c['employeeId'] for c in cells}), 'report': report,
               'errors': errors}
    if errors:
        if dry_run:
            return {**summary, 'saved': False}
        raise BadRequestError('some rows have errors; nothing was saved', {'errors': errors})
    if dry_run or not cells:
        return {**summary, 'saved': False}
    done = _apply(user, cid, run, [{k: c[k] for k in ('employeeId', 'code', 'amount')} for c in cells], 'upload')
    return {**summary, **done, 'saved': True}


def template_rows(user: AuthUser, run_id: str, codes: list[str]) -> tuple[list[dict], list[dict]]:
    """GET /payroll/runs/:id/inputs/template?codes=: the employees the run pays with a column per chosen head, filled
    with the inputs already entered (CSV, which Excel opens and the upload reads back)."""
    if not codes:
        raise BadRequestError('choose the heads for the template (codes=)')
    g = grid(user, run_id, codes)
    cols = [{'key': 'empCode', 'header': 'emp_code'}, {'key': 'name', 'header': 'name'}, {'key': 'branch', 'header': 'branch'},
            {'key': 'level', 'header': 'level'}] + [{'key': f"h:{h['code']}", 'header': h['code']} for h in g['heads']]
    rows = [{**{k: r[k] for k in ('empCode', 'name', 'branch', 'level')}, **{f'h:{c}': v for c, v in r['cells'].items()}}
            for r in g['rows']]
    return cols, rows
