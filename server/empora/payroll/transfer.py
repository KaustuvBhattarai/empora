"""
Salary Transfer Sheet (Rigo's Monthly Pay Report; docs/rigo-parity/09-payroll-reports.md PR-4): who is paid what,
by bank and by cash, for one locked pay run, and the bank files made from it.

As at Rigo for HKU:
- Bank Pay lists SN, Name, EID, Bank, Account Number and Amount (the net pay) with a Grand Total, every bank at once
  or one bank at a time; Cash Pay lists SN, Name, EID and Amount.
- People whose net pay is zero are left out.
Empora adds: held pay (payroll_hold) is left out of both and listed on its own, so bank + cash + held = the run's net
pay; on screen an account shows only its last four digits, the file has it in full.

Pay mode: until the employee record has a payment mode (PS-13), someone with a bank account on file is paid by bank
and anyone without one by cash. When PS-13 adds `employee.pay_mode`, `_mode` reads it.

A bank file is the Bank Pay sheet of one bank, made once and stored (bank_file, encrypted: it holds full account
numbers), so it can be downloaded again byte for byte and its checksum compared with what was uploaded to the bank.
Making the same file again returns the stored one. Every sheet download and every bank file is audited.
"""
from __future__ import annotations

import hashlib
from decimal import localcontext

from django.db import transaction
from django.db.models import Exists, F, OuterRef

from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.crypto import field_cipher
from empora.core.errors import ConflictError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import BankFile, Employee, PayrollHold, PayrollRun, Payslip

from .report_scope import month_label, scoped
from .salary_sheet import csv_text
from .serializers import BankFileIn, TransferQueryIn

BANK_COLUMNS = [{'key': 'sn', 'header': 'SN'}, {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'EID'},
                {'key': 'bank', 'header': 'Bank'}, {'key': 'account', 'header': 'Account Number'}, {'key': 'amount', 'header': 'Amount'}]
CASH_COLUMNS = [{'key': 'sn', 'header': 'SN'}, {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'EID'},
                {'key': 'amount', 'header': 'Amount'}]
HELD_COLUMNS = [*CASH_COLUMNS, {'key': 'reason', 'header': 'Reason held'}]
RUN_TYPE = {'regular': 'regular', 'supplementary': 'supplementary', 'arrears': 'arrears', 'off_cycle': 'off-cycle',
            'final_settlement': 'settlement', 'bonus': 'bonus'}


def bank_file_aad(run_id: str, checksum: str) -> str:
    return f'bank_file:{run_id}:{checksum}'


def bank_file_aad_of(run_id, company_id, checksum: str) -> str:
    """The AAD of a stored bank file: its run's for a salary batch, its company's for an expense batch (PP-26)."""
    return bank_file_aad(str(run_id), checksum) if run_id else f'bank_file:expense:{company_id}:{checksum}'


def _require(user: AuthUser) -> str:
    """The payroll roles (hr, payroll_admin) pay salaries, so they see the account numbers the sheet carries."""
    from .compliance import _require_hr
    _require_hr(user)
    return company_id_of(user)


def _locked_run(company_id: str, run_id: str) -> dict:
    run = (PayrollRun.objects.for_company(company_id).filter(pk=parse_uuid(run_id))
           .values('id', 'run_type', 'status', 'locked_at', bs_year=F('period__bs_year'), bs_month=F('period__bs_month'),
                   end_ad=F('period__end_ad')).first())
    if not run:
        raise NotFoundError('payroll run not found')
    if not run['locked_at']:
        raise ConflictError('lock the run first: the transfer sheet lists what a locked run pays')
    return run


def _mode(row: dict) -> str:
    if row['held']:
        return 'held'
    return 'bank' if row['account_enc'] is not None else 'cash'


