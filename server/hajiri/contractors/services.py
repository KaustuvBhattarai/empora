"""
Contractor payments: a bill (or a wage sheet) paid outside payroll, from draft to paid.

    draft --submit--> pending --a different person approves in Approvals--> approved --mark paid--> paid
      |                  |--rejected / withdrawn by its maker
      `--cancelled       approved --cancelled, with a reason (nothing was paid)

- Whoever prepared a payment (created, edited or submitted it: `preparers`) never approves or pays it (SEC-C-03, as for
  pay runs). Submitting refuses when nobody else could approve it, and says how to unblock it.
- The approval is signed (Ed25519, hajiri.core.signing; SEC-B-16) over the payment's figures and lines. Marking it paid
  checks that signature against the payment as it stands; a payment whose approval no longer verifies is refused and
  the administrators are alerted.
- Approved and paid payments are frozen. A mistake is corrected with a new payment that names the one it corrects; its
  lines may be negative (an amount to recover).
- VAT and TDS come from the approved statutory rules in force on the payment's last day (tax.py).

Only HR and payroll administrators (MODULE_ROLES['contractors']) see or touch payments; another company's payment is
not found.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce, Now

from engines.bs_calendar import ad_to_bs, bs_month_bounds
from hajiri.core.audit import audit
from hajiri.core.audit_chain import canonical
from hajiri.core.auth import AuthUser
from hajiri.core.clock import npt_today
from hajiri.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from hajiri.core.users import user_ids_with_role
from hajiri.core.validation import parse_uuid, plain, validate
from hajiri.db.models import AuditLog, Contractor, ContractorPayment, ContractorPaymentLine, Employee
from hajiri.files.store import attach_file, read_file

from . import tax
from .directory import bank_accounts
from .rates import worker
from .serializers import CancelIn, DecideIn, PaymentIn, PaymentsQueryIn, PaymentUpdateIn, PayIn

OBJECT_TYPE = 'contractor_payment'
Status = ContractorPayment.Status
PREPARER_ACTIONS = ('create', 'update', 'submit')
NOBODY_ELSE = ('nobody else can approve this payment: the person who prepares a contractor payment never approves it. '
               'Add another HR user or administrator, or ask an administrator to make contractor payments the payroll '
               "administrators' to approve in Settings, Approval flows")
CONTRACTOR_COLS = ('id', 'code', 'name', 'kind', 'pan', 'vat_registered', 'vat_no', 'tds_category', 'status',
                   'licence_valid_from', 'licence_valid_to', 'bank_name', 'bank_branch', 'bank_account_name',
                   'bank_account_last4')
D = tax.D
q2 = tax.q2


def _s(v) -> str | None:
    return None if v is None else str(v)


# ---------------------------------------------------------------- reading

def _payment(company_id: str, id_, *, lock: bool = False) -> ContractorPayment:
    qs = ContractorPayment.objects.for_company(company_id)
    if lock:
        qs = qs.select_for_update()
    p = qs.filter(pk=parse_uuid(id_)).first()
    if not p:
        raise NotFoundError('payment not found')
    return p


def _this(p: ContractorPayment):
    """The payment's own row, for an update: through its company's scope like every other read here."""
    return ContractorPayment.objects.for_company(p.company_id).filter(pk=p.pk)


def _lines_of(p: ContractorPayment):
    return ContractorPaymentLine.objects.for_company(p.company_id).filter(payment_id=p.pk)


def _contractor(company_id: str, contractor_id) -> dict | None:
    return Contractor.objects.for_company(company_id).filter(pk=contractor_id).values(*CONTRACTOR_COLS).first()


def preparers(company_id: str, payment_id: str) -> set[str]:
    """Everyone who created, edited or submitted the payment (the audit log), and its recorded maker and submitter."""
    ids = {str(a) for a in AuditLog.objects.filter(table_name=OBJECT_TYPE, row_id=str(payment_id), action__in=PREPARER_ACTIONS,
                                                   actor_id__isnull=False).values_list('actor_id', flat=True)}
    row = ContractorPayment.objects.for_company(company_id).filter(pk=payment_id).values('created_by_id', 'submitted_by_id').first() or {}
    ids.update(str(v) for v in row.values() if v)
    return ids


def _line_out(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': _s(r['employee_id']), 'employee': r.get('employee_name'),
            'employeeCode': r.get('employee_code'), 'description': r['description'], 'quantity': _s(r['quantity']),
            'unit': r['unit'], 'rate': _s(r['rate']), 'otHours': _s(r['ot_hours']), 'otRate': _s(r['ot_rate']),
            'amount': _s(r['amount']), 'origin': r['origin'], 'adjustReason': r['adjust_reason']}


def _lines(p: ContractorPayment) -> list[dict]:
    return list(_lines_of(p).order_by('sort_order', 'id')
                .values('id', 'employee_id', 'description', 'quantity', 'unit', 'rate', 'ot_hours', 'ot_rate', 'amount',
                        'origin', 'adjust_reason', employee_name=F('employee__name_en'),
                        employee_code=F('employee__emp_code')))


# ---------------------------------------------------------------- lines and totals

def _line_amount(it: dict, *, may_be_negative: bool) -> Decimal:
    """The line's amount: as given, or quantity x rate plus overtime hours x overtime rate."""
    if it.get('amount') is not None:
        amount = D(it['amount'])
    elif it.get('quantity') is not None and it.get('rate') is not None:
        amount = D(it['quantity']) * D(it['rate']) + D(it.get('otHours') or 0) * D(it.get('otRate') or 0)
    else:
        raise BadRequestError(f'"{it["description"]}": give an amount, or a quantity and a rate')
    if amount < 0 and not may_be_negative:
        raise BadRequestError(f'"{it["description"]}": a line cannot be negative except on a correction')
    return q2(amount)


