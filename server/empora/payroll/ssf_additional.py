"""
Additional SSF (docs/rigo-parity/07-payroll-processing.md PP-3; Rigo: Changes and Approvals > Additional SSF and SSF
Requests): a voluntary monthly amount an SSF contributor pays on top of the 11% of Basic, from a BS month.

- HR sets, changes or stops the amount (GET/POST/PATCH/DELETE /api/v1/payroll/ssf-additional); an employee asks for it
  (POST/GET /api/v1/me/ssf-requests, request type `ssf_additional`, decided in the approvals inbox, HR by default).
- Pay: a regular or final-settlement run for an SSF contributor deducts the month's amount on its own line,
  "Additional SSF" (SSF_ADD). For tax it is a retirement contribution: the fiscal year's total goes to the engine as part
  of `otherRetirementAnnual`, so the retirement deduction (with its cap) counts it once for the whole year; SSF_ADD is
  not one of the year-to-date retirement codes, so nothing is counted twice.
- The SSF sheet shows it in its own column.
- Download and import (Rigo's Export and Import): GET /api/v1/payroll/ssf-additional.csv is the list as a CSV, and the
  same file, edited, imports back through POST /api/v1/payroll/ssf-additional/import (emp_code, additional, from_bs_year,
  from_bs_month, note; all rows or none; an additional of 0 stops the amount from that month).
- The tax-savings estimate and Optimum CIT count the year's total as a pay run does.

Every read is scoped to the company (for_company).
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now

from engines.bs_calendar import ad_to_bs, fiscal_year_of

from empora.core.audit import audit
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import as_uuid
from empora.db.models import Employee, SalaryAssignment, SsfAdditional, SsfAdditionalRequest
from empora.notifications.service import notify, user_id_for_employee

CODE = 'SSF_ADD'
COMPONENT = {'code': CODE, 'type': 'deduction', 'nameEn': 'Additional SSF', 'nameNe': 'थप सामाजिक सुरक्षा कोष',
             'dependsOnPaymentDays': False, 'taxable': False, 'rounding': 'paisa', 'sortOrder': 201}
Request = SsfAdditionalRequest
ACTIVE = SsfAdditional.State.ACTIVE


def _key(y: int, m: int) -> int:
    return y * 12 + (m - 1)


def _month(k: int) -> tuple[int, int]:
    return k // 12, k % 12 + 1


def month_text(y: int, m: int) -> str:
    return bs_month_name(y, m)


def _covering(y: int, m: int) -> Q:
    """Rows whose span covers BS month (y, m)."""
    starts = Q(from_bs_year__lt=y) | Q(from_bs_year=y, from_bs_month__lte=m)
    ends = Q(to_bs_year__isnull=True) | Q(to_bs_year__gt=y) | Q(to_bs_year=y, to_bs_month__gte=m)
    return starts & ends


def amount_for(company_id: str, employee_id: str, y: int, m: int) -> Decimal | None:
    v = (SsfAdditional.objects.for_company(company_id).filter(_covering(y, m), employee_id=employee_id, state=ACTIVE)
         .order_by('-from_bs_year', '-from_bs_month').values_list('amount', flat=True).first())
    return v if v else None


def fy_total(company_id: str, employee_id: str, fy_start_year: int) -> Decimal:
    """The fiscal year's additional SSF (Shrawan to Asar), month by month."""
    rows = list(SsfAdditional.objects.for_company(company_id).filter(employee_id=employee_id, state=ACTIVE)
                .values_list('amount', 'from_bs_year', 'from_bs_month', 'to_bs_year', 'to_bs_month'))
    if not rows:
        return Decimal(0)
    total = Decimal(0)
    for k in range(_key(fy_start_year, 4), _key(fy_start_year + 1, 3) + 1):
        for amount, fy_, fm, ty, tm in rows:
            if _key(fy_, fm) <= k and (ty is None or k <= _key(ty, tm)):
                total += amount
                break
    return total


def with_component(components: list[dict]) -> list[dict]:
    return components if any(c['code'] == CODE for c in components) else [*components, COMPONENT]


def pay_inputs(company_id: str, emp: dict, y: int, m: int) -> list[dict]:
    """The run input for this month's additional SSF of an SSF contributor (empty otherwise)."""
    if emp.get('regime') != Employee.Regime.SSF:
        return []
    a = amount_for(company_id, emp['id'], y, m)
    return [{'code': CODE, 'amount': str(a), 'note': 'Additional SSF'}] if a else []


