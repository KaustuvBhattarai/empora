"""
Arrears inside the regular run, with the Arrear Review (docs/rigo-parity/07-payroll-processing.md PP-21).

A regular run pays the arrears of approved backdated changes of pay: for each locked month of the employee that a salary
change approved after its lock reaches, the pay as if the salary in force now had applied (runs.arrears_for) less what
the month paid, less arrears already paid for it (arrears_paid, migration 0116, and arrears runs from before it). The
ARREARS line goes on the regular payslip, with the statutory shares on the basic pay inside it and per-month, per-head
detail in the explain. HR may set a different amount per employee with a reason (Rigo's inline edit); "Restore
calculated" removes it. A separate arrears run still corrects months on request, and refuses months already paid.
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (
    ArrearsPaid, Employee, PayrollRun, Payslip, PayslipLine, SalaryAssignment, SalaryAssignmentLine, SalaryComponent,
)

from .numbers import fx
from .serializers import text

RunType = PayrollRun.RunType
RunStatus = PayrollRun.Status
D = Decimal
ZERO = D(0)


def _d(v) -> Decimal:
    return D(str(v or 0))


def with_arrears_head(company_id: str, components: list[dict]) -> list[dict]:
    """The components with ARREARS in them (a structure need not list it for arrears to be paid)."""
    if any(c['code'] == 'ARREARS' for c in components):
        return components
    from .runs import component_rows
    return [*components, *component_rows(company_id, ['ARREARS'])]


# ---------------------------------------------------------------- which months, and what is already paid

def changed_months(company_id: str, employee_id: str, before: str) -> list[dict]:
    """The employee's locked months (regular or settlement runs) ending before `before` whose salary may differ from
    what the payslip used: a salary assignment reaching the month with an amount (or a disabled head) the payslip did
    not use, or that starts inside the month, or a head given to the person alone whose amount for the month is not the
    one the payslip used. Each with the earliest and latest effective date inside the month. A month that did not
    really change (a mid-month split the payslip already blended) comes to nothing when worked out again
    (runs.arrears_for). Heads an assignment takes from the pay matrix count at the month's cells (PS-25)."""
    from .pay_matrix import month_cells
    from .runs import ARREARS_SOURCES, blend_segments
    slips = list(Payslip.objects.for_company(company_id).filter(employee_id=employee_id, run__locked_at__isnull=False,
                                                                run__run_type__in=ARREARS_SOURCES, run__period__end_ad__lt=before)
                 .order_by('run__period__start_ad', 'run__locked_at')   # oldest month first, as the Arrear Review lists them
                 .values('run_id', 'run__period__start_ad', 'run__period__end_ad', 'run__period__bs_year', 'run__period__bs_month',
                         'inputs_snapshot'))
    if not slips:
        return []
    made = list(SalaryAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
                .values('valid', 'base_amounts', 'disabled_codes', 'matrix_codes'))
    lines = list(SalaryAssignmentLine.objects.for_company(company_id).filter(employee_id=employee_id)
                 .values('code', 'amount', 'from_bs_year', 'from_bs_month', 'to_bs_year', 'to_bs_month'))
    out = []
    for s in slips:
        lo, hi = s['run__period__start_ad'], s['run__period__end_ad']
        ym = (s['run__period__bs_year'], s['run__period__bs_month'])
        used = ((s['inputs_snapshot'] or {}).get('input') or {}).get('baseAmounts') or {}
        eff: list[date] = []
        stop = hi + timedelta(days=1)
        segs, starts, disabled = [], [], set()
        for a in sorted(made, key=lambda a: a['valid'].lower or date.min):
            v = a['valid']
            if not ((v.lower is None or v.lower <= hi) and (v.upper is None or v.upper > lo)):
                continue
            s_lo = max(v.lower or lo, lo)
            segs.append({'base_amounts': {k: x for k, x in (a['base_amounts'] or {}).items() if x is not None},
                         'days': (min(v.upper or stop, stop) - s_lo).days, 'matrix_codes': list(a['matrix_codes'] or [])})
            starts.append(s_lo)
            disabled |= set(a['disabled_codes'] or [])
        matrix_codes = {c for sg in segs for c in sg['matrix_codes']}
        if matrix_codes:
            # A cell that is missing is not compared here; working the month out again says which (runs.arrears_for).
            mx, _ = month_cells(company_id, employee_id, matrix_codes, hi,
                                ((s['inputs_snapshot'] or {}).get('placement') or {}).get('jobLevel'))
            for sg in segs:
                sg['base_amounts'].update({c: mx[c] for c in sg['matrix_codes'] if c in mx})
        if segs:
            # The month's pay as a run works it out today (runs.blend_segments), against what the payslip used.
            now_ = blend_segments(segs)
            if (any(used.get(k) is None or _d(used[k]) != _d(x) for k, x in now_.items())
                    or any(_d(used.get(c) or 0) != 0 for c in disabled)):
                eff.extend(starts)
        for ln in lines:
            covers = ((ln['from_bs_year'], ln['from_bs_month']) <= ym
                      and (ln['to_bs_year'] is None or (ln['to_bs_year'], ln['to_bs_month']) >= ym))
            if covers and ln['amount'] is not None and (used.get(ln['code']) is None or _d(used[ln['code']]) != ln['amount']):
                eff.append(lo)
        if eff:
            out.append({'runId': str(s['run_id']), 'bsYear': ym[0], 'bsMonth': ym[1], 'start': lo, 'end': hi,
                        'firstChange': min(eff), 'lastChange': max(eff)})
    return out


