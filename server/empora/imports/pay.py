"""
Pay information (Rigo's "Pay Information" / fixed income import and Selective "Fixed Income"; docs/rigo-parity EV-3 and
PS-7): one row per employee with the salary structure, the date the pay starts and an amount per pay head. Built once
for the go-live load and for mass changes.

- Each row is checked as a single salary is (payroll.services._checked_assignment) and written through the same
  effective-dated path (payroll.salary_history.write_assignment): the assignment in force is closed the day before and
  kept in history, with the batch's reason.
- A head left blank, or not in the sheet, keeps its current amount. A head the structure calculates by formula is not
  taken from the sheet (a warning says so). A head Empora does not know, or one outside the row's structure, is an issue.
- A row whose structure and amounts are what is on file is "No change": downloading and uploading the sheet again
  changes nothing.
- The whole batch or nothing: one row with an issue stops the import, with its row number and reason.
- With maker-checker on, or when any row starts on or before pay already locked, a second HR or payroll user applies
  the batch: one approval for the whole sheet, the approver seeing each person's old and new amounts.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from django.db.models import F, Max, Q

from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.bsdate import bs_iso
from empora.core.errors import BadRequestError, HttpError, ValidationError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Employee, EmployeeAssignment, PayrollRun, Payslip, SalaryAssignment, SalaryComponent,
                              SalaryStructure, SalaryStructureVersion)

from .base import Checked, Kind, employees_by_code, instructions, key_of
from .sheets import CellError, Col, bs_month_start, choice, code_text, norm, parse_date, parse_money
from .xlsx import Sheet

WAGE = choice({'monthly': 'monthly', 'month': 'monthly', 'daily': 'daily', 'day': 'daily', 'hourly': 'hourly', 'hour': 'hourly'},
              'Monthly, Daily or Hourly')
HEAD = 'head:'
UNKNOWN = 'unknown:'

CODE = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code', 'id'), 'code', required=True,
           note="The employee code (Rigo's employee ID)", width=12)
INFO = [Col('name', 'Employee Name', ('name', 'employee name', 'full name'), info=True, width=28),
        Col('branch', 'Branch', (), info=True), Col('department', 'Department', (), info=True),
        Col('level', 'Level', (), info=True), Col('designation', 'Job Title', ('designation', 'position'), info=True)]
FIXED = [
    Col('structure', 'Salary structure', ('structure', 'structure code', 'pay structure'),
        note="The salary structure's code; blank keeps the person's current structure"),
    Col('version', 'Structure version', ('version',), note='Blank: the latest version of that structure', width=10),
    Col('from', 'Effective from', ('from', 'from date', 'effective date', 'effective month', 'start date', 'applicable from'),
        'date', required=True, note='The day the pay starts, or a BS month like 2083-08 for its first day'),
    Col('wage_basis', 'Wage basis', ('basis',), note='Monthly (the default), Daily or Hourly', width=10),
    Col('wage_rate', 'Wage rate', ('rate',), note='For a daily or hourly wage: the rate', width=10),
]


def _components(company_id: str) -> dict[str, dict]:
    return {c['code']: c for c in SalaryComponent.objects.for_company(company_id)
            .values('code', 'name_en', 'formula', 'type', 'active', 'sort_order')}


def head_label(comp: dict, names: dict) -> str:
    """A head's column header: its name as Rigo shows it, with the code when two heads share a name."""
    n = (comp['name_en'] or '').strip()
    return f"{n} ({comp['code']})" if not n or names.get(key_of(n), 0) > 1 else n


def _locked_through(company_id: str, ids) -> dict[str, date]:
    """payroll.salary_history.locked_pay_through for many people at once: the end of the latest locked regular run, or of
    a locked final-settlement payslip of that person, whichever is later."""
    regular = (PayrollRun.objects.for_company(company_id).filter(run_type=PayrollRun.RunType.REGULAR, locked_at__isnull=False)
               .aggregate(m=Max('period__end_ad'))['m'])
    out = {str(i): regular for i in ids if regular}
    for eid, m in (Payslip.objects.for_company(company_id).filter(employee_id__in=list(ids), run__locked_at__isnull=False,
                                          run__run_type=PayrollRun.RunType.FINAL_SETTLEMENT)
                   .values('employee_id').annotate(m=Max('run__period__end_ad')).values_list('employee_id', 'm')):
        if m and (str(eid) not in out or m > out[str(eid)]):
            out[str(eid)] = m
    return out


def _current(company_id: str, ids) -> dict[str, dict]:
    return {str(a['employee_id']): a for a in SalaryAssignment.objects.for_company(company_id)
            .filter(employee_id__in=list(ids), valid__upper_inf=True)
            .values('employee_id', 'structure_version_id', 'base_amounts', 'wage_basis', 'wage_rate', 'valid',
                    structure_code=F('structure_version__structure__code'), version=F('structure_version__version'),
                    components=F('structure_version__components'))}


