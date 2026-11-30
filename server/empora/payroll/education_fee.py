"""
Children's education fees (docs/rigo-parity/07-payroll-processing.md PP-4; Rigo: Changes and Approvals > Children
Education Fee and Children Education Fee Summary): fees paid for a child in a fiscal year, deducted from taxable income
under Income Tax Act Sch. 1 s.1(16B) (the tax.deductions rule's educationFee {rate, cap}).

- An entry is for one child from the employee's family record (son or daughter), one fiscal year, with payment lines
  and at least one proof. The employee's entry is a request in the approvals inbox (request type `education_fee`; Rigo's
  Request, then Recommended after the first of several steps); HR's entry for someone is Assigned and counts at once.
- Tax: the fiscal year's paid total of approved entries goes to the engine as `educationFee`; the engine deducts
  min(total x rate, cap) once a rule version with educationFee is approved (a rule without it: no deduction). Pending,
  rejected and cancelled entries do not count.
- The summary's Eligible is the same min(total x rate, cap) under the rule in force, so it matches the tax working.

Every read is scoped to the company (for_company), except the workflow handler's documented lookup.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import Now

from engines.bs_calendar import ad_to_bs, bs_month_bounds, fiscal_year_of

from empora.core.audit import audit
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import as_uuid
from empora.db.models import EducationFeeEntry, EducationFeePayment, Employee, EmployeeFamily, WorkflowInstance
from empora.notifications.service import notify, user_id_for_employee

from .rules import approved_in_force

Entry = EducationFeeEntry
Payment = EducationFeePayment
Status = EducationFeeEntry.Status
CHILDREN = ('son', 'daughter')
MAX_PAYMENTS = 24


def fy_label(fy: int) -> str:
    return f'{fy}/{str(fy + 1)[-2:]}'


def current_fy() -> int:
    return fiscal_year_of(ad_to_bs(npt_today().isoformat())).start_year


# ---------------------------------------------------------------- rule and totals

def deductions_rule(fy: int) -> dict | None:
    """The approved tax.deductions value in force in the fiscal year: as of today within it, else its first day for a
    year to come and its last day for a past one."""
    start = date.fromisoformat(bs_month_bounds(fy, 4)['startAd'])
    end = date.fromisoformat(bs_month_bounds(fy + 1, 3)['endAd'])
    on = min(max(npt_today(), start), end)
    value = (approved_in_force(on.isoformat()).filter(jurisdiction='NP', rule_key='tax.deductions')
             .order_by('-valid_from_ad', '-created_at', '-id').values_list('value', flat=True).first())
    return value if isinstance(value, dict) else None


def fee_rule(fy: int) -> dict | None:
    """The approved educationFee {rate, cap} in force in the fiscal year; None when the version has none."""
    fee = (deductions_rule(fy) or {}).get('educationFee')
    return fee if isinstance(fee, dict) and fee.get('rate') is not None and fee.get('cap') is not None else None


def eligible(paid: Decimal, rule: dict | None, resident: bool = True) -> Decimal:
    """What the tax calculation deducts for a year's fees: min(paid x rate, cap); none without the rule or for a
    non-resident (as engines/payroll/tax.py)."""
    if not rule or not resident or paid <= 0:
        return Decimal('0.00')
    return min(paid * Decimal(str(rule['rate'])), Decimal(str(rule['cap']))).quantize(Decimal('0.01'))


def totals(company_id: str, employee_ids, fy: int) -> dict[str, Decimal]:
    """{employee id: fees paid in approved entries of the fiscal year}."""
    rows = (Payment.objects.for_company(company_id)
            .filter(entry__employee_id__in=list(employee_ids), entry__fiscal_year_start=fy, entry__status=Status.APPROVED)
            .values('entry__employee_id').annotate(t=Sum('amount')).values_list('entry__employee_id', 't'))
    return {str(e): t for e, t in rows}


# ---------------------------------------------------------------- rows

def children(company_id: str, employee_id: str) -> list[dict]:
    """The employee's sons and daughters from the family record: the only people an entry can be for."""
    if not Employee.objects.for_company(company_id).filter(pk=as_uuid(employee_id)).exists():
        raise NotFoundError('employee not found')
    return [{'id': str(f['id']), 'name': f['name'], 'relation': f['relation']}
            for f in EmployeeFamily.objects.for_company(company_id).filter(employee_id=as_uuid(employee_id), relation__in=CHILDREN)
            .order_by('sort', 'name').values('id', 'name', 'relation')]