def _counting(company_id: str, employee_id: str, exclude_run: str | None):
    qs = (ArrearsPaid.objects.for_company(company_id).filter(employee_id=employee_id)
          .exclude(paid_run__status=RunStatus.CANCELLED))
    return qs.exclude(paid_run_id=exclude_run) if exclude_run else qs


def paid_before(company_id: str, employee_id: str, source_run_ids: list[str], exclude_run: str | None) -> dict[str, tuple]:
    """Arrears already paid per source month: (amount, basic). Recorded rows, plus locked arrears runs from before
    arrears_paid existed (their payslips keep the per-month difference)."""
    out: dict[str, tuple] = {}
    recorded = set()
    for r in (_counting(company_id, employee_id, exclude_run).filter(source_run_id__in=source_run_ids)
              .values('source_run_id', 'paid_run_id', 'amount', 'basic_amount')):
        k = str(r['source_run_id'])
        a, b = out.get(k, (ZERO, ZERO))
        out[k] = (a + r['amount'], b + r['basic_amount'])
        recorded.add((k, str(r['paid_run_id'])))
    for rid, snap in (Payslip.objects.for_company(company_id).filter(employee_id=employee_id, run__run_type=RunType.ARREARS,
                                                                    run__locked_at__isnull=False).exclude(run_id=exclude_run)
                      .values_list('run_id', 'inputs_snapshot')):
        for d_ in (snap or {}).get('arrears') or []:
            k = str(d_.get('runId'))
            if k in source_run_ids and (k, str(rid)) not in recorded:
                a, b = out.get(k, (ZERO, ZERO))
                out[k] = (a + _d(d_.get('difference')), b + _d(d_.get('basicDifference')))
    return out


# ---------------------------------------------------------------- the regular run

