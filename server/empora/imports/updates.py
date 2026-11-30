"""
Imports that change people already in Empora (docs/rigo-parity EV-2): Rigo's "Employee Account & Codes" (PAN, payment
mode, bank, PF, SSF and CIT numbers) and "Selective Data Import" (HR picks a category and its fields; "Fixed Income"
is the pay import with the chosen heads, empora.imports.pay).

- Rows are found by employee code (Rigo's employee ID). Existing people are updated, never skipped.
- A blank cell keeps what is on file; only what changes is written, through the same path as an HR edit
  (employees.service.apply_employee_patch): field history (source "import", masked for PAN and bank account), an audit
  entry, and the notice to the employee when their bank details change. PAN and bank account stay encrypted.
- Account & codes follows Rigo's rules: PAN, payment mode, bank name and account are required (the bank ones unless
  the payment mode is Cash), from the row or already on file.
- With maker-checker on, a second HR user applies the job, as for single edits of bank and ID details.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from empora.core.auth import AuthUser, company_id_of
from empora.core.blind_index import pan_index_candidates
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, HttpError, ValidationError
from empora.core.validation import validate
from empora.db.models import Employee

from .base import Checked, Kind, employees_by_code, instructions
from .basic import CIVIL, GENDER, PAN_RE, PAY_MODE, REGIME, TAX_PAID_AS, tax_status_of
from .sheets import CellError, Col, choice, code_text, parse_bool, parse_date, parse_money
from .xlsx import Sheet

RESIDENT = choice({'resident': True, 'yes': True, 'non resident': False, 'non-resident': False, 'nonresident': False, 'no': False},
                  'Resident or Non-resident')
REMOTE = choice({'a': 'A', 'b': 'B', 'c': 'C', 'd': 'D', 'no': None, 'none': None}, 'A, B, C, D or No')

CODE_COL = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code', 'id'), 'code', required=True,
               note="The employee code (Rigo's employee ID) of someone already in Empora", width=12)
NAME_COL = Col('name', 'Name', ('employee name', 'name en', 'full name'), info=True, width=28)


@dataclass(frozen=True)
class Field:
    """A field an update import can set: its column, the EmployeeIn key and record column, and how a cell reads."""
    col: Col
    key: str            # EmployeeIn key
    column: str         # employee column (as employees.service._public returns it)
    parse: object = None
    kind: str = 'text'  # text | date | money | percent | bool | choice | pan | account

    def shown(self, v) -> str | None:
        if v is None or v == '':
            return None
        if isinstance(v, bool):
            return 'Yes' if v else 'No'
        if isinstance(v, date):
            return v.isoformat()
        if self.key == 'payMode':
            return {'bank': 'Bank Deposit', 'cash': 'Cash'}.get(v, v)
        if self.key == 'maritalStatus':
            return {'single': 'Single', 'couple': 'Couple'}.get(v, v)
        if self.key == 'civilStatus':
            return str(v).capitalize()
        if self.key == 'regime':
            return str(v).upper() if v != 'none' else 'None'
        if self.key == 'isResident':
            return 'Resident' if v else 'Non-resident'
        return str(v)


def _f(key, label, ekey, column, aliases=(), parse=None, kind='text', secret=False, note='') -> Field:
    return Field(Col(key, label, aliases, 'date' if kind == 'date' else 'text', secret=secret, note=note), ekey, column, parse, kind)


PERSONAL = [
    _f('name_en', 'Name', 'nameEn', 'name_en', ('full name', 'employee name'), note='The full name in English'),
    _f('name_ne', 'Name in Nepali', 'nameNe', 'name_ne', ('नाम', 'nepali name')),
    _f('gender', 'Gender', 'gender', 'gender', ('sex',), GENDER, 'choice', note='Male, Female or Other'),
    _f('dob', 'Date of birth', 'dob', 'dob', ('birth date',), kind='date'),
    _f('marital_status', 'Marital status', 'civilStatus', 'civil_status', (), CIVIL, 'choice',
       note='Single, Married, Divorced, Widow or Widower; a change sets the tax status too unless Tax paid as is given'),
    _f('phone', 'Mobile', 'phone', 'phone', ('mobile no', 'mobile number', 'phone')),
    _f('email', 'Office e-mail', 'email', 'email', ('office email', 'email', 'work email')),
]
ACCOUNTS = [
    _f('pan', 'PAN No', 'pan', 'has_pan', ('pan', 'pan number'), kind='pan', secret=True, note='9 digits; kept encrypted'),
    _f('pay_mode', 'Payment Mode', 'payMode', 'pay_mode', ('pay mode', 'pay through'), PAY_MODE, 'choice',
       note='Bank Deposit or Cash'),
    _f('bank_code', 'Bank Name', 'bankCode', 'bank_code', ('bank', 'bank code')),
    _f('bank_account', 'Bank Account No', 'bankAccount', 'bank_account_last4', ('bank account', 'account no', 'account number'),
       kind='account', secret=True, note='Kept encrypted; type it as text so no digit is lost'),
    _f('bank_branch', 'Bank branch', 'bankBranch', 'bank_branch', ()),
    _f('pf_id', 'PF No', 'pfId', 'pf_id', ('pf id', 'pf number')),
    _f('ssf_id', 'SSF No', 'ssfId', 'ssf_id', ('ssf id', 'ssf number')),
    _f('cit_id', 'CIT No', 'citId', 'cit_id', ('cit id', 'cit number')),
    _f('cit_code', 'CIT Code', 'citCode', 'cit_code', ()),
    _f('cit_amount', 'CIT Amount', 'citAmount', 'cit_amount', (), kind='money'),
    _f('cit_rate', 'CIT Rate', 'citRate', 'cit_rate', ('cit rate %', 'cit percent'), kind='percent'),
    _f('regime', 'Retirement fund', 'regime', 'regime', ('retirement scheme', 'fund'), REGIME, 'choice', note='SSF, PF or None'),
    _f('tax_paid_as', 'Tax paid as', 'maritalStatus', 'marital_status', ('tax status',), TAX_PAID_AS, 'choice',
       note='Single or Couple'),
    _f('is_resident', 'Residential status', 'isResident', 'is_resident', ('resident', 'residential'), RESIDENT, 'choice',
       note='Resident or Non-resident'),
    _f('remote_area_class', 'Remote area', 'remoteAreaClass', 'remote_area_class', ('remote area class',), REMOTE, 'choice',
       note='A, B, C, D or No'),
    _f('disability', 'Handicapped', 'disability', 'disability', ('disabled', 'disability'), parse_bool, 'bool', note='Yes or No'),
]
FIELDS = {f.col.key: f for f in (*PERSONAL, *ACCOUNTS)}
CATEGORIES = {'personal': ('Personal Information', PERSONAL), 'accounts': ('Employee AC and Taxes', ACCOUNTS)}
# Rigo's Account & Codes columns, in its order (bank branch is Empora's own and read when present).
ACCOUNT_CODES = ('pan', 'pay_mode', 'bank_code', 'bank_account', 'pf_id', 'ssf_id', 'cit_id', 'cit_code', 'cit_amount', 'cit_rate')
BANK_KEYS = {'pay_mode', 'bank_code', 'bank_account'}


def _before_rows(company_id: str, ids) -> dict[str, dict]:
    from empora.employees.service import public_rows
    return {str(r['id']): r for r in public_rows(Employee.objects.for_company(company_id).filter(pk__in=list(ids)))}


class UpdateKind(Kind):
    """Shared by the account & codes and selective imports: a fixed or chosen list of fields, keyed by employee code."""
    require_codes = False

    def fields(self, options: dict) -> list[Field]:
        raise NotImplementedError

    def columns(self, company_id: str, options: dict) -> list[Col]:
        fs = self.fields(options)
        extra = [] if any(f.col.key == 'bank_branch' for f in fs) or not self.require_codes else [FIELDS['bank_branch'].col]
        return [CODE_COL, NAME_COL, *[f.col for f in fs], *extra]

    def _fields_read(self, options: dict) -> list[Field]:
        fs = list(self.fields(options))
        if self.require_codes and FIELDS['bank_branch'] not in fs:
            fs.append(FIELDS['bank_branch'])
        return fs

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'}]

    def second_approval(self, company_id: str, rows: list[Checked], options: dict) -> str | None:
        from empora.people.service import people_policy
        return 'maker-checker is on' if people_policy(company_id)['makerChecker'] else None

    # ------------------------------------------------------------ template

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        from empora.employees.service import public_rows
        cid = company_id_of(user)
        fs = self.fields(options)
        cols = [CODE_COL, NAME_COL, *[f.col for f in fs]]
        data = [[c.label for c in cols]]
        qs = Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE).order_by('emp_code')
        for e in public_rows(qs):
            row = [e['emp_code'], e['name_en']]
            for f in fs:
                if f.kind in ('pan', 'account'):
                    row.append('')
                elif f.key == 'payMode':
                    row.append(f.shown(e['pay_mode'] or 'bank'))
                elif f.kind == 'date':
                    row.append(_date_out(e[f.column], options))
                else:
                    row.append(f.shown(e[f.column]) or '')
            data.append(row)
        lines = ['One row per person, found by the employee code (EID). The sheet lists everyone active today.',
                 'A blank cell keeps what Empora has; only what you change is written, with its history.',
                 'PAN and bank account numbers are not shown here: leave them blank to keep them, or type the full number.']
        if self.require_codes:
            lines.append('PAN No, Payment Mode, Bank Name and Bank Account No are required (the bank ones unless the '
                         'payment mode is Cash), from the sheet or already on file.')
        return [Sheet(self.sheet, data, widths=[c.width for c in cols]), instructions(self, cols, options, lines)]

    # ------------------------------------------------------------ check

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        fs = self._fields_read(options)
        ds = options.get('dateSystem', 'ad')
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        before = _before_rows(cid, [e['id'] for e in found.values()])
        accounts = _stored_accounts(cid, before) if any(f.kind == 'account' for f in fs) else {}
        seen: dict[str, int] = {}
        own = str(user.employee_id) if user.employee_id else None
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'name': ''}
            if not code:
                r.issue(CODE_COL, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE_COL, f'"{code}" is not an employee in Empora')
                continue
            r.display['name'] = emp['name_en']
            if code in seen:
                r.issue(CODE_COL, f'"{code}" is in this sheet more than once (rows {seen[code]} and {r.row})')
                continue
            seen[code] = r.row
            r.employee_id = str(emp['id'])
            if own and r.employee_id == own:
                r.issue('', 'This is your own record: another HR user must import changes to it')
                continue
            self._row(r, fs, before[r.employee_id], accounts.get(r.employee_id), ds)
        self._pans(cid, rows)
        return rows

    def _row(self, r: Checked, fs: list[Field], cur: dict, cur_account: str | None, ds: str) -> None:
        patch: dict = {}
        unreadable: set[str] = set()
        for f in fs:
            t = r.text(f.col.key)
            if not t:
                continue
            try:
                if f.kind == 'pan':
                    v = t.replace(' ', '')
                    if not PAN_RE.match(v):
                        raise CellError('must be 9 digits')
                elif f.kind == 'account':
                    v = t.replace(' ', '')
                    if not 4 <= len(v) <= 40:
                        raise CellError('must be 4 to 40 characters')
                elif f.kind == 'date':
                    v = parse_date(t, typed_number=r.typed(f.col.key), date_system=ds, date1904=r.date1904)
                elif f.kind == 'money':
                    v = parse_money(t)
                elif f.kind == 'percent':
                    v = parse_money(t.rstrip('%'))
                    if v > 100:
                        raise CellError('cannot be more than 100')
                elif f.parse:
                    v = f.parse(t)
                else:
                    v = t
            except CellError as e:
                r.issue(f.col, str(e))
                unreadable.add(f.col.key)
                continue
            patch[f.key] = v
        # A new marital status suggests the tax status when the sheet gives none (married: couple; others: single).
        # Only a change does, so HR's couple for a widowed person stays when the same sheet is imported again.
        derived = None
        if (patch.get('civilStatus') and 'maritalStatus' not in patch and 'tax_paid_as' not in {f.col.key for f in fs}
                and patch['civilStatus'] != cur.get('civil_status')):
            derived = tax_status_of(patch['civilStatus'])
            patch['maritalStatus'] = derived
        # What is on file after the row: the Rigo requirements of Account & Codes (not judged while the payment mode
        # itself cannot be read).
        keys = {f.col.key for f in fs} - unreadable
        mode = patch.get('payMode') or cur['pay_mode'] or 'bank'
        if 'pay_mode' in unreadable:
            mode = None
        if self.require_codes:
            if not patch.get('pan') and not cur['has_pan']:
                r.issue(FIELDS['pan'].col, 'is required')
            if not patch.get('payMode') and not cur['pay_mode'] and not r.issues:
                patch['payMode'] = 'bank'     # Rigo's default, Bank Deposit, written so the record says it
        if (self.require_codes or keys & BANK_KEYS) and mode == 'bank':
            if not patch.get('bankCode') and not cur['bank_code']:
                r.issue(FIELDS['bank_code'].col, 'is required (or set the Payment Mode to Cash)')
            if not patch.get('bankAccount') and not cur['bank_account_last4']:
                r.issue(FIELDS['bank_account'].col, 'is required (or set the Payment Mode to Cash)')
        # The record's own rules on what reads well (lengths, e-mail format, choices).
        cand = {k: (v.isoformat() if isinstance(v, date) else str(v) if isinstance(v, Decimal) else v) for k, v in patch.items()}
        try:
            validate(_employee_in(), cand, partial=True)
        except ValidationError as e:
            by_key = {f.key: f.col for f in fs}
            for iss in e.issues:
                r.issue(by_key.get(str(iss.get('path') or '')) or str(iss.get('path') or ''), iss['message'])
            return
        if r.issues:
            return
        # Only what changes.
        changes, write = [], {}
        if derived and derived != cur.get('marital_status'):
            changes.append({'label': 'Tax paid as', 'from': FIELDS['tax_paid_as'].shown(cur.get('marital_status')),
                            'to': FIELDS['tax_paid_as'].shown(derived)})
            write['maritalStatus'] = derived
        for f in fs:
            if f.key not in patch:
                continue
            v = patch[f.key]
            if f.kind == 'pan':
                if cur['has_pan'] and _same_pan(str(cur['company_id']), r.employee_id, v):
                    continue
                changes.append({'label': 'PAN', 'from': 'Recorded' if cur['has_pan'] else None, 'to': f'•••• {v[-4:]}'})
            elif f.kind == 'account':
                if cur_account is not None and cur_account == v:
                    continue
                last4 = cur['bank_account_last4']
                changes.append({'label': 'Bank account', 'from': f'•••• {last4}' if last4 else None, 'to': f'•••• {v[-4:]}'})
            else:
                old = cur.get(f.column)
                if _same(old, v):
                    continue
                changes.append({'label': f.col.label, 'from': f.shown(old), 'to': f.shown(v)})
            write[f.key] = v
        r.changes = changes
        r.unchanged = not write
        r.value = {'patch': write}

    def _pans(self, company_id: str, rows: list[Checked]) -> None:
        """A PAN given twice in the sheet, or already recorded for someone else, is an issue."""
        mine = [(r, r.value.get('patch', {}).get('pan')) for r in rows if r.status == 'ok' and r.value.get('patch', {}).get('pan')]
        counts: dict[str, list[int]] = {}
        for r, p in mine:
            counts.setdefault(p, []).append(r.row)
        by_index = {idx: p for _, p in mine for idx in pan_index_candidates(p)}
        owners: dict[str, set] = {}
        for idx, eid, code in (Employee.objects.for_company(company_id).filter(pan_bidx__in=list(by_index))
                               .values_list('pan_bidx', 'id', 'emp_code')):
            owners.setdefault(by_index[idx], set()).add((str(eid), code))
        for r, p in mine:
            if len(counts[p]) > 1:
                r.issue(FIELDS['pan'].col, f'•••• {p[-4:]} is in this sheet more than once (rows {", ".join(map(str, counts[p]))})')
            other = sorted(code for eid, code in owners.get(p, ()) if eid != r.employee_id)
            if other:
                r.issue(FIELDS['pan'].col, f'•••• {p[-4:]} is already recorded for {other[0]}')

    # ------------------------------------------------------------ apply

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from django.db import transaction

        from empora.employees.service import _public, apply_employee_patch
        cid = company_id_of(user)
        for r in rows:
            if r.status != 'ok':
                continue
            patch = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.value['patch'].items()}
            before = _public(r.employee_id, cid)
            try:
                with transaction.atomic():
                    apply_employee_patch(cid, r.employee_id, patch, before, actor_id=user.id, source='import', ref_id=job['id'],
                                         audit_extra={'importJobId': job['id'], 'row': r.row})
            except HttpError as e:
                r.issue('', e.message)


def _same(old, new) -> bool:
    if old is None or old == '':
        return new is None or new == ''
    if isinstance(old, Decimal) or isinstance(new, Decimal):
        try:
            return Decimal(str(old)) == Decimal(str(new))
        except ArithmeticError:
            return False
    if isinstance(old, date) and isinstance(new, date):
        return old == new
    return str(old) == str(new)


def _same_pan(company_id: str, employee_id: str, pan: str) -> bool:
    return Employee.objects.for_company(company_id).filter(pk=employee_id, pan_bidx__in=pan_index_candidates(pan)).exists()


def _stored_accounts(company_id: str, before: dict) -> dict[str, str]:
    """The bank account numbers on file, decrypted only to tell whether the sheet changes them (never returned)."""
    c = field_cipher()
    out = {}
    ids = [i for i, b in before.items() if b.get('bank_account_last4')]
    for eid, enc in Employee.objects.for_company(company_id).filter(pk__in=ids).values_list('id', 'bank_account_enc'):
        if enc:
            try:
                out[str(eid)] = c.decrypt(bytes(enc), f'employee:{eid}:bank')
            except Exception:  # noqa: BLE001 - an unreadable value is simply treated as different
                continue
    return out


def _date_out(d, options: dict) -> str:
    if not d:
        return ''
    if options.get('dateSystem') == 'bs':
        from empora.core.bsdate import bs_iso
        return bs_iso(d) or ''
    return d.isoformat() if isinstance(d, date) else str(d)


def _employee_in():
    from empora.employees.serializers import EmployeeIn
    return EmployeeIn


class AccountsKind(UpdateKind):
    key = 'accounts'
    label = 'Employee account & codes'
    description = 'PAN, payment mode, bank account, and PF, SSF and CIT numbers of people already in Empora.'
    require_codes = True

    def fields(self, options: dict) -> list[Field]:
        return [FIELDS[k] for k in ACCOUNT_CODES]

    def parse_options(self, company_id: str, raw: dict) -> dict:
        return {}


class SelectiveKind(UpdateKind):
    key = 'selective'
    label = 'Selective data import'
    description = 'Update chosen fields of people already in Empora: personal information, or account and tax details.'

    def fields(self, options: dict) -> list[Field]:
        return [FIELDS[k] for k in options['fields']]

    def parse_options(self, company_id: str, raw: dict) -> dict:
        cat = raw.get('category')
        if cat not in CATEGORIES:
            raise BadRequestError('choose a category: personal (Personal Information) or accounts (Employee AC and Taxes)')
        allowed = [f.col.key for f in CATEGORIES[cat][1]]
        fields = raw.get('fields')
        if isinstance(fields, str):
            fields = [x for x in re.split(r'[,\s]+', fields) if x]
        if not isinstance(fields, list) or not fields:
            raise BadRequestError('choose at least one field to import')
        bad = [f for f in fields if f not in allowed]
        if bad:
            raise BadRequestError(f"not fields of {CATEGORIES[cat][0]}: {', '.join(map(str, bad))}")
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        return {'category': cat, 'fields': [k for k in allowed if k in fields], 'dateSystem': ds}

    def option_text(self, options: dict) -> list[str]:
        cat, fs = CATEGORIES[options['category']]
        names = [f.col.label for f in fs if f.col.key in options['fields']]
        return [cat, ', '.join(names), 'BS dates' if options['dateSystem'] == 'bs' else 'AD dates']


def selective_fields(category: str) -> list[dict]:
    if category not in CATEGORIES:
        raise BadRequestError('category must be personal, accounts or fixed_income')
    return [{'key': f.col.key, 'label': f.col.label} for f in CATEGORIES[category][1]]
