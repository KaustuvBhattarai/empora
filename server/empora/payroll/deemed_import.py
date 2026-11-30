"""
Rigo's Deemed Income Import (PS-20): a month's non-cash income (a staff loan's interest benefit, a company flat) for
many employees from one CSV, into a pay run as one-time inputs on its deemed heads. Taxed, never paid (the engine's
'deemed' type).

The file is either Rigo's grid, one row per employee with a column per deemed head (headed by the head's code or name,
for example "EIN, Name, Loan, Accommodation Facility"), or one row per amount (emp_code, head, amount, note). An amount
replaces what the run already has for that employee and head; 0 clears it; a blank cell leaves it. All rows or none:
when any row is wrong nothing is saved and every wrong row is listed.
"""
from __future__ import annotations

import csv
import io
import re
from decimal import InvalidOperation

from django.db import transaction

from engines.payroll.numeric import D, DecimalError, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, is_self
from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import Employee, PayrollInput, PayrollRun, SalaryComponent

from . import runs as svc

RunStatus = PayrollRun.Status
INPUT_STATUSES = (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED)
NOTE = 'Deemed income import'
_CODE = ('empcode', 'ein', 'employeecode', 'code', 'eid', 'employeeid')
_HEAD = ('head', 'component', 'componentcode', 'income', 'deemedincome', 'incomehead')
_AMOUNT = ('amount', 'value')
_NOTE = ('note', 'remarks', 'remark')


def _key(h: str) -> str:
    return re.sub(r'[^a-z0-9]', '', h.strip().lower())


def _deemed_heads(cid: str) -> dict[str, str]:
    """Active deemed heads: {code or name, as a key: code}."""
    out: dict[str, str] = {}
    for code, name in (SalaryComponent.objects.for_company(cid).filter(active=True, type=SalaryComponent.Type.DEEMED)
                       .values_list('code', 'name_en')):
        out[_key(name)] = code
        out[_key(code)] = code
    return out


def _amount(raw: str) -> str | None:
    """'' -> None (leave as is); otherwise a non-negative amount, raising ValueError."""
    v = (raw or '').replace(',', '').strip()
    if not v:
        return None
    try:
        d = D(v)
    except (DecimalError, InvalidOperation, ValueError) as e:
        raise ValueError(f'amount {raw!r} is not a number') from e
    if not d.is_finite():
        raise ValueError(f'amount {raw!r} is not a number')
    if d < 0:
        raise ValueError('a deemed income cannot be negative')
    if d >= D('1000000000000'):
        raise ValueError('amount is too large')
    return to_fixed(d, 2)