# ---------------------------------------------------------------- HR: set, change, stop

def set_amount(company_id: str, employee_id: str, amount: Decimal, y: int, m: int, *, actor_id: str | None,
               request_id: str | None = None, note: str | None = None) -> str | None:
    """From BS month (y, m) the monthly amount is `amount` (0 stops it). Rows from that month on are stopped; a row
    running into it ends the month before. Call inside a transaction. Returns the new row's id."""
    if not 1 <= m <= 12:
        raise BadRequestError('fromBsMonth must be 1 to 12')
    if amount < 0:
        raise BadRequestError('amount cannot be negative')
    mine = SsfAdditional.objects.for_company(company_id).filter(employee_id=employee_id, state=ACTIVE)
    later = Q(from_bs_year__gt=y) | Q(from_bs_year=y, from_bs_month__gte=m)
    mine.filter(later).update(state=SsfAdditional.State.STOPPED, updated_at=Now())
    py, pm = _month(_key(y, m) - 1)
    mine.filter(_covering(py, pm)).update(to_bs_year=py, to_bs_month=pm, updated_at=Now())
    if amount == 0:
        audit('stop', 'ssf_additional', actor_id=actor_id, row_id=employee_id, after={'fromBsYear': y, 'fromBsMonth': m})
        return None
    row = SsfAdditional.objects.create(company_id=company_id, employee_id=employee_id, amount=amount, from_bs_year=y, from_bs_month=m,
                                       request_id=request_id, note=note, created_by_id=actor_id)
    audit('create', 'ssf_additional', actor_id=actor_id, row_id=str(row.pk),
          after={'employeeId': employee_id, 'amount': str(amount), 'fromBsYear': y, 'fromBsMonth': m, 'requestId': request_id})
    return str(row.pk)


def update_row(company_id: str, row_id: str, *, amount: Decimal | None, note: str | None, actor_id: str) -> None:
    row = SsfAdditional.objects.for_company(company_id).filter(pk=as_uuid(row_id), state=ACTIVE).values('id', 'amount').first()
    if not row:
        raise NotFoundError('additional SSF not found')
    changes = {'updated_at': Now()}
    if amount is not None:
        if amount <= 0:
            raise BadRequestError('amount must be more than 0; stop the amount instead')
        changes['amount'] = amount
    if note is not None:
        changes['note'] = note
    SsfAdditional.objects.for_company(company_id).filter(pk=row['id']).update(**changes)
    audit('update', 'ssf_additional', actor_id=actor_id, row_id=row_id, before={'amount': str(row['amount'])},
          after={k: str(v) for k, v in changes.items() if k != 'updated_at'})


def stop_row(company_id: str, row_id: str, y: int, m: int, actor_id: str) -> None:
    """Stop from BS month (y, m): the row ends the month before (or is stopped when it starts then or later)."""
    row = (SsfAdditional.objects.for_company(company_id).filter(pk=as_uuid(row_id), state=ACTIVE)
           .values('id', 'from_bs_year', 'from_bs_month').first())
    if not row:
        raise NotFoundError('additional SSF not found')
    q = SsfAdditional.objects.for_company(company_id).filter(pk=row['id'])
    if _key(y, m) <= _key(row['from_bs_year'], row['from_bs_month']):
        q.update(state=SsfAdditional.State.STOPPED, updated_at=Now())
    else:
        py, pm = _month(_key(y, m) - 1)
        q.update(to_bs_year=py, to_bs_month=pm, updated_at=Now())
    audit('stop', 'ssf_additional', actor_id=actor_id, row_id=row_id, after={'fromBsYear': y, 'fromBsMonth': m})


def current_month() -> tuple[int, int]:
    bs = ad_to_bs(npt_today().isoformat())
    return bs.year, bs.month


