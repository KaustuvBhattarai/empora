"""
Employee basic info (Rigo's "Employee Basic Info" import; docs/rigo-parity EV-1 and CH-1): each row adds one person with
their first placement, exactly as the add-employee form does (employees.service.insert_employee): branch, department
or sub-department, manager, employment type and job status (worker category) from the join date, the hire event, and
for "Retired employees" a completed exit (no offboarding case).

- The employee code is Rigo's employee ID (EID) exactly as it is: no prefix, leading zeros kept. Rigo's custom employee
  ID (EIN) goes to the second employee number.
- Level, designation (job title), unit, location, cluster and functional title are kept as Rigo writes them; branch,
  department and sub-department must exist in Empora and are found by code or name, without checking that they line
  up (Rigo is the source of truth).
- A manager is named by employee code and may be anyone already in Empora or any row of the same sheet, whatever the
  order of the rows.
- Existing codes are reported, never overwritten: re-running a file adds nobody twice.
"""
from __future__ import annotations

import re
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.blind_index import pan_index_candidates
from empora.core.errors import BadRequestError, HttpError, ValidationError
from empora.core.validation import validate
from empora.db.models import Employee, EmployeeAssignment, EmployeeExit, EmployeeFamily
from empora.people import labour

from .base import Checked, Kind, Refs, instructions, lookup_sheet
from .sheets import CellError, Col, choice, code_text, parse_bool, parse_date
from .xlsx import Sheet, Validation

_ET = EmployeeAssignment.EmploymentType
_XK = EmployeeExit.Kind

GENDER = choice({'male': 'male', 'm': 'male', 'female': 'female', 'f': 'female', 'other': 'other', 'o': 'other'},
                'Male, Female or Other')
# Rigo's marital status (Single, Married, Divorced, Widow, Widower) gives the tax status Empora keeps (single or couple):
# married is a couple, the others are taxed single. "Tax paid as" (Rigo's Single or Couple), when given, decides.
# The marital status in Rigo's five words (CH-10); the tax status follows it unless "Tax paid as" is given.
CIVIL = choice({'single': 'single', 'unmarried': 'single', 'married': 'married', 'couple': 'married', 'divorced': 'divorced',
                'widow': 'widow', 'widower': 'widower'},
               'Single, Married, Divorced, Widow or Widower')


def tax_status_of(civil: str | None) -> str | None:
    """The tax status a marital status suggests: married files as a couple; single, divorced and widowed as single."""
    return None if not civil else 'couple' if civil == 'married' else 'single'


TAX_PAID_AS = choice({'single': 'single', 'couple': 'couple', 'married': 'couple'}, 'Single or Couple')
REGIME = choice({'ssf': 'ssf', 'social security fund': 'ssf', 'pf': 'pf', 'provident fund': 'pf', 'none': 'none', 'no': 'none'},
                'SSF, PF or None')
PAY_MODE = choice({'bank deposit': 'bank', 'bank': 'bank', 'bank transfer': 'bank', 'cash': 'cash'}, 'Bank Deposit or Cash')
EMPLOYMENT = choice({**{v: v for v in _ET.values}, **{lbl: v for v, lbl in _ET.choices}, 'part-time': _ET.PART_TIME,
                     'permanent': _ET.REGULAR}, 'Regular, Work based, Time based, Casual or Part time')
EXIT_KIND = choice({**{v: v for v in _XK.values}, **{lbl: v for v, lbl in _XK.choices}, 'resigned': _XK.RESIGNATION,
                    'retired': _XK.RETIREMENT, 'terminated': _XK.TERMINATION, 'dismissal': _XK.TERMINATION,
                    'transfer': _XK.TRANSFER, 'contract expiry': _XK.CONTRACT_END, 'expired': _XK.CONTRACT_END},
                   'Resignation, Retirement, Termination, Contract end, Death, Transfer or Other')
VOLUNTARY = {_XK.RESIGNATION, _XK.RETIREMENT, _XK.TRANSFER}