def _write_lines(company_id: str, payment_id: str, lines: list[dict], *, may_be_negative: bool) -> None:
    emp_ids = {it['employeeId'] for it in lines if it.get('employeeId')}
    if emp_ids and Employee.objects.for_company(company_id).filter(pk__in=emp_ids).count() != len(emp_ids):
        raise BadRequestError('a worker on a line does not exist in your company')
    ContractorPaymentLine.objects.for_company(company_id).filter(payment_id=payment_id).delete()
    ContractorPaymentLine.objects.bulk_create([ContractorPaymentLine(
        payment_id=payment_id, sort_order=i, employee_id=it.get('employeeId'), description=it['description'],
        quantity=it.get('quantity'), unit=it.get('unit'), rate=it.get('rate'), ot_hours=it.get('otHours') or 0,
        ot_rate=it.get('otRate'), amount=_line_amount(it, may_be_negative=may_be_negative)) for i, it in enumerate(lines)])


def _figures(p: ContractorPayment, contractor: dict | None) -> dict:
    """Gross from the lines, plus the service charge, VAT and TDS: {'gross', 'service_charge', 'vat', 'tds', 'net',
    'tax', 'issues'}."""
    gross = _lines_of(p).aggregate(t=Coalesce(Sum('amount'), Value(Decimal(0))))['t']
    sc = q2(p.service_charge or 0)
    payee = {'pan': contractor.get('pan'), 'vat_registered': contractor.get('vat_registered')} if contractor else {}
    category = p.tds_category or (contractor or {}).get('tds_category')
    got = tax.compute(payee=payee, before_vat=q2(gross) + sc, category=category, on=p.period_to)
    return {'gross': q2(gross), 'service_charge': sc, **got}


def _recompute(p: ContractorPayment, contractor: dict | None) -> list[dict]:
    """Store the payment's figures (a draft only) and return the tax warnings."""
    f = _figures(p, contractor)
    _this(p).update(gross=f['gross'], vat=f['vat'], tds=f['tds'], net=f['net'], tax=f['tax'],
                                                     updated_at=Now())
    return f['issues']