def _state(e: dict, recommended: set) -> str:
    """Rigo's state of an entry: Request, Recommended, Approved, Assigned, Rejected or Cancelled."""
    if e['status'] == Status.PENDING:
        return 'recommended' if e['workflow_instance_id'] in recommended else 'request'
    if e['status'] == Status.APPROVED:
        return 'assigned' if e['assigned'] else 'approved'
    return e['status']


def _rows(company_id: str, qs) -> list[dict]:
    from empora.db.models import EmployeeAssignment
    entries = list(qs.order_by('-created_at', '-id').values(
        'id', 'employee_id', 'employee__emp_code', 'employee__name_en', 'family_id', 'family__name', 'family__relation',
        'fiscal_year_start', 'note', 'proof_file_ids', 'status', 'assigned', 'workflow_instance_id', 'created_at', 'decided_by__name',
        'decided_at', 'decision_note'))
    if not entries:
        return []
    ids = [e['id'] for e in entries]
    pays: dict = {}
    pay_rows = Payment.objects.for_company(company_id).filter(entry_id__in=ids).order_by('paid_on', 'id')
    for p in pay_rows.values('entry_id', 'id', 'paid_on', 'amount'):
        pays.setdefault(p['entry_id'], []).append({'id': str(p['id']), 'paidOn': p['paid_on'].isoformat(), 'amount': f"{p['amount']:.2f}"})
    flows = [e['workflow_instance_id'] for e in entries if e['status'] == Status.PENDING and e['workflow_instance_id']]
    recommended = set(WorkflowInstance.objects.for_company(company_id).filter(pk__in=flows, current_step__gt=0)
                      .values_list('id', flat=True)) if flows else set()
    today = npt_today()
    places = {e: (b, d) for e, b, d in EmployeeAssignment.objects.for_company(company_id)
              .filter(employee_id__in={e['employee_id'] for e in entries}, valid__contains=today)
              .values_list('employee_id', 'branch__name_en', 'org_unit__name_en')}
    out = []
    for e in entries:
        lines = pays.get(e['id'], [])
        place = places.get(e['employee_id'], (None, None))
        out.append({
            'id': str(e['id']), 'employeeId': str(e['employee_id']), 'empCode': e['employee__emp_code'], 'name': e['employee__name_en'],
            'branch': place[0], 'department': place[1], 'fiscalYearStart': e['fiscal_year_start'], 'fy': fy_label(e['fiscal_year_start']),
            'child': {'id': str(e['family_id']), 'name': e['family__name'], 'relation': e['family__relation']},
            'payments': lines, 'paid': f"{sum((Decimal(p['amount']) for p in lines), Decimal(0)):.2f}",
            'firstPaidOn': lines[0]['paidOn'] if lines else None, 'note': e['note'], 'proofs': len(e['proof_file_ids'] or []),
            'proofFileIds': [str(f) for f in (e['proof_file_ids'] or [])],
            'status': e['status'], 'state': _state(e, recommended), 'assigned': e['assigned'],
            'requestedAt': e['created_at'].isoformat(), 'reviewedBy': e['decided_by__name'],
            'decidedAt': e['decided_at'].isoformat() if e['decided_at'] else None, 'decisionNote': e['decision_note'],
        })
    return out


STATE_FILTERS = {'request', 'recommended', 'approved', 'assigned', 'rejected', 'cancelled'}