def for_regular_run(company_id: str, run: dict, emp: dict, pp: dict) -> dict | None:
    """The arrears a regular run pays the employee: ARREARS inputs, the basic part, explain lines, detail for the
    Arrear Review and the arrears_paid rows to record. HR's override (run params arrearsOverride) replaces the amount."""
    from .runs import arrears_for
    months = changed_months(company_id, emp['id'], pp['start_ad'])
    override = ((run.get('params') or {}).get('arrearsOverride') or {}).get(emp['id'])
    if not months and not override:
        return None
    calc = arrears_for(company_id, {'params': {'referencesRunIds': [m['runId'] for m in months]}, 'references_run_id': None},
                       emp) if months else None
    by_run = {m['runId']: m for m in months}
    prior = paid_before(company_id, emp['id'], list(by_run), str(run['id'])) if months else {}
    detail, rows, explain = [], [], []
    total, basic = ZERO, ZERO
    for d_ in (calc or {}).get('detail') or []:
        m = by_run[d_['runId']]
        paid_a, paid_b = prior.get(d_['runId'], (ZERO, ZERO))
        due = _d(d_['difference']) - paid_a
        due_b = _d(d_['basicDifference']) - paid_b
        if due.is_zero():
            continue
        label = bs_month_name(m['bsYear'], m['bsMonth'])
        days = (m['end'] - m['firstChange']).days + 1
        detail.append({'runId': d_['runId'], 'bsYear': m['bsYear'], 'bsMonth': m['bsMonth'], 'label': label,
                       'lastChange': m['lastChange'].isoformat(), 'days': days, 'paid': d_['paid'], 'due': d_['due'],
                       'difference': fx(due), 'basicDifference': fx(due_b), 'paidBefore': fx(paid_a), 'heads': d_.get('heads') or {}})
        explain.append(d_['text'] + (f'; {fx(paid_a)} of it paid earlier, {fx(due)} now' if not paid_a.is_zero() else ''))
        rows.append({'employeeId': emp['id'], 'sourceRunId': d_['runId'], 'bsYear': m['bsYear'], 'bsMonth': m['bsMonth'],
                     'amount': due, 'basic': due_b})
        total, basic = total + due, basic + due_b
    if override:
        amt = _d(override.get('amount'))
        share = (amt / total) if not total.is_zero() else ZERO
        for r in rows:
            r['paid'], r['overridden'] = (r['amount'] * share).quantize(D('0.01')), True
        basic = (basic * share).quantize(D('0.01'))
        explain.append(f"Arrears set by HR to {fx(amt)} (calculated {fx(total)}): {override.get('reason')}")
        inputs = [{'code': 'ARREARS', 'amount': fx(amt), 'note': f"arrears set by HR: {override.get('reason')}"}] if not amt.is_zero() else []
    else:
        inputs = [{'code': 'ARREARS', 'amount': d_['difference'], 'note': f"arrears for {d_['label']}"} for d_ in detail]
    if not inputs and not rows:
        return None
    return {'inputs': inputs, 'basic': basic, 'explain': explain, 'detail': detail, 'rows': rows, 'calculated': fx(total),
            'override': override or None}


def record(company_id: str, run_id: str, rows: list[dict]) -> None:
    """The run's arrears_paid rows, written again on each calculation."""
    ArrearsPaid.objects.for_company(company_id).filter(paid_run_id=run_id).delete()
    ArrearsPaid.objects.bulk_create([
        ArrearsPaid(company_id=company_id, employee_id=r['employeeId'], source_run_id=r['sourceRunId'], bs_year=r['bsYear'],
                    bs_month=r['bsMonth'], paid_run_id=run_id, amount=r['amount'], basic_amount=r.get('basic') or ZERO,
                    paid_amount=r.get('paid', r['amount']), overridden=bool(r.get('overridden'))) for r in rows])


def rows_from_arrears_run(company_id: str, emp: dict, detail: list[dict]) -> list[dict]:
    """arrears_paid rows of a separate arrears run, so a later regular run does not pay the same months again."""
    from .runs import get_period
    out = []
    for d_ in detail:
        p = get_period(company_id, d_['periodId'])
        out.append({'employeeId': emp['id'], 'sourceRunId': d_['runId'], 'bsYear': p['bs_year'], 'bsMonth': p['bs_month'],
                    'amount': _d(d_['difference']), 'basic': _d(d_['basicDifference'])})
    return out