def issues(company_id: str, p: ContractorPayment, contractor: dict | None) -> list[dict]:
    """What stops the payment being submitted ('block') and what HR should know ('warn')."""
    out: list[dict] = []
    n = _lines_of(p).count()
    if not n:
        out.append({'level': 'block', 'code': 'no_lines', 'message': 'Add at least one line.'})
    p.refresh_from_db(fields=['gross', 'net', 'service_charge'])
    if not p.corrects_id and n and p.net <= 0:
        out.append({'level': 'block', 'code': 'not_positive', 'message': 'The amount to pay must be more than zero.'})
    if contractor and contractor['status'] != Contractor.Status.ACTIVE:
        out.append({'level': 'block', 'code': 'inactive', 'message': 'This contractor is inactive.'})
    if contractor and p.invoice_no and not p.corrects_id and (
            ContractorPayment.objects.for_company(company_id).filter(contractor_id=p.contractor_id, corrects__isnull=True,
                                                                     invoice_no__iexact=p.invoice_no)
            .exclude(pk=p.pk).filter(status__in=(Status.PENDING, Status.APPROVED, Status.PAID)).exists()):
        out.append({'level': 'block', 'code': 'duplicate_invoice',
                    'message': f'Bill {p.invoice_no} of this contractor is already in another payment.'})
    if p.source == ContractorPayment.Source.INVOICE and not p.invoice_file_id and not p.corrects_id:
        out.append({'level': 'warn', 'code': 'no_invoice_file', 'message': 'No copy of the bill is attached.'})
    if contractor and contractor['kind'] == Contractor.Kind.LABOUR_SUPPLIER:
        from hajiri.workforce.catalog import licence_state
        st = licence_state(contractor, p.period_to)
        if st in ('expired', 'not_yet'):
            out.append({'level': 'warn', 'code': 'licence', 'message': "The supplier's labour licence was not valid for this period."})
        elif st == 'unknown':
            out.append({'level': 'warn', 'code': 'licence', 'message': "The supplier's labour licence validity is not recorded."})
    if contractor and not contractor['bank_account_last4']:
        out.append({'level': 'warn', 'code': 'no_bank', 'message': 'No bank account is on file for this contractor.'})
    out.extend(_figures(p, contractor)['issues'])
    return out


# ---------------------------------------------------------------- drafting

def _check_correction(company_id: str, corrects_id: str | None, contractor_id: str) -> None:
    if not corrects_id:
        return
    orig = ContractorPayment.objects.for_company(company_id).filter(pk=corrects_id).values('contractor_id', 'status').first()
    if not orig:
        raise BadRequestError('the payment to correct does not exist in your company')
    if str(orig['contractor_id']) != str(contractor_id):
        raise BadRequestError('a correction is for the same contractor as the payment it corrects')
    if orig['status'] not in (Status.APPROVED, Status.PAID):
        raise BadRequestError('only an approved or paid payment is corrected; change a draft directly')


def _attach_invoice(company_id: str, user: AuthUser, payment_id: str, file_id: str | None) -> None:
    if file_id:
        attach_file(company_id=company_id, file_id=file_id, user_id=user.id, purpose='contractor_invoice',
                    attached_to=f'{OBJECT_TYPE}:{payment_id}')


def create_payment(user: AuthUser, body: dict) -> dict:
    """POST /contractors/payments: a draft bill for a contractor."""
    company_id = worker(user)
    b = plain(validate(PaymentIn, body))
    if b['to'] < b['from']:
        raise BadRequestError('the period cannot end before it starts')
    contractor = _contractor(company_id, b['contractorId'])
    if not contractor:
        raise BadRequestError('that contractor does not exist in your company')
    _check_correction(company_id, b.get('correctsId'), b['contractorId'])
    with transaction.atomic():
        p = ContractorPayment.objects.create(
            company_id=company_id, contractor_id=b['contractorId'], period_from=b['from'], period_to=b['to'],
            invoice_no=b.get('invoiceNo'), invoice_date=b.get('invoiceDate'), description=b.get('description'),
            service_charge=b.get('serviceCharge') or 0, tds_category=b.get('tdsCategory'), corrects_id=b.get('correctsId'),
            created_by_id=user.id)
        _write_lines(company_id, str(p.pk), b['lines'], may_be_negative=bool(b.get('correctsId')))
        _attach_invoice(company_id, user, str(p.pk), b.get('invoiceFileId'))
        if b.get('invoiceFileId'):
            _this(p).update(invoice_file_id=b['invoiceFileId'])
        p.refresh_from_db()
        _recompute(p, contractor)
        audit('create', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk),
              after={k: v for k, v in b.items() if k != 'lines'} | {'lines': len(b['lines'])})
    return payment_detail(user, str(p.pk))