PAN_RE = re.compile(r'^\d{9}$')


def _dnote(options: dict) -> str:
    return 'A BS date, YYYY-MM-DD (e.g. 2083-08-14)' if options.get('dateSystem') == 'bs' else 'An AD date, YYYY-MM-DD'


def columns(options: dict) -> list[Col]:
    d = _dnote(options)
    cols = [
        Col('emp_code', 'Employee code', ('eid', 'emp code', 'employee id', 'employee code', 'code', 'id'), 'code', required=True,
            note="Rigo's employee ID (EID) exactly as it is; leading zeros are kept", width=14),
        Col('alt_code', 'Custom employee ID (EIN)', ('ein', 'custom employee id', 'custom employee id ein', 'alt code',
                                                     'second employee number', 'second number'),
            note='The second employee number, if any'),
        Col('name', 'Name', ('name en', 'employee name', 'full name', 'name of employee'),
            note='The full name in English; or give First name, Middle name and Last name instead', width=28),
        Col('first_name', 'First name', ('firstname',)),
        Col('middle_name', 'Middle name', ('middlename',)),
        Col('last_name', 'Last name', ('lastname', 'surname')),
        Col('name_ne', 'Name in Nepali', ('name ne', 'नाम', 'नाम नेपालीमा', 'nepali name')),
        Col('gender', 'Gender', ('sex',), note='Male, Female or Other (women get the female tax rebate)'),
        Col('dob', 'Date of birth', ('dob', 'birth date', 'date of birth'), 'date', note=d),
        Col('marital_status', 'Marital status', ('marital', 'marital status'), note='Single, Married, Divorced, Widow or Widower'),
        Col('tax_paid_as', 'Tax paid as', ('tax status', 'tax paid as'), note='Single or Couple; decides the tax slab when given'),
        Col('father_name', "Father's name", ('father name', 'fathers name', 'father')),
        Col('mother_name', "Mother's name", ('mother name', 'mothers name', 'mother')),
        Col('join_date', 'Join date', ('join date', 'joining date', 'date of joining', 'doj', 'joined on', 'appointment date',
                                       'join date ad', 'join date bs'), 'date', note=d + '; the first placement starts on it'),
        Col('branch', 'Branch', ('branch name', 'branch code'), note='The branch code or name, as set up in Empora', width=28),
        Col('department', 'Department', ('department name', 'department code', 'org unit', 'orgunit'),
            note="The department's code or name, or its path like 'Production › Maida Mill'", width=24),
        Col('sub_department', 'Sub department', ('sub department', 'subdepartment', 'sub dept', 'team'),
            note='A unit below that department, by code or name'),
        Col('manager', 'Manager', ('manager code', 'manager eid', 'manager id', 'reports to', 'reporting to', 'supervisor',
                                   'supervisor eid', 'direct manager', 'line manager'),
            note="The manager's employee code; the manager may be further down this sheet"),
        Col('designation', 'Designation', ('job title', 'position', 'title'), note='The job title, as Rigo has it', width=24),
        Col('job_level', 'Level', ('job level', 'level name'), note='As Rigo has it'),
        Col('job_level_since', 'Level since', ('level since', 'level date'), 'date', note=d),
        Col('grade', 'Grade', ()),
        Col('worker_category', 'Job status', ('job status', 'status', 'worker category', 'employee status', 'category'),
            note='A worker category set up in Empora (code or name), e.g. Contract, Permanent'),
        Col('employment_type', 'Employment type', (), note='Regular (the default), Work based, Time based, Casual or Part time'),
        Col('business_unit', 'Unit', ('organization unit', 'organisation unit', 'business unit', 'unit name'), note='As Rigo has it'),
        Col('work_location', 'Location', ('work location', 'location name'), note='As Rigo has it'),
        Col('cluster', 'Cluster', ()),
        Col('functional_title', 'Functional title', ()),
        Col('probation_end', 'Probation end', ('probation end date', 'probation ends on'), 'date', note=d),
        Col('contract_end', 'Contract end', ('contract end date', 'contract ends on', 'end date', 'status end date'), 'date',
            note=d),
        Col('phone', 'Mobile', ('mobile no', 'mobile number', 'phone', 'phone no', 'contact no')),
        Col('personal_email', 'Personal e-mail', ('personal email',)),
        Col('work_phone', 'Office phone', ('office phone', 'work phone', 'office phone no')),
        Col('email', 'Office e-mail', ('office email', 'email', 'work email', 'e mail')),
        Col('regime', 'Retirement fund', ('retirement fund', 'retirement scheme', 'fund'), note='SSF (the default), PF or None'),
        Col('ssf_id', 'SSF No', ('ssf id', 'ssf number')),
        Col('pf_id', 'PF No', ('pf id', 'pf number')),
        Col('cit_id', 'CIT No', ('cit id', 'cit number')),
        Col('pan', 'PAN No', ('pan', 'pan number'), secret=True, note='9 digits; kept encrypted'),
        Col('pay_mode', 'Payment mode', ('pay mode', 'pay through', 'payment type'), note='Bank Deposit (the default) or Cash'),
        Col('bank_code', 'Bank name', ('bank', 'bank code')),
        Col('bank_branch', 'Bank branch', ()),
        Col('bank_account', 'Bank account no', ('bank account', 'account no', 'account number', 'bank account number'), secret=True,
            note='Kept encrypted; type it as text so no digit is lost'),
        Col('ot_eligible', 'Overtime eligible', ('ot eligible', 'overtime'), 'bool', note='Yes (the default) or No'),
        Col('work_from_home', 'Work from home', ('wfh',), 'bool', note='Yes or No (the default)'),
    ]
    if options.get('employees') == 'retired':
        cols += [
            Col('exit_date', 'Separation date', ('exit date', 'retired on', 'retirement date', 'last working day', 'separation'),
                'date', required=True, note=d),
            Col('exit_kind', 'Separation type', ('exit kind', 'exit type', 'reason', 'separation reason', 'event'), required=True,
                note='Resignation, Retirement, Termination, Contract end, Death, Transfer or Other'),
            Col('exit_note', 'Separation note', ('exit note', 'remarks', 'note')),
        ]
    return cols


