"""
Bank transfer history (docs/rigo-parity/07-payroll-processing.md PP-26; Rigo's Fund Transfer History).

Every stored bank file is a transfer batch: the Bank Pay sheet of one bank for a locked run
(transfer.create_bank_file, Monthly salary) or for approved expense claims (expense_transfer, Expense claim). The history lists them with Rigo's fields: Category (Monthly salary or Expense claim), Type (Single for one
person, Batch for more), the run, bank, rows and amount, who made it and when, and the status (Processing, Success,
Failed or Partial Transfer). No bank is connected yet (PR-24), so HR records the bank's answer by hand, with a note;
each change is in the audit log.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.db.models import F
from django.utils import timezone

from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.bsdate import bs_month_name
from empora.core.clock import NPT
from empora.core.errors import ConflictError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import BankFile

from .pay_lines import _require

CATEGORY = {'salary': 'Monthly salary', 'expense': 'Expense claim'}
STATUS = {'processing': 'Processing', 'success': 'Success', 'failed': 'Failed', 'partial': 'Partial Transfer'}
RUN_TYPE = {'regular': 'Monthly salary', 'final_settlement': 'Final settlement', 'bonus': 'Bonus', 'off_cycle': 'Off-cycle',
            'supplementary': 'Supplementary'}


def _row(f: dict) -> dict:
    run = (f"{RUN_TYPE.get(f['run_type'], f['run_type'])}, {bs_month_name(f['bs_year'], f['bs_month'])}"
           if f.get('bs_year') else 'Outside payroll' if f['category'] == 'expense' else '')
    return {'id': str(f['id']), 'category': f['category'], 'categoryLabel': CATEGORY[f['category']],
            'type': '' if f['rows'] is None else ('Single' if f['rows'] == 1 else 'Batch'),
            'runId': str(f['run_id']) if f['run_id'] else None, 'run': run, 'bank': f['bank_code'], 'filename': f['filename'],
            'rows': f['rows'], 'amount': to_fixed(D(f['amount']), 2) if f['amount'] is not None else None,
            'status': f['status'], 'statusLabel': STATUS[f['status']], 'statusNote': f['status_note'] or '',
            'statusBy': f['status_by_name'], 'statusAt': f['status_at'].isoformat() if f['status_at'] else None,
            'createdBy': f['created_by_name'], 'createdAt': f['created_at'].isoformat() if f['created_at'] else None}


FIELDS = ('id', 'category', 'run_id', 'bank_code', 'filename', 'rows', 'amount', 'status', 'status_note', 'status_at', 'created_at')


def transfer_history(user, query: dict) -> dict:
    """GET /payroll/bank-files?category=&from=&to=&status=: the batches made from `from` to `to` (Nepal dates), newest
    first."""
    from .serializers import BankHistoryQueryIn
    company_id = _require(user)
    qy = plain(validate(BankHistoryQueryIn, query))
    files = BankFile.objects.for_company(company_id)
    if qy.get('category'):
        files = files.filter(category=qy['category'])
    if qy.get('status'):
        files = files.filter(status=qy['status'])
    if qy.get('from'):
        files = files.filter(created_at__gte=datetime.combine(date.fromisoformat(str(qy['from'])), time.min, NPT))
    if qy.get('to'):
        files = files.filter(created_at__lt=datetime.combine(date.fromisoformat(str(qy['to'])) + timedelta(days=1), time.min, NPT))
    rows = [_row(f) for f in files.order_by('-created_at').values(
        *FIELDS, run_type=F('run__run_type'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'),
        created_by_name=F('created_by__name'), status_by_name=F('status_by__name'))[:500]]
    return {'files': rows, 'categories': [{'value': k, 'label': v} for k, v in CATEGORY.items()],
            'statuses': [{'value': k, 'label': v} for k, v in STATUS.items()]}


def set_transfer_status(user, file_id: str, body: dict) -> dict:
    """PATCH /payroll/bank-files/<id> {status, note}: the bank's answer to a batch. A failed or partial transfer needs
    a note saying what happened."""
    from .serializers import BankStatusIn
    company_id = _require(user)
    b = plain(validate(BankStatusIn, body or {}))
    found = BankFile.objects.for_company(company_id).filter(pk=parse_uuid(file_id))
    cur = found.values('id', 'status', 'status_note').first()
    if not cur:
        raise NotFoundError('bank file not found')
    if cur['status'] == b['status'] and (cur['status_note'] or '') == (b.get('note') or ''):
        raise ConflictError(f"the batch is already {STATUS[b['status']]}")
    found.update(status=b['status'], status_note=b.get('note') or None, status_by_id=user.id, status_at=timezone.now())
    audit('update', 'bank_file', actor_id=user.id, row_id=str(cur['id']),
          before={'status': cur['status'], 'note': cur['status_note']}, after={'status': b['status'], 'note': b.get('note')})
    f = found.values(*FIELDS, run_type=F('run__run_type'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'),
                     created_by_name=F('created_by__name'), status_by_name=F('status_by__name')).first()
    return {'file': _row(f)}


__all__ = ['set_transfer_status', 'transfer_history']