def update_payment(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /contractors/payments/:id: change a draft (its lines, when given, replace the old ones)."""
    company_id = worker(user)
    b = plain(validate(PaymentUpdateIn, body, partial=True))
    with transaction.atomic():
        p = _payment(company_id, id_, lock=True)
        if p.status != Status.DRAFT:
            raise ConflictError(f'only a draft is changed; this payment is {p.status}')
        sets = {col: b[k] for k, col in (('from', 'period_from'), ('to', 'period_to'), ('invoiceNo', 'invoice_no'),
                                          ('invoiceDate', 'invoice_date'), ('description', 'description'),
                                          ('tdsCategory', 'tds_category')) if k in b}
        if 'serviceCharge' in b:
            sets['service_charge'] = b['serviceCharge'] or 0
        if (sets.get('period_to', p.period_to)) < (sets.get('period_from', p.period_from)):
            raise BadRequestError('the period cannot end before it starts')
        if 'invoiceFileId' in b:
            _attach_invoice(company_id, user, str(p.pk), b['invoiceFileId'])
            sets['invoice_file_id'] = b['invoiceFileId']
        if sets:
            _this(p).update(**sets, updated_at=Now())
        if 'lines' in b:
            _write_lines(company_id, str(p.pk), b['lines'], may_be_negative=bool(p.corrects_id))
        p.refresh_from_db()
        _recompute(p, _contractor(company_id, p.contractor_id))
        audit('update', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk),
              after={k: v for k, v in b.items() if k != 'lines'} | ({'lines': len(b['lines'])} if 'lines' in b else {}))
    return payment_detail(user, str(p.pk))


# ---------------------------------------------------------------- submitting and the approval

def submit_payment(user: AuthUser, id_: str) -> dict:
    """POST /contractors/payments/:id/submit: send a draft for approval by a different person."""
    from hajiri.workflow.service import start_workflow, step_approvers
    company_id = worker(user)
    with transaction.atomic():
        p = _payment(company_id, id_, lock=True)
        if p.status != Status.DRAFT:
            raise ConflictError(f'only a draft is submitted; this payment is {p.status}')
        contractor = _contractor(company_id, p.contractor_id)
        _recompute(p, contractor)
        blocking = [i['message'] for i in issues(company_id, p, contractor) if i['level'] == 'block']
        if blocking:
            raise BadRequestError(' '.join(blocking))
        p.refresh_from_db()
        _this(p).update(status=Status.PENDING, submitted_by_id=user.id, submitted_at=Now(),
                                                         updated_at=Now())
        audit('submit', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk), after={'net': str(p.net)})
        name = contractor['name'] if contractor else 'Contract workers'
        # No subject: the payment is about a contractor, so no line manager ever sees it; its preparers are its makers.
        inst = start_workflow(company_id=company_id, object_type=OBJECT_TYPE, object_id=str(p.pk), employee_id=None,
                              title='Contractor payment to approve',
                              body=f'{name}: {tax.q2(p.net)} for {p.period_from} to {p.period_to}', amount=p.net)
        if not step_approvers(inst):
            raise ConflictError(NOBODY_ELSE)
        _this(p).update(workflow_instance_id=inst['id'])
    return payment_detail(user, str(p.pk))


def approval_payload(p: ContractorPayment, approver_id: str) -> str:
    """What the approval signs: the payment, its payee, every figure and a digest of its lines."""
    lines = [{k: _s(v) for k, v in r.items()} for r in _lines_of(p)
             .order_by('sort_order', 'id').values('employee_id', 'description', 'quantity', 'rate', 'ot_hours', 'ot_rate', 'amount')]
    body = {'paymentId': str(p.pk), 'companyId': str(p.company_id), 'contractorId': _s(p.contractor_id),
            'periodFrom': str(p.period_from), 'periodTo': str(p.period_to), 'invoiceNo': p.invoice_no,
            'gross': str(q2(p.gross)), 'serviceCharge': str(q2(p.service_charge)), 'vat': str(q2(p.vat)), 'tds': str(q2(p.tds)),
            'net': str(q2(p.net)), 'lines': hashlib.sha256(canonical(lines).encode()).hexdigest(), 'approverId': str(approver_id)}
    return canonical(body)


def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision handler (inside the decision's transaction). An approval by anyone who prepared the payment
    raises and undoes the whole decision; a rejection by its maker withdraws it."""
    from hajiri.core.signing import sign_approval
    from hajiri.notifications.service import notify
    # The engine calls this for its own (already company-scoped) instance; only the object id is passed.
    p = ContractorPayment.objects.select_for_update().filter(pk=object_id).first()
    if p is None or p.status != Status.PENDING:
        raise ConflictError('this payment was already decided')
    actor = str(ctx.actor_id)
    makers = preparers(str(p.company_id), str(p.pk))
    if state == 'approved':
        if actor in makers:
            raise ForbiddenError('a different person must approve this payment: you prepared it')
        payload = approval_payload(p, actor)
        signature = sign_approval(OBJECT_TYPE, payload)
        _this(p).update(status=Status.APPROVED, decided_by_id=actor, decided_at=Now(),
                                                         decision_note=ctx.reason, approval_payload=payload,
                                                         approval_signature=signature, updated_at=Now())
        audit('approve', OBJECT_TYPE, actor_id=actor, row_id=str(p.pk), after={'payload': payload, 'signature': signature})
    else:
        new = Status.CANCELLED if actor in makers else Status.REJECTED
        _this(p).update(status=new, decided_by_id=actor, decided_at=Now(),
                                                         decision_note=ctx.reason, updated_at=Now())
        audit(str(new), OBJECT_TYPE, actor_id=actor, row_id=str(p.pk), after={'reason': ctx.reason})
    for uid in makers - {actor}:
        ok = state == 'approved'
        notify(company_id=str(p.company_id), user_id=uid, template=f'{OBJECT_TYPE}.{"approved" if ok else "rejected"}',
               title='Contractor payment approved' if ok else 'Contractor payment not approved',
               body=(f'The payment of {q2(p.net)} was approved and can be paid.' if ok
                     else f'The payment of {q2(p.net)} was not approved: {ctx.reason or "no reason given"}'),
               payload={'paymentId': str(p.pk)})


def approval_check(p: ContractorPayment) -> dict:
    """Whether the payment's approval still holds: {'status': 'valid' | 'invalid' | 'unsigned' | 'unverifiable',
    'reason'}. The signature must verify and its payload must be the payment as it stands now."""
    import hmac

    from hajiri.core.signing import approval_status
    if not p.approval_signature or not p.approval_payload or not p.decided_by_id:
        return {'status': 'unsigned', 'reason': 'the payment has no approval signature'}
    status = approval_status(OBJECT_TYPE, p.approval_payload, p.approval_signature)
    if status != 'valid':
        return {'status': status, 'reason': {'unverifiable': 'it was signed with a data key version that is no longer '
                                                             'configured'}.get(status, 'the signature does not match')}
    if not hmac.compare_digest(p.approval_payload, approval_payload(p, str(p.decided_by_id))):
        return {'status': 'invalid', 'reason': 'the payment or its lines changed after it was approved'}
    return {'status': 'valid', 'reason': None}


def decide_payment(user: AuthUser, id_: str, body: dict) -> dict:
    """POST /contractors/payments/:id/decide {decision, reason}: the same decision as in Approvals."""
    from hajiri.workflow.service import decide
    company_id = worker(user)
    b = validate(DecideIn, body)
    p = _payment(company_id, id_)
    if p.status != Status.PENDING or not p.workflow_instance_id:
        raise ConflictError(f'this payment is {p.status}')
    decide(user, str(p.workflow_instance_id), b['decision'], reason=b.get('reason'))
    return payment_detail(user, str(p.pk))


def cancel_payment(user: AuthUser, id_: str, body: dict) -> dict:
    """POST /contractors/payments/:id/cancel: drop a draft, withdraw one waiting for approval, or cancel an approved
    payment that was not paid (with a reason). A paid payment is corrected instead."""
    from hajiri.workflow.service import cancel_workflow
    company_id = worker(user)
    reason = (validate(CancelIn, body).get('reason') or '').strip()
    with transaction.atomic():
        p = _payment(company_id, id_, lock=True)
        if p.status == Status.PENDING:
            if user.id not in preparers(str(p.company_id), str(p.pk)):
                raise ForbiddenError('only the person who prepared it withdraws a payment waiting for approval; an '
                                     'approver rejects it instead')
            cancel_workflow(OBJECT_TYPE, str(p.pk))
        elif p.status == Status.APPROVED:
            if len(reason) < 3:
                raise BadRequestError('give a reason (at least 3 characters) to cancel an approved payment')
        elif p.status != Status.DRAFT:
            raise ConflictError(f'this payment is {p.status}; a paid payment is corrected with a new payment')
        before = p.status
        _this(p).update(status=Status.CANCELLED, decision_note=reason or p.decision_note,
                                                         updated_at=Now())
        audit('cancel', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk), before={'status': before}, after={'reason': reason or None})
    return payment_detail(user, str(p.pk))