def listing(company_id: str, *, has: str | None = None, branch_id: str | None = None, org_unit_id: str | None = None,
            ssf_rate: Decimal = Decimal('0.11')) -> list[dict]:
    """SSF contributors with this month's Basic, SSF (11%), additional amount and total, as Rigo lists them; has='yes'
    keeps those with an amount, 'no' those without."""
    from empora.db.models import EmployeeAssignment
    y, m = current_month()
    today = npt_today()
    emps = Employee.objects.for_company(company_id).filter(regime=Employee.Regime.SSF, status='active')
    placed = EmployeeAssignment.objects.for_company(company_id).filter(valid__contains=today)
    if branch_id:
        emps = emps.filter(pk__in=placed.filter(branch_id=as_uuid(branch_id)).values('employee_id'))
    if org_unit_id:
        emps = emps.filter(pk__in=placed.filter(org_unit_id=as_uuid(org_unit_id)).values('employee_id'))
    people = list(emps.order_by('emp_code').values('id', 'emp_code', 'name_en'))
    ids = [p['id'] for p in people]
    places = {e: b for e, b in placed.filter(employee_id__in=ids).values_list('employee_id', 'branch__name_en')}
    basics = {e: (a or {}).get('BASIC') for e, a in SalaryAssignment.objects.for_company(company_id)
              .filter(employee_id__in=ids, valid__contains=today).values_list('employee_id', 'base_amounts')}
    rows = {}
    for r in (SsfAdditional.objects.for_company(company_id).filter(_covering(y, m) | Q(from_bs_year__gt=y) | Q(from_bs_year=y, from_bs_month__gt=m),
                                                                  employee_id__in=ids, state=ACTIVE)
              .order_by('employee_id', 'from_bs_year', 'from_bs_month').values()):
        rows.setdefault(r['employee_id'], r)
    out = []
    for p in people:
        r = rows.get(p['id'])
        if has == 'yes' and not r or has == 'no' and r:
            continue
        basic = Decimal(str(basics.get(p['id']) or 0))
        ssf = (basic * ssf_rate).quantize(Decimal('0.01'))
        add = r['amount'] if r else Decimal(0)
        out.append({'employeeId': str(p['id']), 'empCode': p['emp_code'], 'name': p['name_en'], 'branch': places.get(p['id']),
                    'basic': f'{basic:.2f}', 'ssf': f'{ssf:.2f}', 'additional': f'{add:.2f}', 'total': f'{ssf + add:.2f}',
                    'id': str(r['id']) if r else None,
                    'from': {'bsYear': r['from_bs_year'], 'bsMonth': r['from_bs_month'],
                             'label': month_text(r['from_bs_year'], r['from_bs_month'])} if r else None,
                    'to': {'bsYear': r['to_bs_year'], 'bsMonth': r['to_bs_month']} if r and r['to_bs_year'] else None,
                    'state': 'active' if r and _key(r['from_bs_year'], r['from_bs_month']) <= _key(y, m)
                    else 'scheduled' if r else 'none',
                    'note': r['note'] if r else None})
    return out


# ---------------------------------------------------------------- download and import (CSV)

CSV_COLUMNS = [
    {'key': 'empCode', 'header': 'emp_code'}, {'key': 'name', 'header': 'name'}, {'key': 'branch', 'header': 'branch'},
    {'key': 'basic', 'header': 'basic'}, {'key': 'ssf', 'header': 'ssf_11_percent'}, {'key': 'additional', 'header': 'additional'},
    {'key': 'total', 'header': 'total'}, {'key': 'fromBsYear', 'header': 'from_bs_year'},
    {'key': 'fromBsMonth', 'header': 'from_bs_month'}, {'key': 'state', 'header': 'state'}, {'key': 'note', 'header': 'note'},
]
STATE_WORD = {'active': 'Active', 'scheduled': 'Scheduled', 'none': ''}


def csv_rows(rows: list[dict]) -> list[dict]:
    """The list as CSV rows: one per SSF contributor, the template the import reads back."""
    return [{**r, 'fromBsYear': (r['from'] or {}).get('bsYear'), 'fromBsMonth': (r['from'] or {}).get('bsMonth'),
             'state': STATE_WORD[r['state']]} for r in rows]