# Cell -> EmployeeIn key for the plain text fields.
_TEXT = {'alt_code': 'altCode', 'name_ne': 'nameNe', 'designation': 'designation', 'grade': 'grade', 'job_level': 'jobLevel',
         'business_unit': 'businessUnit', 'work_location': 'workLocation', 'cluster': 'cluster',
         'functional_title': 'functionalTitle', 'phone': 'phone', 'email': 'email', 'ssf_id': 'ssfId', 'pf_id': 'pfId',
         'cit_id': 'citId', 'bank_code': 'bankCode', 'bank_branch': 'bankBranch'}
_DATES = {'dob': 'dob', 'join_date': 'joinDate', 'job_level_since': 'jobLevelSince', 'probation_end': 'probationEnd',
          'contract_end': 'contractEnd', 'exit_date': 'exitDate'}
# EmployeeIn key -> the column it came from (to name the column in a message).
_COL_OF_KEY = {'empCode': 'emp_code', 'nameEn': 'name', **{v: k for k, v in _TEXT.items()}, **{v: k for k, v in _DATES.items()},
               'gender': 'gender', 'maritalStatus': 'tax_paid_as', 'civilStatus': 'marital_status', 'otEligible': 'ot_eligible', 'workFromHome': 'work_from_home',
               'regime': 'regime', 'pan': 'pan', 'bankAccount': 'bank_account', 'payMode': 'pay_mode', 'branchId': 'branch',
               'orgUnitId': 'department', 'employmentType': 'employment_type'}