# ---------------------------------------------------------------- paying

def require_approval(company_id: str, p: ContractorPayment) -> None:
    """Refuse (409) to pay a payment whose approval does not hold, and alert the administrators. Called before the
    paying transaction opens: a refusal inside it would roll the alert back with it."""
    got = approval_check(p)
    if got['status'] != 'valid':
        from hajiri.core.audit_chain import raise_alert
        raise_alert('approval_signature', {'object': OBJECT_TYPE, 'id': str(p.pk), 'companyId': str(company_id), **got})
        raise ConflictError(f"this payment's approval does not verify: {got['reason']}. Nothing was paid. Check it, then "
                            'cancel it and prepare it again; the administrators have been alerted.')


def pay_payment(user: AuthUser, id_: str, body: dict) -> dict:
    """POST /contractors/payments/:id/pay {method, reference, paidOn}: record that an approved payment was paid."""
    company_id = worker(user)
    b = plain(validate(PayIn, body))
    if date.fromisoformat(str(b['paidOn'])) > npt_today():
        raise BadRequestError('the payment date cannot be in the future')
    if b['method'] != ContractorPayment.Method.CASH and not b.get('reference'):
        raise BadRequestError('give the bank or cheque reference')
    p = _payment(company_id, id_)
    if p.status != Status.APPROVED:
        raise ConflictError(f'only an approved payment is paid; this payment is {p.status}')
    require_approval(company_id, p)
    with transaction.atomic():
        p = _payment(company_id, id_, lock=True)
        if p.status != Status.APPROVED:
            raise ConflictError(f'only an approved payment is paid; this payment is {p.status}')
        if user.id in preparers(str(p.company_id), str(p.pk)):
            raise ForbiddenError('a different person must record the payment: you prepared it')
        _this(p).update(status=Status.PAID, payment_method=b['method'],
                                                         payment_ref=b.get('reference'), paid_on=b['paidOn'], paid_by_id=user.id,
                                                         paid_at=Now(), updated_at=Now())
        audit('pay', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk), after=b | {'net': str(p.net)})
    return payment_detail(user, str(p.pk))