def import_csv(company_id: str, text: str | None, actor_id: str) -> dict:
    """Set amounts from a CSV (emp_code, additional, from_bs_year, from_bs_month, note); other columns are ignored, so
    the download imports back. A row whose amount equals the one running from the same month is skipped; a row without
    a month starts this month; 0 stops the amount. All rows or none: BadRequestError with {errors: [{row, message}]}."""
    if not text:
        raise BadRequestError('send the CSV as a text/csv body or {"csv": "..."}')
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    if len(rows) < 2:
        raise BadRequestError('the CSV needs a header row and at least one data row')
    if len(rows) > 5001:
        raise BadRequestError('the CSV has more than 5,000 data rows; split the file')
    header = [h.strip().lower() for h in rows[0]]
    for h in ('emp_code', 'additional'):
        if h not in header:
            raise BadRequestError(f'missing column {h}')
    people = {code.lower(): (str(eid), regime) for eid, code, regime in
              Employee.objects.for_company(company_id).values_list('id', 'emp_code', 'regime')}
    cy, cm = current_month()
    current = {}
    for r in (SsfAdditional.objects.for_company(company_id).filter(state=ACTIVE)
              .values('employee_id', 'amount', 'from_bs_year', 'from_bs_month')):
        current[(str(r['employee_id']), r['from_bs_year'], r['from_bs_month'])] = r['amount']
    errors, valid, seen = [], [], set()
    for i in range(1, len(rows)):
        rec = {h: (rows[i][j].strip() if j < len(rows[i]) else '') for j, h in enumerate(header)}
        if all(not v for v in rec.values()):
            continue
        n = i + 1
        who = people.get(rec.get('emp_code', '').lower())
        if not who:
            errors.append({'row': n, 'message': f"no employee with code {rec.get('emp_code', '')}"})
            continue
        if who[1] != Employee.Regime.SSF:
            errors.append({'row': n, 'message': f"{rec['emp_code']} is not an SSF contributor"})
            continue
        try:
            amount = Decimal(rec.get('additional', '').replace(',', '') or '0').quantize(Decimal('0.01'))
        except InvalidOperation:
            errors.append({'row': n, 'message': f"additional is not a number: {rec.get('additional')}"})
            continue
        if amount < 0:
            errors.append({'row': n, 'message': 'additional cannot be negative'})
            continue
        try:
            y = int(rec.get('from_bs_year') or cy)
            m = int(rec.get('from_bs_month') or cm)
        except ValueError:
            errors.append({'row': n, 'message': 'from_bs_year and from_bs_month must be whole numbers'})
            continue
        if not 1 <= m <= 12 or not 2000 <= y <= 2200:
            errors.append({'row': n, 'message': f'{y}-{m} is not a BS month'})
            continue
        if who[0] in seen:
            errors.append({'row': n, 'message': f"{rec['emp_code']} appears more than once"})
            continue
        seen.add(who[0])
        running = current.get((who[0], y, m))
        if running == amount or (running is None and amount == 0 and not _has_from(company_id, who[0], y, m)):
            continue
        valid.append((who[0], amount, y, m, rec.get('note') or None))
    if errors:
        raise BadRequestError('some rows have errors; nothing was imported', {'errors': errors})
    with transaction.atomic():
        for employee_id, amount, y, m, note in valid:
            set_amount(company_id, employee_id, amount, y, m, actor_id=actor_id, note=note)
    audit('import', 'ssf_additional', actor_id=actor_id, row_id=company_id, after={'rows': len(valid)})
    return {'imported': len(valid)}


def _has_from(company_id: str, employee_id: str, y: int, m: int) -> bool:
    """Whether an active amount covers BS month (y, m) or starts after it (so a 0 in the import has something to stop)."""
    return (SsfAdditional.objects.for_company(company_id).filter(employee_id=employee_id, state=ACTIVE)
            .filter(_covering(y, m) | Q(from_bs_year__gt=y) | Q(from_bs_year=y, from_bs_month__gt=m)).exists())


# ---------------------------------------------------------------- employee requests (workflow 'ssf_additional')

def _req_row(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'amount': str(r['amount']), 'fromBsYear': r['from_bs_year'],
            'fromBsMonth': r['from_bs_month'], 'from': month_text(r['from_bs_year'], r['from_bs_month']), 'note': r['note'],
            'status': r['status'], 'createdAt': r['created_at'].isoformat() if r['created_at'] else None,
            'decidedAt': r['decided_at'].isoformat() if r['decided_at'] else None, 'decisionNote': r['decision_note']}


def my_requests(company_id: str, employee_id: str) -> dict:
    y, m = current_month()
    reqs = [_req_row(r) for r in Request.objects.for_company(company_id).filter(employee_id=employee_id).order_by('-created_at').values()]
    cur = amount_for(company_id, employee_id, y, m)
    return {'current': {'amount': f'{cur:.2f}' if cur else '0.00', 'bsYear': y, 'bsMonth': m}, 'requests': reqs,
            'fy': fiscal_year_of(ad_to_bs(npt_today().isoformat())).start_year}