class BasicKind(Kind):
    key = 'basic'
    label = 'Employee basic info'
    description = ('Add employees with their placement: when you first move to Empora, or for many hires at once. Use Add '
                   'employee for a few.')

    def parse_options(self, company_id: str, raw: dict) -> dict:
        ds = raw.get('dateSystem') or 'ad'
        emps = raw.get('employees') or 'active'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        if emps not in ('active', 'retired'):
            raise BadRequestError('employees must be active or retired')
        return {'dateSystem': ds, 'employees': emps}

    def option_text(self, options: dict) -> list[str]:
        return ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates',
                'Retired employees, for the record' if options['employees'] == 'retired' else 'Active employees']

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return columns(options)

    def display_columns(self, options: dict) -> list[dict]:
        out = [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'},
               {'key': 'branch', 'label': 'Branch'}, {'key': 'department', 'label': 'Department'},
               {'key': 'manager', 'label': 'Manager'}, {'key': 'join_date', 'label': 'Join date'},
               {'key': 'worker_category', 'label': 'Job status'}]
        if options.get('employees') == 'retired':
            out.append({'key': 'exit_date', 'label': 'Separation date'})
        return out

    # ------------------------------------------------------------ template

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cid = company_id_of(user)
        refs = Refs(cid)
        cols = columns(options)
        keys = [c.key for c in cols]
        lookups = [
            ('branch', lookup_sheet('Branches', ['Branch', 'Code'], [[b['name_en'], b['code']] for b in
                                                                     sorted(refs.branches, key=lambda b: b['name_en'].lower())])),
            ('department', lookup_sheet('Departments', ['Department', 'Code'],
                                        sorted([[refs.unit_path(u['id']), u['code']] for u in refs.units], key=lambda r: r[0].lower()))),
            ('worker_category', lookup_sheet('Job statuses', ['Job status', 'Code'],
                                             [[c['name_en'], c['code']] for c in refs.categories])),
        ]
        from empora.db.models import Designation
        designations = list(Designation.objects.for_company(cid).filter(active=True).order_by('name_en').values_list('name_en', flat=True))
        lookups.append(('designation', lookup_sheet('Designations', ['Designation'], [[n] for n in designations])))
        data = Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols],
                     validations=[Validation(keys.index(k), sh.name, len(sh.rows) - 1) for k, sh in lookups
                                  if len(sh.rows) > 1 and k != 'department' and k != 'designation'])
        lines = ['One row per person. The first row holds the column names; keep them (Rigo’s own column names work too).',
                 'Branch, Department, Sub department and Job status must be set up in Empora first (see the other sheets).',
                 'Level, Designation, Unit, Location, Cluster and Functional title are kept exactly as you write them.',
                 'Rows with an issue are listed when you upload; the others can be imported straight away.',
                 'An employee code that is already in Empora is reported, never overwritten: running the file again adds no one twice.']
        if options['employees'] == 'retired':
            lines.append('Retired employees are added as people who have left, with their separation, for the record.')
        return [data, instructions(self, cols, options, lines), *[sh for _, sh in lookups]]

    # ------------------------------------------------------------ check

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        refs = Refs(cid)
        ds = options['dateSystem']
        retired = options['employees'] == 'retired'
        cols = {c.key: c for c in columns(options)}
        codes = [code_text(r.text('emp_code')) for r in rows]
        existing = set(Employee.objects.for_company(cid).filter(emp_code__in=[c for c in codes if c]).values_list('emp_code', flat=True))
        for r in rows:
            self._row(r, cols, refs, ds, retired)
            code = r.value.get('empCode')
            if code and code in existing:
                r.issue(cols['emp_code'], f'"{code}" is already in Empora; it is not changed here (update existing people '
                        'with the account & codes or selective import)')
        self._duplicates(rows, cols, 'empCode', 'emp_code', lambda v: f'"{v}"')
        self._duplicates(rows, cols, 'pan', 'pan', lambda v: f'•••• {v[-4:]}', word='duplicate PAN in file')
        self._pans_taken(cid, rows, cols)
        self._managers(cid, rows, cols)
        for r in rows:
            v = r.value
            r.display = {'emp_code': v.get('empCode') or r.raw.get('emp_code', ''), 'name': v.get('nameEn') or '',
                         'branch': r.raw.get('branch', ''),
                         'department': ' › '.join(x for x in (r.raw.get('department'), r.raw.get('sub_department')) if x),
                         'manager': r.raw.get('manager', ''), 'join_date': r.raw.get('join_date', ''),
                         'worker_category': r.raw.get('worker_category', ''), 'exit_date': r.raw.get('exit_date', '')}
        return rows

    def _row(self, r: Checked, cols: dict, refs: Refs, ds: str, retired: bool) -> None:
        b: dict = {}
        r.value = b

        def parse(key, fn, out=None):
            t = r.text(key)
            if not t:
                return None
            try:
                v = fn(t)
            except CellError as e:
                r.issue(cols[key], str(e))
                return None
            if out:
                b[out] = v
            return v

        code = code_text(r.text('emp_code'))
        if not code:
            r.issue(cols['emp_code'], 'is required')
        elif len(code) > 32:
            r.issue(cols['emp_code'], 'is longer than 32 characters')
        else:
            b['empCode'] = code
        name = r.text('name') or ' '.join(x for x in (r.text('first_name'), r.text('middle_name'), r.text('last_name')) if x)
        name = re.sub(r'\s+', ' ', name).strip()
        if not name:
            r.issue(cols['name'], 'is required (or First name and Last name)')
        else:
            b['nameEn'] = name
        for key, out in _TEXT.items():
            t = r.text(key)
            if t:
                b[out] = t
                if key == 'job_level' and (warn := refs.unlisted(key, t)):
                    r.warnings.append(warn)
        for key in ('business_unit', 'work_location'):
            if warn := refs.unlisted(key, r.text(key)):
                r.warnings.append(warn)
        for key, out in _DATES.items():
            if key in cols:
                parse(key, lambda t, k=key: parse_date(t, typed_number=r.typed(k), date_system=ds, date1904=r.date1904), out)
        parse('gender', GENDER, 'gender')
        ms = parse('marital_status', CIVIL, 'civilStatus')
        tax = parse('tax_paid_as', TAX_PAID_AS)
        if tax or ms:
            b['maritalStatus'] = tax or tax_status_of(ms)
        parse('regime', REGIME, 'regime')
        parse('pay_mode', PAY_MODE, 'payMode')
        parse('employment_type', EMPLOYMENT, 'employmentType')
        parse('ot_eligible', parse_bool, 'otEligible')
        parse('work_from_home', parse_bool, 'workFromHome')
        pan = r.text('pan').replace(' ', '')
        if pan:
            if PAN_RE.match(pan):
                b['pan'] = pan
            else:
                r.issue(cols['pan'], 'must be 9 digits')
        acct = r.text('bank_account').replace(' ', '')
        if acct:
            if 4 <= len(acct) <= 40:
                b['bankAccount'] = acct
            else:
                r.issue(cols['bank_account'], 'must be 4 to 40 characters')
        for key, label in (('personal_email', 'personalEmail'), ('email', 'email')):
            t = r.text(key)
            if t:
                try:
                    validate_email(t)
                    b[label] = t
                except DjangoValidationError:
                    r.issue(cols[key], 'is not an e-mail address')
                    b.pop(label, None)
        for key, out in (('work_phone', 'workPhone'),):
            if r.text(key):
                b[out] = r.text(key)
        if r.text('father_name'):
            b['fatherName'] = r.text('father_name')
        if r.text('mother_name'):
            b['motherName'] = r.text('mother_name')
        # The placement: branch, department (or the sub-department below it), job status.
        parse('branch', refs.branch, 'branchId')
        dept = parse('department', refs.department)
        sub = r.text('sub_department')
        if sub and not (r.text('department') and dept is None):
            try:
                b['orgUnitId'] = refs.sub_department(dept, sub)
            except CellError as e:
                r.issue(cols['sub_department'], str(e))
        elif dept:
            b['orgUnitId'] = dept
        parse('worker_category', refs.category, 'workerCategoryId')
        if r.text('manager'):
            b['managerCode'] = code_text(r.text('manager'))
            if b['managerCode'] == b.get('empCode'):
                r.issue(cols['manager'], 'cannot be the employee themselves')
        # Dates against each other.
        join = b.get('joinDate')
        if join:
            for key, what in (('dob', 'before the join date'),):
                if b.get('dob') and b['dob'] >= join:
                    r.issue(cols[key], 'must be ' + what)
            for key, out in (('probation_end', 'probationEnd'), ('contract_end', 'contractEnd'), ('exit_date', 'exitDate')):
                if b.get(out) and b[out] < join:
                    r.issue(cols[key], 'cannot be before the join date')
            if b.get('probationEnd') and b['probationEnd'] >= join:
                try:
                    labour.check_probation_end(join, b['probationEnd'])
                except HttpError as e:
                    r.issue(cols['probation_end'], f'is too late: {e.message}')
        if retired:
            if not b.get('exitDate') and not any(m.startswith(cols['exit_date'].label) for m in r.issues):
                r.issue(cols['exit_date'], 'is required for a retired employee')
            if not join and not any(m.startswith(cols['join_date'].label) for m in r.issues):
                r.issue(cols['join_date'], 'is required for a retired employee')
            kind = parse('exit_kind', EXIT_KIND)
            if kind:
                b['exitKind'] = kind
            elif not r.text('exit_kind'):
                r.issue(cols['exit_kind'], 'is required for a retired employee')
            if r.text('exit_note'):
                b['exitNote'] = r.text('exit_note')[:500]
        # The record's own rules (lengths, formats), on the cells that read well so far.
        cand = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in b.items()
                if k in ('empCode', 'nameEn', 'nameNe', 'gender', 'dob', 'maritalStatus', 'civilStatus', 'joinDate', 'designation', 'grade',
                         'phone', 'email', 'otEligible', 'workFromHome', 'regime', 'ssfId', 'pfId', 'citId', 'pan', 'bankCode',
                         'bankBranch', 'bankAccount', 'probationEnd', 'altCode', 'businessUnit', 'cluster', 'workLocation',
                         'jobLevel', 'jobLevelSince', 'functionalTitle', 'payMode', 'branchId', 'orgUnitId', 'employmentType')}
        cand.setdefault('empCode', 'x')
        cand.setdefault('nameEn', 'x')
        try:
            validate(_employee_in(), cand)
        except ValidationError as e:
            for iss in e.issues:
                path = str(iss.get('path') or '')
                r.issue(cols.get(_COL_OF_KEY.get(path, '')) or path, iss['message'])

    @staticmethod
    def _duplicates(rows, cols, out_key, col_key, show, word=None) -> None:
        seen: dict = {}
        for r in rows:
            v = r.value.get(out_key)
            if v:
                seen.setdefault(v, []).append(r)
        for v, group in seen.items():
            if len(group) > 1:
                where = ', '.join(str(g.row) for g in group)
                for g in group:
                    g.issue(cols[col_key], f'{show(v)} is in this sheet more than once (rows {where})' if not word
                            else f'{show(v)}: {word} (rows {where})')

    @staticmethod
    def _pans_taken(company_id: str, rows: list[Checked], cols: dict) -> None:
        by_index: dict[str, str] = {}
        for r in rows:
            if r.value.get('pan'):
                for idx in pan_index_candidates(r.value['pan']):
                    by_index[idx] = r.value['pan']
        if not by_index:
            return
        owners: dict[str, str] = {}
        for idx, code in Employee.objects.for_company(company_id).filter(pan_bidx__in=list(by_index)).values_list('pan_bidx', 'emp_code'):
            owners[by_index[idx]] = code
        for r in rows:
            owner = owners.get(r.value.get('pan'))
            if owner:
                r.issue(cols['pan'], f'•••• {r.value["pan"][-4:]} is already recorded for {owner}')

    @staticmethod
    def _managers(company_id: str, rows: list[Checked], cols: dict) -> None:
        """A manager is someone already in Empora or a row of this sheet; a row whose manager row has an issue has one too
        (it would be added without its manager). Repeated until nothing changes, as one failure can lead to another."""
        wanted = {r.value['managerCode'] for r in rows if r.value.get('managerCode')}
        known = {c: str(i) for c, i in Employee.objects.for_company(company_id).filter(emp_code__in=wanted)
                 .values_list('emp_code', 'id')}
        in_file = {r.value['empCode']: r for r in rows if r.value.get('empCode')}
        changed = True
        while changed:
            changed = False
            for r in rows:
                m = r.value.get('managerCode')
                if not m or m == r.value.get('empCode') or r.value.get('managerId') or r.value.get('_managerChecked'):
                    continue
                if m in known:
                    r.value['managerId'] = known[m]
                    r.value['_managerChecked'] = True
                elif m in in_file:
                    mr = in_file[m]
                    if mr.issues:
                        r.issue(cols['manager'], f'"{m}" (row {mr.row}) has an issue itself, so this row would be added without '
                                'its manager')
                        r.value['_managerChecked'] = True
                        changed = True
                else:
                    r.issue(cols['manager'], f'"{m}" is not an employee code in Empora or in this sheet')
                    r.value['_managerChecked'] = True
                    changed = True

    # ------------------------------------------------------------ apply

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.employees.service import insert_employee
        from empora.people.career import log_career_event
        cid = company_id_of(user)
        created: dict[str, str] = {}
        for r in rows:
            if r.status != 'ok':
                continue
            b = {k: v for k, v in r.value.items() if not k.startswith('_')}
            exit_date = r.value.get('exitDate')
            try:
                with transaction.atomic():           # a savepoint: a code added meanwhile skips this row only
                    id_ = insert_employee(cid, {**b, 'managerId': b.get('managerId')}, actor_id=user.id, exit_date=exit_date)
            except IntegrityError as e:
                if getattr(getattr(e, '__cause__', None), 'sqlstate', None) != '23505':
                    raise
                r.issue('Employee code', f'"{b["empCode"]}" was added to Empora meanwhile; not changed here')
                continue
            r.employee_id = id_
            created[b['empCode']] = id_
            for rel, key in (('father', 'fatherName'), ('mother', 'motherName')):
                if b.get(key):
                    EmployeeFamily.objects.create(employee_id=id_, name=b[key][:120], relation=rel)
            if exit_date:
                kind = r.value['exitKind']
                EmployeeExit.objects.create(company_id=cid, employee_id=id_, kind=kind, voluntary=kind in VOLUNTARY,
                                            reason=r.value.get('exitNote'), submitted_on=exit_date, notice_days=0,
                                            proposed_lwd=exit_date, accepted_lwd=exit_date,
                                            status=EmployeeExit.Status.COMPLETED, initiated_by_id=user.id, decided_at=Now(),
                                            completed_at=Now())
                log_career_event(company_id=cid, employee_id=id_, kind='separation', effective_date=exit_date,
                                 details={'separationType': kind}, note=r.value.get('exitNote'), actor_id=user.id)
            audit('create', 'employee', actor_id=user.id, row_id=id_,
                  after={'fields': sorted(k for k, v in b.items() if v not in (None, '') and k not in ('managerCode',)),
                         'importJobId': job['id'], 'row': r.row})
        # Managers named by a row of this sheet, now that everyone is in.
        for r in rows:
            m = r.value.get('managerCode')
            if r.employee_id and m and not r.value.get('managerId'):
                if m in created:
                    EmployeeAssignment.objects.for_company(cid).filter(employee_id=r.employee_id).update(manager_id=created[m])
                else:
                    r.warnings.append(f'Manager "{m}" was not added, so this person has no manager yet')


def _employee_in():
    from empora.employees.serializers import EmployeeIn
    return EmployeeIn