def _structures(company_id: str) -> dict[str, dict]:
    out = {}
    for s in SalaryStructure.objects.for_company(company_id).values('id', 'code', 'name_en'):
        out[str(s['id'])] = {**s, 'versions': {}}
    for v in SalaryStructureVersion.objects.for_company(company_id).values('id', 'structure_id', 'version', 'components'):
        out[str(v['structure_id'])]['versions'][v['version']] = v
    return out


def _amounts_equal(a: dict, b: dict) -> bool:
    keys = set(a) | set(b)
    try:
        return all(k in a and k in b and Decimal(str(a[k])) == Decimal(str(b[k])) for k in keys)
    except ArithmeticError:
        return False


def _money_text(v: Decimal) -> str:
    return format(v.quantize(Decimal('0.01')), 'f')


class PayKind(Kind):
    key = 'pay'
    label = 'Pay information'
    description = ('Each person’s salary structure and the amount of each pay head, from a date: for the go-live load and '
                   'for pay changes of many people at once.')
    sheet = 'Pay information'
    partial = False
    role_text = 'HR or payroll admin'

    def allowed(self, user: AuthUser) -> bool:
        return has_module(user, 'payroll')

    def parse_options(self, company_id: str, raw: dict) -> dict:
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        reason = str(raw.get('reason') or '').strip()[:200] or 'Pay information import'
        heads = raw.get('heads') or raw.get('fields') or []
        if isinstance(heads, str):
            heads = [x for x in re.split(r'[,\s]+', heads) if x]
        if not isinstance(heads, list):
            raise BadRequestError('heads must be a list of pay head codes')
        comps = _components(company_id)
        bad = [h for h in heads if h not in comps]
        if bad:
            raise BadRequestError(f"not pay heads: {', '.join(map(str, bad))}")
        out = {'dateSystem': ds, 'reason': reason, 'heads': list(dict.fromkeys(heads))}
        # The template's filters (EV-3): branch, department (and the units below it), level, job status.
        if raw.get('category') and not raw.get('categoryId'):
            raw = {**raw, 'categoryId': raw['category']}
        for k in ('branchId', 'orgUnitId', 'categoryId'):
            if raw.get(k):
                try:
                    out[k] = parse_uuid(str(raw[k]))
                except ValidationError:
                    raise BadRequestError(f'{k} must be an id')
        if raw.get('level'):
            out['level'] = str(raw['level']).strip()[:120]
        return out

    def option_text(self, options: dict) -> list[str]:
        out = ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates', f"Reason: {options['reason']}"]
        if options.get('heads'):
            out.append('Heads: ' + ', '.join(options['heads']))
        return out

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return [CODE, *INFO, *FIXED]

    def extra_header(self, company_id: str, options: dict):
        comps = _components(company_id)
        names: dict[str, int] = {}
        for c in comps.values():
            names[key_of(c['name_en'])] = names.get(key_of(c['name_en']), 0) + 1
        by: dict[str, str] = {}
        for c in comps.values():
            by.setdefault(norm(c['code']), c['code'])
            if names.get(key_of(c['name_en'])) == 1:
                by.setdefault(norm(c['name_en']), c['code'])
            by.setdefault(norm(f"{c['name_en']} ({c['code']})"), c['code'])

        def extra(header: str) -> Col:
            code = by.get(norm(header))
            if code:
                return Col(HEAD + code, header, type='money')
            return Col(UNKNOWN + header, header)
        return extra

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'},
                {'key': 'structure', 'label': 'Structure'}, {'key': 'from', 'label': 'From'}]

    def second_approval(self, company_id: str, rows: list[Checked], options: dict) -> str | None:
        from empora.people.service import people_policy
        if any(r.value.get('backdated') for r in rows if r.status == 'ok'):
            return 'some rows start on or before pay already locked'
        return 'maker-checker is on' if people_policy(company_id)['makerChecker'] else None

    # ------------------------------------------------------------ template

    def template_rows(self, user: AuthUser, options: dict) -> list[list]:
        """The header and one row per (filtered) active employee with their current structure and amounts."""
        from empora.core.clock import npt_today
        from empora.employees.service import units_under
        cid = company_id_of(user)
        today = npt_today()
        qs = Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
        place = Q(employee_assignments__valid__contains=today)
        if options.get('branchId'):
            qs = qs.filter(place & Q(employee_assignments__branch_id=options['branchId']))
        if options.get('orgUnitId'):
            qs = qs.filter(place & Q(employee_assignments__org_unit_id__in=units_under(cid, options['orgUnitId'])))
        if options.get('categoryId'):
            qs = qs.filter(place & Q(employee_assignments__worker_category_id=options['categoryId']))
        if options.get('level'):
            qs = qs.filter(job_level__iexact=options['level'])
        emps = list(qs.distinct().order_by('emp_code').values('id', 'emp_code', 'name_en', 'job_level', 'designation'))
        ids = [e['id'] for e in emps]
        placed = {str(a['employee_id']): a for a in EmployeeAssignment.objects.for_company(cid)
                  .filter(employee_id__in=ids, valid__contains=today)
                  .values('employee_id', branch_name=F('branch__name_en'), unit_name=F('org_unit__name_en'))}
        cur = _current(cid, ids)
        comps = _components(cid)
        if options.get('heads'):
            heads = list(options['heads'])
        else:
            used = {c['code'] for a in cur.values() for c in (a['components'] or [])}
            pool = used or {c for c, v in comps.items() if v['active'] and v['type'] in ('earning', 'deduction')}
            heads = [c for c in pool if c in comps and not comps[c]['formula']]
            heads.sort(key=lambda c: (comps[c]['sort_order'], c))
        names: dict[str, int] = {}
        for c in comps.values():
            names[key_of(c['name_en'])] = names.get(key_of(c['name_en']), 0) + 1
        header = [CODE.label, *[c.label for c in INFO], *[c.label for c in FIXED], *[head_label(comps[h], names) for h in heads]]
        rows = [header]
        for e in emps:
            a = cur.get(str(e['id']))
            p = placed.get(str(e['id']), {})
            frm = a['valid'].lower if a else None
            amounts = (a or {}).get('base_amounts') or {}
            rows.append([e['emp_code'], e['name_en'], p.get('branch_name') or '', p.get('unit_name') or '', e['job_level'] or '',
                         e['designation'] or '', a['structure_code'] if a else '', str(a['version']) if a else '',
                         (bs_iso(frm) if options['dateSystem'] == 'bs' else frm.isoformat()) if frm else '',
                         (a['wage_basis'].capitalize() if a and a['wage_basis'] != 'monthly' else ''),
                         (f"{a['wage_rate']:.2f}" if a and a['wage_rate'] is not None else ''),
                         *[('' if amounts.get(h) is None else str(amounts.get(h))) for h in heads]])
        return rows

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        rows = self.template_rows(user, options)
        cols = [CODE, *INFO, *FIXED]
        lines = ['One row per person, found by the employee code (EID). The sheet lists the people of the filters you chose '
                 'with their current pay.',
                 'Each pay head is a column named as the head (its code works too). A blank amount keeps the current one.',
                 'Heads calculated by a formula (such as SSF) are not taken from the sheet.',
                 'A row that changes nothing is reported as "No change". One row with an issue stops the whole import.',
                 'With maker-checker on, or when a row starts inside pay already locked, another HR or payroll user approves '
                 'the import.']
        widths = [c.width for c in cols] + [14] * (len(rows[0]) - len(cols))
        return [Sheet(self.sheet, rows, widths=widths), instructions(self, cols, options, lines)]

    # ------------------------------------------------------------ check

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        from empora.payroll.serializers import AssignmentIn
        from empora.payroll.services import _assignment_changes, _checked_assignment
        cid = company_id_of(user)
        ds = options['dateSystem']
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        ids = [e['id'] for e in found.values()]
        cur_all = _current(cid, ids)
        through_all = _locked_through(cid, ids)
        structs = _structures(cid)
        by_code = {key_of(s['code']): s for s in structs.values()}
        by_name: dict[str, list] = {}
        for s in structs.values():
            by_name.setdefault(key_of(s['name_en']), []).append(s)
        comps = _components(cid)
        own = str(user.employee_id) if user.employee_id else None
        seen: dict[str, int] = {}
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'name': '', 'structure': r.raw.get('structure', ''), 'from': r.raw.get('from', '')}
            if not code:
                r.issue(CODE, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE, f'"{code}" is not an employee in Empora')
                continue
            r.display['name'] = emp['name_en']
            if code in seen:
                r.issue(CODE, f'"{code}" is in this sheet more than once (rows {seen[code]} and {r.row})')
                continue
            seen[code] = r.row
            eid = r.employee_id = str(emp['id'])
            if own and eid == own:
                r.issue('', 'This is your own salary: another HR or payroll user must set it')
                continue
            cur = cur_all.get(eid)
            # The structure version.
            sv = None
            st = r.text('structure')
            if st:
                s = by_code.get(key_of(st)) or (by_name.get(key_of(st)) or [None])[0]
                if not s:
                    r.issue(FIXED[0], f'"{st}" is not a salary structure in Empora')
                else:
                    vt = r.text('version')
                    if vt:
                        try:
                            sv = s['versions'].get(int(Decimal(vt)))
                        except (ArithmeticError, ValueError):
                            sv = None
                        if sv is None:
                            r.issue(FIXED[1], f'"{vt}" is not a version of {s["code"]}')
                    elif s['versions']:
                        sv = s['versions'][max(s['versions'])]
                    else:
                        r.issue(FIXED[0], f'{s["code"]} has no version yet')
            elif cur:
                sv = {'id': cur['structure_version_id'], 'components': cur['components'] or [], 'version': cur['version']}
                r.display['structure'] = f"{cur['structure_code']} (current)"
            else:
                r.issue(FIXED[0], 'is required: this person has no salary yet')
            # The start.
            start = None
            ft = r.text('from')
            if not ft:
                r.issue(FIXED[2], 'is required')
            else:
                start = None if r.typed('from') else bs_month_start(ft)
                if start is None:
                    try:
                        start = parse_date(ft, typed_number=r.typed('from'), date_system=ds, date1904=r.date1904)
                    except CellError as e:
                        r.issue(FIXED[2], str(e))
            # Wage basis and rate.
            basis = (cur or {}).get('wage_basis') or 'monthly'
            if r.text('wage_basis'):
                try:
                    basis = WAGE(r.text('wage_basis'))
                except CellError as e:
                    r.issue(FIXED[3], str(e))
            rate = None
            if r.text('wage_rate'):
                try:
                    rate = _money_text(parse_money(r.text('wage_rate')))
                except CellError as e:
                    r.issue(FIXED[4], str(e))
            elif cur and cur['wage_rate'] is not None and basis == cur['wage_basis']:
                rate = f"{cur['wage_rate']:.2f}"
            if basis == 'monthly':
                rate = None
            # The heads.
            in_structure = {c['code'] for c in (sv or {}).get('components') or []}
            given: dict[str, str] = {}
            for key, text in r.raw.items():
                if key.startswith(UNKNOWN):
                    r.issue('', f'"{key[len(UNKNOWN):]}" is not a pay head in Empora')
                    continue
                if not key.startswith(HEAD):
                    continue
                hc = key[len(HEAD):]
                comp = comps.get(hc)
                label = comp['name_en'] if comp else hc
                if sv is not None and hc not in in_structure:
                    r.issue(label, f'is not a head of structure {(st or (cur or {}).get("structure_code") or "")}'.rstrip())
                    continue
                if comp and comp['formula']:
                    r.warnings.append(f'{label} is calculated by its formula; the amount in the sheet is not used')
                    continue
                try:
                    given[hc] = _money_text(parse_money(text))
                except CellError as e:
                    r.issue(label, str(e))
            if r.issues or sv is None or start is None:
                continue
            base = {k: v for k, v in ((cur or {}).get('base_amounts') or {}).items() if k in in_structure}
            if basis != 'monthly' and 'BASIC' not in given:
                base.pop('BASIC', None)
            base.update(given)
            b = {'employeeId': eid, 'structureVersionId': str(sv['id']), 'from': start.isoformat(), 'baseAmounts': base,
                 'wageBasis': basis, 'wageRate': rate}
            try:
                b = plain(validate(AssignmentIn, b))
                b['employeeId'], b['structureVersionId'] = str(b['employeeId']), str(b['structureVersionId'])
                _checked_assignment(cid, b)
            except ValidationError as e:
                for iss in e.issues:
                    r.issue(str(iss.get('path') or ''), iss['message'])
                continue
            except HttpError as e:
                r.issue('', e.message[:1].upper() + e.message[1:])
                continue
            if cur and str(cur['structure_version_id']) == b['structureVersionId'] and _amounts_equal(cur['base_amounts'] or {}, base) \
                    and (cur['wage_basis'] or 'monthly') == basis \
                    and ((cur['wage_rate'] is None and rate is None) or (rate is not None and cur['wage_rate'] is not None
                                                                         and Decimal(rate) == cur['wage_rate'])):
                r.unchanged = True
                r.value = {'assignment': b}
                continue
            through = through_all.get(eid)
            backdated = through is not None and start <= through
            if backdated:
                r.warnings.append(f'Starts on or before {through.isoformat()}, inside pay already locked: a second approval is '
                                  'needed, and an arrears run pays or recovers the difference')
            r.changes = [c for c in _assignment_changes(cid, b, through if backdated else None)
                         if c['field'] not in ('backdated',)]
            r.value = {'assignment': b, 'backdated': backdated}
        return rows

    # ------------------------------------------------------------ apply

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.payroll import salary_history
        maker = job.get('createdBy')
        extra = {'importJobId': job['id'], 'reason': options['reason'],
                 **({'requestedBy': maker} if maker and maker != str(user.id) else {})}
        for r in rows:
            if r.status != 'ok':
                continue
            salary_history.write_assignment(r.value['assignment'], user.id, extra)


def csv_text(rows: list[list]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    for r in rows:
        w.writerow(r)
    return buf.getvalue()