def listing(company_id: str, *, fy: int | None = None, state: str | None = None, employee_id: str | None = None,
            branch_id: str | None = None, org_unit_id: str | None = None) -> list[dict]:
    """Rigo's Children Education Fee list: entries of the fiscal year, newest first, filtered by state and place."""
    from empora.db.models import EmployeeAssignment
    qs = Entry.objects.for_company(company_id).filter(fiscal_year_start=fy or current_fy())
    if employee_id:
        qs = qs.filter(employee_id=as_uuid(employee_id))
    if branch_id or org_unit_id:
        placed = EmployeeAssignment.objects.for_company(company_id).filter(valid__contains=npt_today())
        if branch_id:
            placed = placed.filter(branch_id=as_uuid(branch_id))
        if org_unit_id:
            placed = placed.filter(org_unit_id=as_uuid(org_unit_id))
        qs = qs.filter(employee_id__in=placed.values('employee_id'))
    if state and state not in STATE_FILTERS:
        raise BadRequestError(f'state must be one of {", ".join(sorted(STATE_FILTERS))}')
    rows = _rows(company_id, qs)
    return [r for r in rows if r['state'] == state] if state else rows


def summary_listing(company_id: str, fy: int | None = None) -> dict:
    """Rigo's Children Education Fee Summary: per employee, the year's approved entries, fees paid and the eligible
    deduction under the rule in force."""
    fy = fy or current_fy()
    rule = fee_rule(fy)
    per: dict = {}
    for r in _rows(company_id, Entry.objects.for_company(company_id).filter(fiscal_year_start=fy, status=Status.APPROVED)):
        s = per.setdefault(r['employeeId'], {'employeeId': r['employeeId'], 'empCode': r['empCode'], 'name': r['name'],
                                             'branch': r['branch'], 'department': r['department'], 'entries': 0, 'paid': Decimal(0)})
        s['entries'] += 1
        s['paid'] += Decimal(r['paid'])
    resident = dict(Employee.objects.for_company(company_id).filter(pk__in=list(per)).values_list('id', 'is_resident'))
    rows = []
    for eid, s in sorted(per.items(), key=lambda kv: kv[1]['empCode'] or ''):
        rows.append({**s, 'fy': fy_label(fy), 'paid': f"{s['paid']:.2f}",
                     'eligible': f"{eligible(s['paid'], rule, resident.get(as_uuid(eid), True)):.2f}"})
    return {'fiscalYearStart': fy, 'fy': fy_label(fy), 'rule': rule, 'rows': rows}


# ---------------------------------------------------------------- writes

def _payments(lines) -> list[tuple[date, Decimal]]:
    if not isinstance(lines, list) or not lines:
        raise BadRequestError('add at least one payment')
    if len(lines) > MAX_PAYMENTS:
        raise BadRequestError(f'at most {MAX_PAYMENTS} payments in one entry')
    out = []
    for i, p in enumerate(lines):
        try:
            paid_on = date.fromisoformat(str(p['paidOn']))
            amount = Decimal(str(p['amount'])).quantize(Decimal('0.01'))
        except Exception as exc:  # noqa: BLE001 - any malformed line is the caller's input error
            raise BadRequestError(f'payment {i + 1}: a date (YYYY-MM-DD) and an amount are required') from exc
        if not amount.is_finite() or amount <= 0 or amount >= Decimal('1e12'):
            raise BadRequestError(f'payment {i + 1}: the amount must be more than 0')
        if paid_on > npt_today():
            raise BadRequestError(f'payment {i + 1}: the date cannot be in the future')
        out.append((paid_on, amount))
    return out


def _check(company_id: str, employee_id: str, family_id: str, fy: int) -> None:
    if not Employee.objects.for_company(company_id).filter(pk=as_uuid(employee_id)).exists():
        raise NotFoundError('employee not found')
    child = EmployeeFamily.objects.for_company(company_id).filter(pk=as_uuid(family_id), employee_id=as_uuid(employee_id))
    if not child.filter(relation__in=CHILDREN).exists():
        raise BadRequestError('choose a son or daughter from the employee\'s family record')
    cur = current_fy()
    if fy < cur - 1 or fy > cur:
        raise BadRequestError('entries can be made for this fiscal year or the previous one')