# ---------------------------------------------------------------- pages

def _contractor_card(c: dict | None) -> dict | None:
    if not c:
        return None
    from hajiri.workforce.catalog import licence_state
    return {'id': str(c['id']), 'code': c['code'], 'name': c['name'], 'kind': c['kind'], 'pan': c['pan'],
            'vatRegistered': c['vat_registered'], 'vatNo': c['vat_no'], 'tdsCategory': c['tds_category'],
            'status': c['status'], 'bankName': c['bank_name'], 'bankBranch': c['bank_branch'],
            'bankAccountName': c['bank_account_name'], 'bankAccountLast4': c['bank_account_last4'],
            'licenceState': licence_state(c) if c['kind'] == Contractor.Kind.LABOUR_SUPPLIER else None}


def _names(company_id: str, ids) -> dict[str, str]:
    from hajiri.db.models import AppUser
    return {str(i): n for i, n in AppUser.objects.for_company(company_id).filter(pk__in=[i for i in ids if i]).values_list('id', 'name')}


def payment_detail(user: AuthUser, id_: str) -> dict:
    """GET /contractors/payments/:id: the payment, its lines, its warnings, its approval and what this user may do."""
    from hajiri.workflow.service import can_act, instance_in, timeline
    company_id = worker(user)
    p = _payment(company_id, id_)
    contractor = _contractor(company_id, p.contractor_id)
    makers = preparers(str(p.company_id), str(p.pk))
    names = _names(company_id, [p.created_by_id, p.submitted_by_id, p.decided_by_id, p.paid_by_id])
    inst = instance_in(company_id, p.workflow_instance_id) if p.workflow_instance_id else None
    corrections = list(ContractorPayment.objects.for_company(company_id).filter(corrects_id=p.pk)
                       .values('id', 'status', 'net'))
    out = {
        'id': str(p.pk), 'status': p.status, 'source': p.source, 'payeeKind': p.payee_kind,
        'contractor': _contractor_card(contractor), 'from': str(p.period_from), 'to': str(p.period_to),
        'invoiceNo': p.invoice_no, 'invoiceDate': _s(p.invoice_date), 'invoiceFileId': _s(p.invoice_file_id),
        'description': p.description, 'gross': _s(p.gross), 'serviceCharge': _s(p.service_charge), 'vat': _s(p.vat),
        'tds': _s(p.tds), 'net': _s(p.net), 'tdsCategory': p.tds_category, 'tax': p.tax,
        'correctsId': _s(p.corrects_id), 'corrections': [{'id': str(c['id']), 'status': c['status'], 'net': _s(c['net'])}
                                                        for c in corrections],
        'createdBy': names.get(_s(p.created_by_id)), 'createdAt': p.created_at, 'submittedBy': names.get(_s(p.submitted_by_id)),
        'submittedAt': p.submitted_at, 'decidedBy': names.get(_s(p.decided_by_id)), 'decidedAt': p.decided_at,
        'decisionNote': p.decision_note, 'paymentMethod': p.payment_method, 'paymentRef': p.payment_ref,
        'paidOn': _s(p.paid_on), 'paidBy': names.get(_s(p.paid_by_id)), 'paidAt': p.paid_at,
        'lines': [_line_out(r) for r in _lines(p)],
        'issues': issues(company_id, p, contractor) if p.status == Status.DRAFT else [],
        'approval': ([{'step': a['step'], 'decision': a['decision'], 'reason': a['reason'], 'actedAt': a['acted_at'],
                       'actor': a['actor_name'], 'override': a['override']} for a in timeline(inst)] if inst else []),
        'approvalCheck': approval_check(p) if p.status in (Status.APPROVED, Status.PAID) else None,
        'youPrepared': user.id in makers,
    }
    out['can'] = {
        'edit': p.status == Status.DRAFT, 'submit': p.status == Status.DRAFT,
        'decide': bool(inst) and p.status == Status.PENDING and can_act(user, inst) and user.id not in makers,
        'withdraw': p.status == Status.PENDING and user.id in makers,
        'cancel': p.status in (Status.DRAFT, Status.APPROVED),
        'pay': p.status == Status.APPROVED and user.id not in makers,
        'correct': p.status in (Status.APPROVED, Status.PAID) and not p.corrects_id,
    }
    return out