def already_paid(company_id: str, run: dict, ref_ids: list[str]) -> list[str]:
    """Employees and months of an arrears run's referenced runs whose arrears another run already paid."""
    qs = (ArrearsPaid.objects.for_company(company_id).filter(source_run_id__in=ref_ids).exclude(paid_run_id=run['id'])
          .exclude(paid_run__status=RunStatus.CANCELLED))
    only = run['params'].get('employeeIds')
    if isinstance(only, list):
        qs = qs.filter(employee_id__in=only)
    return sorted({f"{r['employee__emp_code']}: {bs_month_name(r['bs_year'], r['bs_month'])}"
                   for r in qs.values('employee__emp_code', 'bs_year', 'bs_month')})


# ---------------------------------------------------------------- the Arrear Review (API)

class OverrideIn(serializers.Serializer):
    amount = serializers.RegexField(r'^-?\d{1,12}(\.\d{1,2})?$', allow_null=True)
    reason = text(trim=True, min=3, max=300, required=False, null=True)


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def _run(cid: str, run_id: str) -> dict:
    from .runs import get_run
    run = get_run(cid, run_id)
    if run['run_type'] != RunType.REGULAR:
        raise ConflictError('the Arrear Review is part of a regular run')
    return run


COLUMNS = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'name', 'header': 'Employee'},
           {'key': 'lastChange', 'header': 'Last change'}, {'key': 'days', 'header': 'Arrear days'},
           {'key': 'months', 'header': 'Months'}, {'key': 'calculated', 'header': 'Calculated'},
           {'key': 'amount', 'header': 'Amount'}, {'key': 'reason', 'header': 'Reason'}]


def review(user: AuthUser, run_id: str, fmt: str | None = None) -> dict:
    """GET /payroll/runs/<id>/arrears: per employee, the last change date, arrear days, each affected head, the months,
    the calculated arrears and what the run pays (HR's amount when set)."""
    _require(user)
    cid = company_id_of(user)
    run = _run(cid, run_id)
    overrides = (run['params'] or {}).get('arrearsOverride') or {}
    names = dict(SalaryComponent.objects.for_company(cid).values_list('code', 'name_en'))
    paid_lines = dict(PayslipLine.objects.for_company(cid).filter(payslip__run_id=run['id'], component_code='ARREARS')
                      .values('payslip__employee_id').annotate(t=Sum('amount')).values_list('payslip__employee_id', 't'))
    out = []
    for s in (Payslip.objects.for_company(cid).filter(run_id=run['id']).order_by('employee__emp_code')
              .values('employee_id', 'inputs_snapshot', 'employee__emp_code', 'employee__name_en', 'gross', 'net')):
        snap = s['inputs_snapshot'] or {}
        detail = snap.get('regularArrears') or []
        eid = str(s['employee_id'])
        ov = overrides.get(eid)
        if not detail and not ov:
            continue
        heads: dict[str, Decimal] = {}
        for d_ in detail:
            for code, v in (d_.get('heads') or {}).items():
                heads[code] = heads.get(code, ZERO) + _d(v)
        calculated = sum((_d(d_['difference']) for d_ in detail), ZERO)
        out.append({'employeeId': eid, 'empCode': s['employee__emp_code'], 'name': s['employee__name_en'],
                    'lastChange': max((d_['lastChange'] for d_ in detail), default=None),
                    'days': sum(int(d_['days']) for d_ in detail), 'months': ', '.join(d_['label'] for d_ in detail),
                    'heads': [{'code': c, 'name': names.get(c, c), 'amount': fx(v)} for c, v in sorted(heads.items()) if not v.is_zero()],
                    'calculated': fx(calculated), 'amount': fx(_d(paid_lines.get(s['employee_id']))),
                    'override': ov, 'reason': (ov or {}).get('reason'), 'gross': fx(s['gross']), 'net': fx(s['net'])})
    if fmt == 'csv':
        return {'format': 'csv', 'filename': f"arrears-{run['id']}", 'columns': COLUMNS, 'rows': out}
    return {'format': 'json', 'runId': run['id'], 'status': run['status'], 'rows': out,
            'total': fx(sum((_d(r['amount']) for r in out), ZERO))}