def transfer_rows(company_id: str, run: dict, qy: dict | None = None) -> list[dict]:
    """Every payslip of the run with net pay above zero: {'employeeId', 'empCode', 'name', 'bank', 'account',
    'last4', 'amount', 'mode', 'reason'}, account numbers decrypted (the caller audits what it shows or exports)."""
    hold = PayrollHold.objects.for_company(company_id).filter(run_id=OuterRef('run_id'), employee_id=OuterRef('employee_id')).exclude(
        status=PayrollHold.Status.CANCELLED)
    slips = Payslip.objects.for_company(company_id).filter(run_id=run['id'], net__gt=0)
    if qy:
        slips = scoped(company_id, slips, {k: v for k, v in qy.items() if k != 'bank'}, to_ad=run['end_ad'])
    rows = list(slips.annotate(held=Exists(hold)).order_by('employee__emp_code').values(
        'employee_id', 'net', 'held', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
        bank_code=F('employee__bank_code'), last4=F('employee__bank_account_last4'), account_enc=F('employee__bank_account_enc')))
    reasons = dict(PayrollHold.objects.for_company(company_id).filter(run_id=run['id']).exclude(status=PayrollHold.Status.CANCELLED)
                   .values_list('employee_id', 'reason'))
    c = field_cipher()
    out = []
    for r in rows:
        eid = str(r['employee_id'])
        mode = _mode(r)
        out.append({'employeeId': eid, 'empCode': r['emp_code'], 'name': r['name_en'], 'bank': (r['bank_code'] or '').strip(),
                    'account': c.decrypt(bytes(r['account_enc']), f'employee:{eid}:bank') if mode == 'bank' else '',
                    'last4': r['last4'] or '', 'amount': to_fixed(D(r['net']), 2), 'mode': mode,
                    'reason': reasons.get(r['employee_id'], '') if mode == 'held' else ''})
    return out


def _sheet(rows: list[dict], mode: str, *, reveal: bool) -> list[dict]:
    out = []
    for i, r in enumerate(rows):
        row = {'sn': i + 1, 'employeeId': r['employeeId'], 'name': r['name'], 'empCode': r['empCode'], 'amount': r['amount']}
        if mode == 'bank':
            row['bank'] = r['bank']
            row['account'] = r['account'] if reveal else (f"****{r['last4']}" if r['last4'] else '')
        if mode == 'held':
            row['reason'] = r['reason']
        out.append(row)
    return out


def _total(rows: list[dict]) -> str:
    with localcontext(ENGINE_CONTEXT):
        t = D(0)
        for r in rows:
            t = t + D(r['amount'])
        return to_fixed(t, 2)


def _csv(columns: list[dict], rows: list[dict]) -> str:
    """The sheet as Rigo downloads it: a header row, one row per person and the Grand Total row."""
    keys = [c['key'] for c in columns]
    body = [[str(r.get(k, '')) for k in keys] for r in rows]
    foot = ['' for _ in keys]
    foot[1] = 'Grand Total'
    foot[-1] = _total(rows)
    return csv_text([[c['header'] for c in columns], *body, foot], bom=True)


def _filename(run: dict, mode: str, bank: str | None) -> str:
    part = f"-{''.join(ch if ch.isalnum() else '-' for ch in bank).strip('-').lower()}" if bank else ''
    return f"salary-transfer-{run['bs_year']}-{run['bs_month']:02d}-{RUN_TYPE.get(run['run_type'], 'run')}-{mode}{part}.csv"


def transfer_sheet(user: AuthUser, run_id: str, query: dict) -> dict:
    """GET /payroll/runs/<id>/transfer?mode=bank|cash|held&bank=: one sheet, with the totals of every mode."""
    company_id = _require(user)
    qy = plain(validate(TransferQueryIn, query))
    run = _locked_run(company_id, run_id)
    everyone = transfer_rows(company_id, run, qy)
    banks = sorted({r['bank'] for r in everyone if r['mode'] == 'bank'}, key=str.lower)
    mode, bank = qy['mode'], qy.get('bank')
    picked = [r for r in everyone if r['mode'] == mode and (mode != 'bank' or not bank or r['bank'].lower() == bank.lower())]
    csv = qy['format'] == 'csv'
    columns = BANK_COLUMNS if mode == 'bank' else CASH_COLUMNS if mode == 'cash' else HELD_COLUMNS
    rows = _sheet(picked, mode, reveal=csv)
    by_mode = {m: [r for r in everyone if r['mode'] == m] for m in ('bank', 'cash', 'held')}
    totals = {m: {'count': len(v), 'amount': _total(v)} for m, v in by_mode.items()}
    by_bank = [{'bank': b, 'count': len(v), 'amount': _total(v)}
               for b in banks for v in [[r for r in by_mode['bank'] if r['bank'] == b]]]
    audit('export' if csv else 'view', 'salary_transfer', actor_id=user.id, row_id=str(run['id']),
          after={'mode': mode, 'bank': bank, 'rows': len(rows), 'format': qy['format']})
    out = {'format': qy['format'], 'filename': _filename(run, mode, bank if mode == 'bank' else None), 'columns': columns,
           'rows': rows, 'grandTotal': _total(rows), 'totals': {**totals, 'net': _total(everyone)}, 'banks': by_bank,
           'run': {'id': str(run['id']), 'type': run['run_type'], 'status': run['status'], 'bsYear': run['bs_year'],
                   'bsMonth': run['bs_month'], 'label': month_label(run['bs_year'], run['bs_month'])}}
    if csv:
        out['csv'] = _csv(columns, rows)
    return out