def _create(company_id: str, employee_id: str, actor_id: str, body: dict, *, assigned: bool) -> str:
    from empora.files.store import attach_file
    fy = int(body.get('fiscalYearStart') or current_fy())
    family_id = str(body.get('familyId') or '')
    if not family_id:
        raise BadRequestError('choose the child')
    _check(company_id, employee_id, family_id, fy)
    lines = _payments(body.get('payments'))
    proofs = list(dict.fromkeys(str(f) for f in (body.get('proofFileIds') or [])))
    if not proofs:
        raise BadRequestError('attach the fee receipt (proof is required)')
    note = (body.get('note') or '').strip()[:1000] or None
    e = Entry.objects.create(company_id=company_id, employee_id=employee_id, family_id=family_id, fiscal_year_start=fy, note=note,
                             proof_file_ids=proofs, created_by_id=actor_id, assigned=assigned,
                             status=Status.APPROVED if assigned else Status.PENDING,
                             **({'decided_by_id': actor_id, 'decided_at': Now()} if assigned else {}))
    eid = str(e.pk)
    Payment.objects.bulk_create([Payment(company_id=company_id, entry_id=eid, paid_on=d, amount=a) for d, a in lines])
    for f in proofs:
        attach_file(company_id=company_id, file_id=f, user_id=actor_id, purpose=['employee_document', 'tax_proof'],
                    attached_to=f'education_fee_entry:{eid}')
    audit('create', 'education_fee_entry', actor_id=actor_id, row_id=eid,
          after={'employeeId': employee_id, 'fiscalYearStart': fy, 'payments': len(lines), 'total': str(sum(a for _, a in lines)),
                 'assigned': assigned})
    return eid


def assign(company_id: str, actor_id: str, body: dict) -> dict:
    """HR's entry for an employee: Assigned, counted at once (recorded as verified, as HR's declarations are)."""
    employee_id = str(body.get('employeeId') or '')
    if not employee_id:
        raise BadRequestError('employeeId required')
    with transaction.atomic():
        eid = _create(company_id, employee_id, actor_id, body, assigned=True)
    return _rows(company_id, Entry.objects.for_company(company_id).filter(pk=eid))[0]


def update(company_id: str, entry_id: str, actor_id: str, body: dict) -> dict:
    """HR corrects an entry it assigned: the note and the payment lines."""
    with transaction.atomic():
        e = (Entry.objects.for_company(company_id).select_for_update().filter(pk=as_uuid(entry_id))
             .values('id', 'status', 'assigned').first())
        if not e:
            raise NotFoundError('entry not found')
        if not (e['assigned'] and e['status'] == Status.APPROVED):
            raise ConflictError('only an entry HR assigned can be changed; an employee\'s request is decided in approvals')
        if 'note' in body:
            Entry.objects.for_company(company_id).filter(pk=e['id']).update(note=(body.get('note') or '').strip()[:1000] or None)
        if 'payments' in body:
            lines = _payments(body['payments'])
            Payment.objects.for_company(company_id).filter(entry_id=e['id']).delete()
            Payment.objects.bulk_create([Payment(company_id=company_id, entry_id=e['id'], paid_on=d, amount=a) for d, a in lines])
        audit('update', 'education_fee_entry', actor_id=actor_id, row_id=entry_id, after={k: body[k] for k in ('note',) if k in body}
              | ({'payments': len(body['payments'])} if 'payments' in body else {}))
    return _rows(company_id, Entry.objects.for_company(company_id).filter(pk=e['id']))[0]


def cancel(company_id: str, entry_id: str, actor_id: str, *, own_employee_id: str | None = None) -> dict:
    """Cancel an entry (HR any, an employee only their own pending request); a pending request leaves the inbox."""
    from empora.workflow.service import cancel_workflow
    with transaction.atomic():
        e = (Entry.objects.for_company(company_id).select_for_update().filter(pk=as_uuid(entry_id))
             .values('id', 'status', 'employee_id').first())
        if not e or (own_employee_id and str(e['employee_id']) != str(own_employee_id)):
            raise NotFoundError('entry not found')
        if e['status'] in (Status.CANCELLED, Status.REJECTED) or (own_employee_id and e['status'] != Status.PENDING):
            raise ConflictError(f"entry already {e['status']}")
        Entry.objects.for_company(company_id).filter(pk=e['id']).update(status=Status.CANCELLED, decided_at=Now(),
                                                                        decided_by_id=actor_id)
        if e['status'] == Status.PENDING:
            cancel_workflow('education_fee', str(e['id']))
        audit('cancel', 'education_fee_entry', actor_id=actor_id, row_id=entry_id)
    return {'ok': True}