def _set(user: AuthUser, cid: str, run: dict, employee_id: str, amount: str | None, reason: str | None) -> None:
    from .runs import runs as run_rows
    from .services import INPUT_STATUSES
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; its arrears can no longer change")
    emp = Employee.objects.for_company(cid).filter(pk=parse_uuid(employee_id)).values('id', 'emp_code').first()
    if not emp:
        raise NotFoundError('employee not found')
    assert_not_self(user, str(emp['id']), 'another HR or payroll user must set your own arrears')
    params = dict(run['params'] or {})
    ov = dict(params.get('arrearsOverride') or {})
    before = ov.get(str(emp['id']))
    if amount is None:
        ov.pop(str(emp['id']), None)
    else:
        if not (reason or '').strip():
            raise BadRequestError('give the reason for the amount')
        ov[str(emp['id'])] = {'amount': f'{D(amount):.2f}', 'reason': reason.strip()}
    params['arrearsOverride'] = ov
    upd: dict = {'params': params}
    if run['status'] == RunStatus.REVIEWED:
        upd.update(status=RunStatus.COMPUTED, reviewed_at=None)
    run_rows(cid).filter(pk=run['id']).update(**upd)
    run['params'] = params
    audit('arrears_override', 'payroll_run', actor_id=user.id, row_id=run['id'],
          before={'employeeId': str(emp['id']), 'override': before},
          after={'employeeId': str(emp['id']), 'amount': None if amount is None else f'{D(amount):.2f}', 'reason': reason})


@transaction.atomic
def set_override(user: AuthUser, run_id: str, employee_id: str, body: dict) -> dict:
    """PATCH /payroll/runs/<id>/arrears/<employeeId> {amount|null, reason}: HR's amount, or null to restore the
    calculated arrears. Calculate the run again to pay it."""
    _require(user)
    b = plain(validate(OverrideIn, body))
    cid = company_id_of(user)
    run = _run(cid, run_id)
    _set(user, cid, run, employee_id, b.get('amount'), b.get('reason'))
    return {'ok': True, 'recalculate': True}


@transaction.atomic
def import_overrides(user: AuthUser, run_id: str, text_: str | None) -> dict:
    """POST /payroll/runs/<id>/arrears/import: "Employee code, Amount, Reason" (a blank amount restores the
    calculated arrears). All or nothing."""
    _require(user)
    cid = company_id_of(user)
    run = _run(cid, run_id)
    if not text_ or not text_.strip():
        raise BadRequestError('the file is empty')
    table = list(csv.reader(io.StringIO(text_.lstrip('﻿'))))
    head = [h.strip().lower() for h in table[0]]
    try:
        ci = next(i for i, h in enumerate(head) if h in ('employee code', 'empcode', 'emp code'))
        ai = next(i for i, h in enumerate(head) if h in ('amount', 'arrears'))
    except StopIteration:
        raise BadRequestError('the file needs the columns "Employee code", "Amount" and "Reason"') from None
    ri = next((i for i, h in enumerate(head) if h == 'reason'), None)
    ids = dict(Employee.objects.for_company(cid).values_list('emp_code', 'id'))
    errors, done = [], 0
    for n, row in enumerate(table[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        cell = (lambda i: row[i].strip() if i is not None and i < len(row) else '')
        code, raw, reason = cell(ci), cell(ai).replace(',', ''), cell(ri)
        if code not in ids:
            errors.append({'line': n, 'error': f'{code or "(blank)"} is not an employee'})
            continue
        try:
            amt = None if raw == '' else f'{D(raw):.2f}'
        except ArithmeticError:
            errors.append({'line': n, 'error': f'{raw} is not an amount'})
            continue
        if amt is not None and len(reason) < 3:
            errors.append({'line': n, 'error': 'give the reason for the amount'})
            continue
        try:
            _set(user, cid, run, str(ids[code]), amt, reason or None)
        except (ConflictError, BadRequestError) as e:
            errors.append({'line': n, 'error': str(e)})
            continue
        done += 1
    if errors:
        transaction.set_rollback(True)
        return {'ok': False, 'imported': 0, 'errors': errors}
    return {'ok': True, 'imported': done, 'errors': [], 'recalculate': True}
