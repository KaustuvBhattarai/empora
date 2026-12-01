"""
Expense claim bank batches (docs/rigo-parity/07-payroll-processing.md PP-26; Rigo's Fund Transfer History, category
Expense claim).

Approved expense claims wait to be paid (expense_payout, pending) until a pay run claims them or HR pays them outside
payroll. HR can instead pay them by bank: a bank file of one bank lists each person whose approved claims wait (one
row per person, the total of their claims, with the full account number, like the salary Bank Pay sheet), and making
it pays those claims outside payroll (payout status cash, "paid outside payroll", with the batch kept on the payout),
so no pay run pays them again. The file is stored encrypted like a salary bank file and appears in the bank transfer
history as an Expense claim batch, where HR records the bank's answer.

Left out of a batch:
- claims a pay run being prepared already holds (that run pays them);
- people with no bank account on file (paid by cash: "Paid outside payroll" on the claim);
- the HR user's own claims (another HR user pays them, as with paying one claim outside payroll).

API: GET /payroll/expense-transfer (what waits, by bank; accounts masked); POST /payroll/expense-bank-files {bank}.
"""
from __future__ import annotations

import hashlib

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now

from engines.bs_calendar import ad_to_bs

from empora.core.audit import audit
from empora.core.auth import AuthUser, is_self
from empora.core.clock import npt_today
from empora.core.crypto import field_cipher
from empora.core.errors import ConflictError
from empora.core.validation import plain, validate
from empora.db.models import BankFile, ExpenseClaim, ExpensePayout

from .serializers import BankFileIn
from .transfer import BANK_COLUMNS, _csv, _require, _sheet, _total, bank_file_aad_of

Payout = ExpensePayout.Status


def _waiting(company_id: str):
    """Approved expense claims' reimbursements waiting to be paid that no pay run holds."""
    return ExpensePayout.objects.for_company(company_id).filter(
        status=Payout.PENDING, payroll_run__isnull=True, source_type=ExpensePayout.SourceType.EXPENSE_CLAIM,
        component_code=ExpensePayout.ComponentCode.EXP_REIMB)


def _rows(user: AuthUser, payouts: list[dict], *, reveal: bool) -> tuple[list[dict], int]:
    """One row per person: {'employeeId', 'empCode', 'name', 'bank', 'account', 'last4', 'amount', 'mode', 'claims',
    'payoutIds'}, mode 'bank' or 'cash'; and how many of the user's own claims were left out."""
    c = field_cipher()
    people: dict[str, dict] = {}
    own = 0
    for p in payouts:
        eid = str(p['employee_id'])
        if is_self(user, eid):
            own += 1
            continue
        r = people.get(eid)
        if r is None:
            mode = 'bank' if p['account_enc'] is not None else 'cash'
            r = people[eid] = {
                'employeeId': eid, 'empCode': p['emp_code'], 'name': p['name_en'], 'bank': (p['bank_code'] or '').strip(),
                'account': c.decrypt(bytes(p['account_enc']), f'employee:{eid}:bank') if mode == 'bank' and reveal else '',
                'last4': p['last4'] or '', 'amount': '0.00', 'mode': mode, 'claims': 0, 'payoutIds': []}
        r['amount'] = _total([r, {'amount': str(p['amount'])}])
        r['claims'] += 1
        r['payoutIds'].append(p['id'])
    return sorted(people.values(), key=lambda r: r['empCode'] or ''), own


VALUES = ('id', 'employee_id', 'amount', 'source_id')


def _payouts(qs) -> list[dict]:
    return list(qs.order_by('employee__emp_code', 'created_at', 'id').values(
        *VALUES, emp_code=F('employee__emp_code'), name_en=F('employee__name_en'), bank_code=F('employee__bank_code'),
        last4=F('employee__bank_account_last4'), account_enc=F('employee__bank_account_enc')))