def submit(company_id: str, employee_id: str, actor_id: str, amount: Decimal, y: int, m: int, note: str | None) -> dict:
    from empora.workflow.service import cancel_workflow, start_workflow
    if amount < 0:
        raise BadRequestError('amount cannot be negative')
    if not 1 <= m <= 12:
        raise BadRequestError('fromBsMonth must be 1 to 12')
    cy, cm = current_month()
    if _key(y, m) < _key(cy, cm):
        raise BadRequestError('a change can start this month or later')
    regime = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('regime', flat=True).first()
    if regime != Employee.Regime.SSF:
        raise ConflictError('additional SSF is for SSF contributors only')
    with transaction.atomic():
        for pid in (Request.objects.for_company(company_id).select_for_update()
                    .filter(employee_id=employee_id, status=Request.Status.PENDING).values_list('id', flat=True)):
            Request.objects.for_company(company_id).filter(pk=pid).update(
                status=Request.Status.CANCELLED, decided_at=Now(), decision_note='replaced by a newer request')
            cancel_workflow('ssf_additional', str(pid))
        r = Request.objects.create(company_id=company_id, employee_id=employee_id, amount=amount, from_bs_year=y, from_bs_month=m,
                                   note=note, created_by_id=actor_id)
        rid = str(r.pk)
        what = f'NPR {amount:,.2f} a month' if amount else 'stop'
        inst = start_workflow(company_id=company_id, object_type='ssf_additional', object_id=rid, employee_id=employee_id,
                              title='Additional SSF to approve', body=f'Additional SSF: {what} from {month_text(y, m)}.')
        Request.objects.for_company(company_id).filter(pk=rid).update(workflow_instance_id=inst['id'])
        audit('create', 'ssf_additional_request', actor_id=actor_id, row_id=rid,
              after={'amount': str(amount), 'fromBsYear': y, 'fromBsMonth': m})
    return _req_row(Request.objects.for_company(company_id).filter(pk=rid).values().get())


def apply_decision(request_id: str, state: str, ctx) -> None:
    """Workflow decision handler for 'ssf_additional': an approval starts the amount from the requested month."""
    # Unscoped on purpose: the handler gets only the request id, from the workflow instance the engine has just checked
    # in the approver's company; every write after this uses the request's own company.
    req = SsfAdditionalRequest.objects.select_for_update().filter(pk=as_uuid(request_id)).values().first()
    if not req:
        raise NotFoundError('additional SSF request not found')
    if req['status'] != Request.Status.PENDING:
        raise ConflictError(f"request already {req['status']}")
    Request.objects.for_company(str(req['company_id'])).filter(pk=req['id']).update(
        status=state, decided_by_id=ctx.actor_id, decided_at=Now(), decision_note=ctx.reason)
    if state == Request.Status.APPROVED:
        set_amount(str(req['company_id']), str(req['employee_id']), req['amount'], req['from_bs_year'], req['from_bs_month'],
                   actor_id=ctx.actor_id, request_id=str(req['id']), note=req['note'])
    audit(state, 'ssf_additional_request', actor_id=ctx.actor_id, row_id=request_id, after={'reason': ctx.reason})
    when = month_text(req['from_bs_year'], req['from_bs_month'])
    notify(company_id=str(req['company_id']), user_id=user_id_for_employee(req['employee_id']), employee_id=req['employee_id'],
           template=f'ssf_additional.{state}',
           title='Additional SSF approved' if state == 'approved' else 'Additional SSF not approved',
           body=(f'Your additional SSF applies from {when}.' if state == 'approved'
                 else f"Your additional SSF request was not approved{f': {ctx.reason}' if ctx.reason else ''}."),
           payload={'requestId': str(request_id)}, channels=('push',))


def summary(inst: dict) -> dict:
    r = Request.objects.for_company(str(inst['company_id'])).filter(pk=as_uuid(inst['object_id'])).values().first()
    if not r:
        return {}
    cy, cm = current_month()
    cur = amount_for(str(r['company_id']), str(r['employee_id']), cy, cm)
    return {'amount': str(r['amount']), 'from': month_text(r['from_bs_year'], r['from_bs_month']), 'note': r['note'],
            'current': f'{cur:.2f}' if cur else '0.00'}