LIST_FIELDS = ('id', 'status', 'source', 'payee_kind', 'contractor_id', 'period_from', 'period_to', 'invoice_no', 'gross',
               'vat', 'tds', 'net', 'submitted_at', 'paid_on', 'created_at', 'corrects_id')


def list_payments(user: AuthUser, query: dict) -> list[dict]:
    """GET /contractors/payments?status=&contractorId=&q=: newest first (at most 500)."""
    company_id = worker(user)
    f = plain(validate(PaymentsQueryIn, query))
    qs = ContractorPayment.objects.for_company(company_id)
    if f.get('status'):
        qs = qs.filter(status=f['status'])
    if f.get('contractorId'):
        qs = qs.filter(contractor_id=f['contractorId'])
    if (f.get('q') or '').strip():
        t = f['q'].strip()
        qs = qs.filter(Q(invoice_no__icontains=t) | Q(contractor__name__icontains=t) | Q(contractor__code__icontains=t))
    rows = qs.order_by('-created_at', '-id').values(*LIST_FIELDS, c_code=F('contractor__code'), c_name=F('contractor__name'),
                                                    c_kind=F('contractor__kind'))[:500]
    return [{'id': str(r['id']), 'status': r['status'], 'source': r['source'], 'payeeKind': r['payee_kind'],
             'contractor': ({'id': str(r['contractor_id']), 'code': r['c_code'], 'name': r['c_name'], 'kind': r['c_kind']}
                            if r['contractor_id'] else None),
             'from': str(r['period_from']), 'to': str(r['period_to']), 'invoiceNo': r['invoice_no'], 'gross': _s(r['gross']),
             'vat': _s(r['vat']), 'tds': _s(r['tds']), 'net': _s(r['net']), 'submittedAt': r['submitted_at'],
             'paidOn': _s(r['paid_on']), 'createdAt': r['created_at'], 'correctsId': _s(r['corrects_id'])} for r in rows]


def summary(user: AuthUser) -> dict:
    """GET /contractors/summary: the overview's figures. 'This month' is the current Nepali month."""
    company_id = worker(user)
    today = npt_today()
    bs = ad_to_bs(today)
    month = bs_month_bounds(bs.year, bs.month)
    qs = ContractorPayment.objects.for_company(company_id)

    def total(**kw) -> dict:
        r = qs.filter(**kw).aggregate(n=Count('id'), t=Coalesce(Sum('net'), Value(Decimal(0))))
        return {'count': r['n'], 'amount': str(q2(r['t']))}

    return {
        'drafts': total(status=Status.DRAFT), 'pending': total(status=Status.PENDING),
        'toPay': total(status=Status.APPROVED),
        'paidThisMonth': total(status=Status.PAID, paid_on__gte=str(month['startAd']), paid_on__lte=str(month['endAd'])),
        'tdsThisMonth': str(q2(qs.filter(status=Status.PAID, paid_on__gte=str(month['startAd']), paid_on__lte=str(month['endAd']))
                                .aggregate(t=Coalesce(Sum('tds'), Value(Decimal(0))))['t'])),
        'month': {'bsYear': bs.year, 'bsMonth': bs.month, 'from': str(month['startAd']), 'to': str(month['endAd'])},
    }