def _file_row(f: dict) -> dict:
    return {'id': str(f['id']), 'bank': f['bank_code'], 'format': f['format'], 'filename': f['filename'], 'checksum': f['checksum'],
            'createdAt': f['created_at'].isoformat() if f['created_at'] else None, 'createdBy': f.get('created_by_name')}


def list_bank_files(user: AuthUser, run_id: str) -> dict:
    company_id = _require(user)
    run = _locked_run(company_id, run_id)
    files = (BankFile.objects.for_company(company_id).filter(run_id=run['id']).order_by('-created_at')
             .values('id', 'bank_code', 'format', 'filename', 'checksum', 'created_at', created_by_name=F('created_by__name')))
    return {'files': [_file_row(f) for f in files]}


def create_bank_file(user: AuthUser, run_id: str, body: dict) -> tuple[dict, bool]:
    """POST /payroll/runs/<id>/bank-files {bank}: the Bank Pay sheet of one bank for the whole run, stored. The same
    content made again returns the file already stored (created False)."""
    company_id = _require(user)
    b = validate(BankFileIn, body or {})
    run = _locked_run(company_id, run_id)
    picked = [r for r in transfer_rows(company_id, run) if r['mode'] == 'bank' and r['bank'].lower() == b['bank'].lower()]
    if not picked:
        raise ConflictError(f"nobody in this run is paid through {b['bank']}")
    bank = picked[0]['bank']
    text = _csv(BANK_COLUMNS, _sheet(picked, 'bank', reveal=True))
    checksum = hashlib.sha256(text.encode('utf-8')).hexdigest()
    with transaction.atomic():
        existing = (BankFile.objects.for_company(company_id).select_for_update()
                    .filter(run_id=run['id'], bank_code=bank, checksum=checksum).first())
        if existing:
            created = False
            f = existing
        else:
            created = True
            f = BankFile.objects.create(run_id=run['id'], bank_code=bank, format='csv', filename=_filename(run, 'bank', bank),
                                        content=None, content_enc=field_cipher().encrypt(text, bank_file_aad(str(run['id']), checksum)),
                                        checksum=checksum, created_by_id=user.id, category='salary', rows=len(picked),
                                        amount=_total(picked))
            f.refresh_from_db()
        audit('export', 'bank_file', actor_id=user.id, row_id=str(f.pk),
              after={'runId': str(run['id']), 'bank': bank, 'rows': len(picked), 'checksum': checksum, 'new': created})
    return {**_file_row({'id': f.pk, 'bank_code': f.bank_code, 'format': f.format, 'filename': f.filename, 'checksum': f.checksum,
                         'created_at': f.created_at}), 'rows': len(picked), 'amount': _total(picked)}, created


def bank_file_download(user: AuthUser, file_id: str) -> tuple[str, str]:
    company_id = _require(user)
    f = (BankFile.objects.for_company(company_id).filter(pk=parse_uuid(file_id))
         .values('id', 'run_id', 'company_id', 'bank_code', 'filename', 'content', 'content_enc', 'checksum').first())
    if not f:
        raise NotFoundError('bank file not found')
    text = (field_cipher().decrypt(bytes(f['content_enc']), bank_file_aad_of(f['run_id'], f['company_id'], f['checksum']))
            if f['content_enc'] is not None else (f['content'] or ''))
    audit('download', 'bank_file', actor_id=user.id, row_id=str(f['id']),
          after={'runId': str(f['run_id']) if f['run_id'] else None, 'bank': f['bank_code']})
    return f['filename'], text


__all__ = ['transfer_sheet', 'transfer_rows', 'list_bank_files', 'create_bank_file', 'bank_file_download', 'bank_file_aad',
           'bank_file_aad_of']
_ = Employee  # the employee fields this module reads: bank_code, bank_account_enc, bank_account_last4