def expense_transfer(user: AuthUser, query: dict) -> dict:
    """GET /payroll/expense-transfer: the approved claims waiting to be paid, by bank (accounts masked), with the
    cash total (no bank account on file) and how many of the viewer's own claims are left for another HR user."""
    company_id = _require(user)
    rows, own = _rows(user, _payouts(_waiting(company_id)), reveal=False)
    bank = [r for r in rows if r['mode'] == 'bank']
    cash = [r for r in rows if r['mode'] == 'cash']
    banks = sorted({r['bank'] for r in bank}, key=str.lower)
    audit('view', 'expense_transfer', actor_id=user.id, row_id=company_id, after={'rows': len(rows)})
    return {
        'columns': [*BANK_COLUMNS[:-1], {'key': 'claims', 'header': 'Claims'}, BANK_COLUMNS[-1]],
        'rows': [{**row, 'claims': r['claims']} for r, row in zip(bank, _sheet(bank, 'bank', reveal=False), strict=True)],
        'banks': [{'bank': b, 'count': len(v), 'amount': _total(v)} for b in banks for v in [[r for r in bank if r['bank'] == b]]],
        'cash': {'count': len(cash), 'amount': _total(cash)}, 'own': own, 'total': _total(bank),
    }


def create_expense_bank_file(user: AuthUser, body: dict) -> dict:
    """POST /payroll/expense-bank-files {bank}: the bank file of one bank for every approved claim waiting to be paid
    to its account holders, stored, and those claims paid outside payroll by it."""
    company_id = _require(user)
    b = plain(validate(BankFileIn, body or {}))
    with transaction.atomic():
        # The payouts are locked first, so a pay run computing now cannot claim them as well (claim_payouts locks too).
        locked = list(_waiting(company_id).select_for_update(of=('self',)).values_list('id', flat=True))
        picked = [r for r in _rows(user, _payouts(ExpensePayout.objects.for_company(company_id).filter(pk__in=locked)), reveal=True)[0]
                  if r['mode'] == 'bank' and r['bank'].lower() == b['bank'].lower()]
        if not picked:
            raise ConflictError(f"no approved expense claim waits to be paid through {b['bank']}")
        bank = picked[0]['bank']
        text = _csv(BANK_COLUMNS, _sheet(picked, 'bank', reveal=True))
        checksum = hashlib.sha256(text.encode('utf-8')).hexdigest()
        today = ad_to_bs(npt_today())
        part = ''.join(ch if ch.isalnum() else '-' for ch in bank).strip('-').lower()
        f = BankFile.objects.create(
            run_id=None, company_id=company_id, bank_code=bank, format='csv',
            filename=f'expense-transfer-{today.year}-{today.month:02d}-{today.day:02d}-{part}.csv', content=None,
            content_enc=field_cipher().encrypt(text, bank_file_aad_of(None, company_id, checksum)), checksum=checksum,
            created_by_id=user.id, category='expense', rows=len(picked), amount=_total(picked))
        f.refresh_from_db()
        ids = [i for r in picked for i in r['payoutIds']]
        paid = ExpensePayout.objects.for_company(company_id).filter(pk__in=ids)
        claim_ids = [str(c) for c in paid.values_list('source_id', flat=True)]
        paid.update(status=Payout.CASH, paid_amount=F('amount'), paid_at=Now(), bank_file_id=f.pk)
        from empora.expenses.payroll import mark_sources_paid
        mark_sources_paid([{'source_type': ExpensePayout.SourceType.EXPENSE_CLAIM, 'source_id': c} for c in claim_ids])
        note = f'Paid outside payroll by bank transfer ({f.filename})'
        for c in ExpenseClaim.objects.for_company(company_id).filter(pk__in=claim_ids).values('id', 'decision_note'):
            ExpenseClaim.objects.for_company(company_id).filter(pk=c['id']).update(
                payment_method=ExpenseClaim.PaymentMethod.CASH, updated_at=Now(),
                decision_note=f"{c['decision_note']} · {note}" if c['decision_note'] is not None else note)
            audit('pay_outside_payroll', 'expense_claim', actor_id=user.id, row_id=str(c['id']), after={'bankFileId': str(f.pk)})
        audit('export', 'bank_file', actor_id=user.id, row_id=str(f.pk),
              after={'category': 'expense', 'bank': bank, 'rows': len(picked), 'claims': len(claim_ids), 'checksum': checksum})
    return {'id': str(f.pk), 'bank': bank, 'filename': f.filename, 'checksum': checksum, 'rows': len(picked),
            'claims': len(claim_ids), 'amount': _total(picked), 'createdAt': f.created_at.isoformat() if f.created_at else None}


__all__ = ['create_expense_bank_file', 'expense_transfer']