def submit(company_id: str, employee_id: str, actor_id: str, body: dict) -> dict:
    """The employee's own entry: a request in the approvals inbox."""
    from empora.workflow.service import start_workflow
    with transaction.atomic():
        eid = _create(company_id, employee_id, actor_id, body, assigned=False)
        row = _rows(company_id, Entry.objects.for_company(company_id).filter(pk=eid))[0]
        inst = start_workflow(company_id=company_id, object_type='education_fee', object_id=eid, employee_id=employee_id,
                              title='Children education fee to approve',
                              body=f"Education fee for {row['child']['name']}: NPR {Decimal(row['paid']):,.2f} in FY {row['fy']}, "
                                   f"{row['proofs']} proof file(s).")
        Entry.objects.for_company(company_id).filter(pk=eid).update(workflow_instance_id=inst['id'])
    return _rows(company_id, Entry.objects.for_company(company_id).filter(pk=eid))[0]


def mine(company_id: str, employee_id: str, fy: int | None = None) -> dict:
    fy = fy or current_fy()
    rule = fee_rule(fy)
    rows = _rows(company_id, Entry.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy))
    paid = sum((Decimal(r['paid']) for r in rows if r['status'] == Status.APPROVED), Decimal(0))
    resident = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('is_resident', flat=True).first()
    return {'fiscalYearStart': fy, 'fy': fy_label(fy), 'entries': rows, 'children': children(company_id, employee_id),
            'paid': f'{paid:.2f}', 'eligible': f'{eligible(paid, rule, resident is not False):.2f}', 'rule': rule}


# ---------------------------------------------------------------- workflow

def apply_decision(entry_id: str, state: str, ctx) -> None:
    """Workflow decision handler for 'education_fee': an approved entry counts for tax from the next pay run."""
    # Unscoped on purpose: the handler gets only the entry id, from the workflow instance the engine has just checked in
    # the approver's company; every write after this uses the entry's own company.
    e = EducationFeeEntry.objects.select_for_update().filter(pk=as_uuid(entry_id)).values().first()
    if not e:
        raise NotFoundError('education fee entry not found')
    if e['status'] != Status.PENDING:
        raise ConflictError(f"entry already {e['status']}")
    cid = str(e['company_id'])
    Entry.objects.for_company(cid).filter(pk=e['id']).update(status=state, decided_by_id=ctx.actor_id, decided_at=Now(),
                                                             decision_note=ctx.reason)
    audit(state, 'education_fee_entry', actor_id=ctx.actor_id, row_id=entry_id, after={'reason': ctx.reason})
    fy = fy_label(e['fiscal_year_start'])
    notify(company_id=cid, user_id=user_id_for_employee(e['employee_id']), employee_id=e['employee_id'],
           template=f'education_fee.{state}',
           title='Education fee approved' if state == 'approved' else 'Education fee not approved',
           body=(f'Your children education fee for FY {fy} was approved; your tax is recalculated from the next payroll.'
                 if state == 'approved' else
                 f"Your children education fee for FY {fy} was not approved{f': {ctx.reason}' if ctx.reason else ''}."),
           payload={'entryId': str(entry_id)}, channels=('push',))


def summary(inst: dict) -> dict:
    rows = _rows(str(inst['company_id']), Entry.objects.for_company(str(inst['company_id'])).filter(pk=as_uuid(inst['object_id'])))
    if not rows:
        return {}
    r = rows[0]
    return {'child': r['child']['name'], 'relation': r['child']['relation'], 'fy': r['fy'], 'paid': r['paid'],
            'payments': len(r['payments']), 'proofs': r['proofs'], 'note': r['note']}