def _parse(text: str, heads: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """[{row, code, head, amount, note}] and [{row, message}] from the file."""
    rws = list(csv.reader(io.StringIO(text.lstrip('﻿'))))
    if len(rws) < 2:
        raise BadRequestError('CSV needs a header row and at least one data row')
    if len(rws) > 5001:
        raise BadRequestError('CSV has more than 5,000 data rows; split the file')
    header = [_key(h) for h in rws[0]]
    col = lambda names: next((j for j, h in enumerate(header) if h in names), None)  # noqa: E731
    c_code, c_head, c_amount, c_note = col(_CODE), col(_HEAD), col(_AMOUNT), col(_NOTE)
    if c_code is None:
        raise BadRequestError('missing column emp_code (or EIN)')
    long = c_head is not None and c_amount is not None
    wide = {j: heads[h] for j, h in enumerate(header) if h in heads and j not in (c_code, c_head, c_amount, c_note)}
    if not long and not wide:
        raise BadRequestError('no deemed income head in the header: give head and amount columns, or a column per deemed '
                              'head named by its code or name')
    cell = lambda r, j: (r[j].strip() if j is not None and j < len(r) else '')  # noqa: E731
    lines: list[dict] = []
    errors: list[dict] = []
    for i in range(1, len(rws)):
        r = rws[i]
        if all(not v.strip() for v in r):
            continue
        n, code, note = i + 1, cell(r, c_code), cell(r, c_note) or None
        if not code:
            errors.append({'row': n, 'message': 'no employee code'})
            continue
        pairs = []
        if long:
            head_raw = cell(r, c_head)
            head = heads.get(_key(head_raw))
            if not head:
                errors.append({'row': n, 'message': f'{head_raw or "(blank)"} is not a deemed income head'})
                continue
            pairs.append((head, cell(r, c_amount)))
        else:
            pairs.extend((h, cell(r, j)) for j, h in wide.items())
        for head, raw in pairs:
            try:
                amount = _amount(raw)
            except ValueError as e:
                errors.append({'row': n, 'message': f'{head}: {e}'})
                continue
            if amount is not None:
                lines.append({'row': n, 'code': code, 'head': head, 'amount': amount, 'note': note})
    return lines, errors


def import_deemed(user: AuthUser, run_id: str, text: str | None) -> dict:
    from .services import get_input_run
    run = get_input_run(user, run_id)
    cid = company_id_of(user)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change")
    if not text:
        raise BadRequestError('send CSV as text/csv body or {"csv": "..."}')
    heads = _deemed_heads(cid)
    if not heads:
        raise BadRequestError('there is no active deemed income head; add one under Salary structures first')
    lines, errors = _parse(text, heads)
    by_code = {c.lower(): str(e) for e, c in Employee.objects.for_company(cid).values_list('id', 'emp_code')}
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    emps = {e['id']: e for e in svc.active_employees(cid, p, run)}
    scoped = run['params'].get('employeeIds')
    scoped = {str(e) for e in scoped} if isinstance(scoped, list) else None
    structure: dict[str, dict[str, dict]] = {}
    seen: set[tuple[str, str]] = set()
    valid: list[dict] = []
    for ln in lines:
        n, head = ln['row'], ln['head']
        eid = by_code.get(ln['code'].lower())
        msg = None
        if not eid:
            msg = f"no employee with code {ln['code']}"
        elif is_self(user, eid):
            msg = 'your own pay inputs are added by another HR or payroll user'
        elif (scoped is not None and eid not in scoped) or eid not in emps:
            msg = 'this run does not pay this employee'
        elif not emps[eid]['assignment']:
            msg = 'this employee has no salary assignment for the period'
        else:
            sv = str(emps[eid]['assignment']['structure_version_id'])
            if sv not in structure:
                structure[sv] = {c['code']: c for c in svc.components_for(cid, sv)}
            c = structure[sv].get(head)
            if c is None:
                msg = f"{head} is not in this employee's salary structure"
            elif c.get('formula'):
                msg = f'{head} is worked out by a formula, so an imported amount would be ignored'
            elif (eid, head) in seen:
                msg = f'{head} for {ln["code"]} is in the file twice'
        if msg:
            errors.append({'row': n, 'message': msg})
            continue
        seen.add((eid, head))
        valid.append({**ln, 'employeeId': eid})
    if errors:
        errors.sort(key=lambda e: e['row'])
        raise BadRequestError('some rows have errors; nothing was imported', {'errors': errors})
    if not valid:
        raise BadRequestError('the file has no amounts to import')
    cleared = sum(1 for v in valid if D(v['amount']) == 0)
    with transaction.atomic():
        for eid in {v['employeeId'] for v in valid}:
            mine = [v['head'] for v in valid if v['employeeId'] == eid]
            PayrollInput.objects.for_company(cid).filter(run_id=run['id'], employee_id=eid, component_code__in=mine).delete()
        rows = [PayrollInput(run_id=run['id'], employee_id=v['employeeId'], component_code=v['head'], amount=v['amount'],
                             note=v['note'] or NOTE, created_by_id=user.id) for v in valid if D(v['amount']) > 0]
        PayrollInput.objects.bulk_create(rows)
        # New inputs invalidate a maker review, as for any input.
        if run['status'] == RunStatus.REVIEWED:
            svc.runs(cid).filter(pk=run['id']).update(status=RunStatus.COMPUTED, reviewed_at=None)
        audit('deemed_import', 'payroll_run', actor_id=user.id, row_id=run['id'],
              after={'imported': len(rows), 'cleared': cleared, 'heads': sorted({v['head'] for v in valid})})
    return {'imported': len(rows), 'cleared': cleared}