BANK_COLUMNS = [{'key': k, 'header': h} for k, h in (
    ('code', 'Contractor code'), ('name', 'Contractor'), ('pan', 'PAN'), ('bank', 'Bank'), ('branch', 'Branch'),
    ('accountName', 'Account name'), ('account', 'Account number'), ('amount', 'Amount (NPR)'), ('invoiceNo', 'Bill number'),
    ('period', 'Period'), ('paymentId', 'Payment id'))]


def bank_list(user: AuthUser) -> dict:
    """GET /contractors/payments/bank-list.csv: approved payments not paid yet, with the contractor's bank details, for
    the bank transfer. The account numbers are decrypted, so the export is audited."""
    company_id = worker(user)
    rows = list(ContractorPayment.objects.for_company(company_id).filter(status=Status.APPROVED, net__gt=0)
                .order_by('contractor__code', 'period_from')
                .values('id', 'contractor_id', 'net', 'invoice_no', 'period_from', 'period_to', code=F('contractor__code'),
                        name=F('contractor__name'), pan=F('contractor__pan'), bank=F('contractor__bank_name'),
                        branch=F('contractor__bank_branch'), account_name=F('contractor__bank_account_name')))
    accounts = bank_accounts(company_id, {r['contractor_id'] for r in rows if r['contractor_id']})
    audit('export_bank_list', OBJECT_TYPE, actor_id=user.id, after={'payments': len(rows)})
    return {'filename': f'contractor-payments-{npt_today()}', 'columns': BANK_COLUMNS, 'rows': [
        {'code': r['code'], 'name': r['name'], 'pan': r['pan'], 'bank': r['bank'], 'branch': r['branch'],
         'accountName': r['account_name'], 'account': accounts.get(str(r['contractor_id'])), 'amount': str(q2(r['net'])),
         'invoiceNo': r['invoice_no'], 'period': f"{r['period_from']} to {r['period_to']}", 'paymentId': str(r['id'])}
        for r in rows]}


def invoice_file(user: AuthUser, id_: str) -> dict:
    """GET /contractors/payments/:id/invoice: the attached copy of the bill (viewing it is audited)."""
    company_id = worker(user)
    p = _payment(company_id, id_)
    if not p.invoice_file_id:
        raise NotFoundError('no bill is attached')
    audit('view_invoice', OBJECT_TYPE, actor_id=user.id, row_id=str(p.pk))
    return read_file(company_id, str(p.invoice_file_id))


def tds_categories(user: AuthUser, on: str | None) -> list[dict]:
    worker(user)
    return tax.tds_categories(on or str(npt_today()))


# ---------------------------------------------------------------- the approval inbox

def summarise(inst: dict) -> dict:
    """The approval card: who is paid, for what period, the figures, how many lines and who prepared it."""
    p = (ContractorPayment.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .annotate(n_lines=Count('lines'))
         .values('id', 'period_from', 'period_to', 'invoice_no', 'gross', 'service_charge', 'vat', 'tds', 'net', 'n_lines',
                 c_name=F('contractor__name'), c_kind=F('contractor__kind'), maker=F('submitted_by__name')).first())
    if not p:
        return {}
    return {'paymentId': str(p['id']), 'contractor': p['c_name'], 'kind': p['c_kind'], 'from': str(p['period_from']),
            'to': str(p['period_to']), 'invoiceNo': p['invoice_no'], 'gross': _s(p['gross']),
            'serviceCharge': _s(p['service_charge']), 'vat': _s(p['vat']), 'tds': _s(p['tds']), 'amount': _s(p['net']),
            'lines': p['n_lines'], 'preparedBy': p['maker']}


def makers(inst: dict) -> set[str]:
    return preparers(str(inst['company_id']), str(inst['object_id']))


def register() -> None:
    """Wire the decision handler, the inbox card and who made it (called from ContractorsConfig.ready). The approval has
    no subject employee, so only HR, its approvers and those who acted see it; its preparers never decide it."""
    from hajiri.workflow.service import register_handler, register_makers, register_summariser
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_makers(OBJECT_TYPE, makers)


register()
