"""
Pay change history from Rigo (docs/rigo-parity EV-4; Rigo's Salary Change events: Initial Pay, Pay Review, Value
Update, Salary Scale Change, Position Change). One row per change: the employee (EID), the date, the salary structure
and the amount of each pay head, with Rigo's event and reason.

- The rows fill each person's salary history before the salary already on file: a row holds from its date until that
  person's next row, or until the salary Empora already has. A row on or after the start of a salary on file is an
  issue (Pay information changes current pay); a row repeating one on file is "No change", so the sheet can be uploaded
  again.
- Amounts are what the row gives: a blank head is not paid in that period. Heads the structure calculates by formula
  are not taken from the sheet.
- All rows or none, like Pay information. Nobody is notified; each person's salary history shows the event and reason.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, HttpError, ValidationError
from empora.core.validation import plain, validate
from empora.db.models import CareerEvent, SalaryAssignment, SalaryStructureVersion

from .base import Checked, employees_by_code, instructions, key_of
from .pay import CODE, HEAD, INFO, UNKNOWN, WAGE, PayKind, _amounts_equal, _components, _money_text, _structures
from .sheets import CellError, Col, bs_month_start, code_text, parse_date, parse_money
from .xlsx import Sheet

COLS = [
    Col('from', 'Effective Date', ('effective date', 'effective from', 'from', 'from date', 'event date', 'date', 'start date'),
        'date', required=True, note='The day that pay started, or a BS month like 2079-04 for its first day'),
    Col('event', 'Event', ('event name', 'salary change', 'change type'), note='e.g. Initial Pay, Pay Review, Value Update'),
    Col('reason', 'Reason', ('event reason',), note='e.g. Annual Increment, Promotion'),
    Col('structure', 'Salary structure', ('structure', 'structure code', 'pay structure'), required=True,
        note="The salary structure's code or name"),
    Col('version', 'Structure version', ('version',), note='Blank: the latest version of that structure', width=10),
    Col('wage_basis', 'Wage basis', ('basis',), note='Monthly (the default), Daily or Hourly', width=10),
    Col('wage_rate', 'Wage rate', ('rate',), note='For a daily or hourly wage: the rate', width=10),
]


class PayHistoryKind(PayKind):
    key = 'pay_history'
    label = 'Pay change history'
    description = 'Past salary changes from Rigo (initial pay, pay reviews, increments) with their dates, before the pay on file.'
    sheet = 'Pay change history'
    group = 'History'

    def parse_options(self, company_id: str, raw: dict) -> dict:
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        return {'dateSystem': ds}

    def option_text(self, options: dict) -> list[str]:
        return ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates']

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return [CODE, INFO[0], *COLS]

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'},
                {'key': 'structure', 'label': 'Structure'}, {'key': 'from', 'label': 'From'}, {'key': 'event', 'label': 'Event'}]

    def second_approval(self, company_id: str, rows: list[Checked], options: dict) -> str | None:
        from empora.people.service import people_policy
        return 'maker-checker is on' if people_policy(company_id)['makerChecker'] else None

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cid = company_id_of(user)
        comps = _components(cid)
        heads = sorted((c for c, v in comps.items() if v['active'] and not v['formula'] and v['type'] in ('earning', 'deduction')),
                       key=lambda c: (comps[c]['sort_order'], c))
        cols = self.columns(cid, options)
        header = [c.label for c in cols] + [comps[h]['name_en'] or h for h in heads]
        lines = ['One row per salary change, in any order: each holds from its date until the person’s next row, or until '
                 'the salary already in Empora.',
                 'Each pay head is a column named as the head (its code works too). A blank amount is not paid in that period.',
                 'Rows on or after the salary already on file are refused: Pay information changes current pay.',
                 'One row with an issue stops the whole import. Uploading the same sheet again changes nothing.']
        return [Sheet(self.sheet, [header], widths=[c.width for c in cols] + [14] * len(heads)),
                instructions(self, cols, options, lines)]

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        from empora.payroll.serializers import AssignmentIn
        from empora.payroll.services import _checked_assignment
        cid = company_id_of(user)
        ds = options['dateSystem']
        today = npt_today()
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        on_file: dict[str, list[dict]] = {}
        for a in (SalaryAssignment.objects.for_company(cid).filter(employee_id__in=[e['id'] for e in found.values()])
                  .values('employee_id', 'valid', 'structure_version_id', 'base_amounts', 'wage_basis', 'wage_rate')):
            on_file.setdefault(str(a['employee_id']), []).append(a)
        structs = _structures(cid)
        by_code = {key_of(s['code']): s for s in structs.values()}
        by_name: dict[str, list] = {}
        for s in structs.values():
            by_name.setdefault(key_of(s['name_en']), []).append(s)
        comps = _components(cid)
        own = str(user.employee_id) if user.employee_id else None
        seen: dict[tuple, int] = {}
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'name': '', 'structure': r.raw.get('structure', ''), 'from': r.raw.get('from', ''),
                         'event': r.raw.get('event', '')}
            if not code:
                r.issue(CODE, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE, f'"{code}" is not an employee in Empora')
                continue
            r.display['name'] = emp['name_en']
            eid = r.employee_id = str(emp['id'])
            if own and eid == own:
                r.issue('', 'This is your own salary: another HR or payroll user must import it')
                continue
            sv = None
            st = r.text('structure')
            s = by_code.get(key_of(st)) or (by_name.get(key_of(st)) or [None])[0] if st else None
            if not st:
                r.issue(COLS[3], 'is required')
            elif not s:
                r.issue(COLS[3], f'"{st}" is not a salary structure in Empora')
            elif r.text('version'):
                try:
                    sv = s['versions'].get(int(Decimal(r.text('version'))))
                except (ArithmeticError, ValueError):
                    sv = None
                if sv is None:
                    r.issue(COLS[4], f'"{r.text("version")}" is not a version of {s["code"]}')
            elif s['versions']:
                sv = s['versions'][max(s['versions'])]
            else:
                r.issue(COLS[3], f'{s["code"]} has no version yet')
            start = None
            ft = r.text('from')
            if not ft:
                r.issue(COLS[0], 'is required')
            else:
                start = None if r.typed('from') else bs_month_start(ft)
                if start is None:
                    try:
                        start = parse_date(ft, typed_number=r.typed('from'), date_system=ds, date1904=r.date1904)
                    except CellError as e:
                        r.issue(COLS[0], str(e))
            if start is not None:
                if start > today:
                    r.issue(COLS[0], 'is after today: Pay information sets pay from a coming date')
                if (eid, start) in seen:
                    r.issue('', f'{code} has another row on this date (row {seen[(eid, start)]})')
                seen.setdefault((eid, start), r.row)
            basis = 'monthly'
            if r.text('wage_basis'):
                try:
                    basis = WAGE(r.text('wage_basis'))
                except CellError as e:
                    r.issue(COLS[5], str(e))
            rate = None
            if r.text('wage_rate'):
                try:
                    rate = _money_text(parse_money(r.text('wage_rate')))
                except CellError as e:
                    r.issue(COLS[6], str(e))
            if basis == 'monthly':
                rate = None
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
                    r.issue(label, f'is not a head of structure {st}')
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
            b = {'employeeId': eid, 'structureVersionId': str(sv['id']), 'from': start.isoformat(), 'baseAmounts': given,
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
            same = None
            for a in on_file.get(eid, []):
                lo, hi = a['valid'].lower, a['valid'].upper
                if lo == start:
                    same = a
                    break
                if (lo is None or lo < start) and (hi is None or hi > start):
                    r.issue(COLS[0], f'falls inside the salary on file from {lo.isoformat() if lo else "the start"}: pay history '
                                     'goes before the salary already in Empora')
                    break
            if r.issues:
                continue
            note = {'event': r.text('event')[:80] or None, 'reason': r.text('reason')[:200] or None}
            if same is not None:
                if str(same['structure_version_id']) == b['structureVersionId'] and _amounts_equal(same['base_amounts'] or {}, given) \
                        and (same['wage_basis'] or 'monthly') == basis:
                    r.unchanged = True
                    r.value = {'assignment': b, **note}
                    continue
                r.issue(COLS[0], f'a different salary from {start.isoformat()} is already on file; correct it on Payroll › '
                                 'Employee salaries')
                continue
            r.changes = [{'field': 'from', 'label': 'From', 'from': None, 'to': start.isoformat()},
                         {'field': 'structure', 'label': 'Structure', 'from': None, 'to': f"{s['code']} v{sv['version']}"},
                         *[{'field': hc, 'label': (comps.get(hc) or {}).get('name_en') or hc, 'from': None, 'to': v}
                           for hc, v in given.items()]]
            r.value = {'assignment': b, **note}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.payroll.salary_history import protect_amounts
        cid = company_id_of(user)
        ok = [r for r in rows if r.status == 'ok']
        by_emp: dict[str, list[Checked]] = {}
        for r in ok:
            by_emp.setdefault(r.employee_id, []).append(r)
        for eid, rs in by_emp.items():
            rs.sort(key=lambda r: r.value['assignment']['from'])
            starts = sorted({v.lower for v in SalaryAssignment.objects.for_company(cid).filter(employee_id=eid)
                             .values_list('valid', flat=True) if v.lower is not None}
                            | {date.fromisoformat(r.value['assignment']['from']) for r in rs})
            for r in rs:
                b = r.value['assignment']
                start = date.fromisoformat(b['from'])
                end = next((x for x in starts if x > start), None)
                SalaryAssignment.objects.create(employee_id=eid, structure_version_id=b['structureVersionId'],
                                                valid=DateRange(start, end), base_amounts=b['baseAmounts'], created_by_id=user.id,
                                                wage_basis=b.get('wageBasis') or 'monthly', wage_rate=b.get('wageRate'))
                (SalaryStructureVersion.objects.for_company(cid).filter(pk=b['structureVersionId'], frozen_at__isnull=True)
                 .update(frozen_at=Now()))
                audit('create', 'salary_assignment', actor_id=user.id, row_id=eid,
                      after={'employeeId': eid, 'structureVersionId': b['structureVersionId'], 'from': b['from'],
                             'to': end.isoformat() if end else None, 'baseAmounts': protect_amounts(eid, b['baseAmounts']),
                             'history': True, 'importJobId': job['id'], 'reason': r.value.get('reason'),
                             'event': r.value.get('event')})
                det = {'event': r.value.get('event') or 'Pay Review', 'importJobId': job['id']}
                if r.value.get('reason'):
                    det['reason'] = r.value['reason']
                CareerEvent.objects.create(company_id=cid, employee_id=eid, kind=CareerEvent.Kind.SALARY_REVISION, effective_date=start,
                                           details=det, status=CareerEvent.Status.APPLIED, applied_at=Now(), created_by_id=user.id)

