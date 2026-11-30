"""
Employee Family from Rigo (docs/rigo-parity EV-4): one row per family member, into the profile's family section.

- A member is found by employee, relation and name: a row for someone already recorded updates them, a new one is
  added, and members the sheet does not name are kept. The same sheet uploaded again changes nothing.
- The section's own rules apply to each person's whole list (at most 20 members; nominees' shares add up to 100%). A
  person with a single nominee and no share gets 100%.
- Written as an HR edit of the profile is (field history, source "import"); nobody is notified.
- CH-10: nationality, citizenship and national ID numbers (kept encrypted, shown masked), health insurance, a note, and a
  nominee's address (Rigo's Nominee report: province, district, local body, ward, house number and locality).
"""
from __future__ import annotations

from datetime import date

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import ValidationError
from empora.people.profile import mask, parse_section, read_profile

from .base import Checked, Kind, employees_by_code, instructions, key_of
from .sheets import CellError, Col, choice, code_text, parse_bool, parse_date, parse_money
from .xlsx import Sheet

RELATION = choice({
    'spouse': 'spouse', 'husband': 'spouse', 'wife': 'spouse', 'father': 'father', 'mother': 'mother', 'son': 'son',
    'daughter': 'daughter', 'sibling': 'sibling', 'brother': 'brother', 'sister': 'sister', 'father in law': 'father_in_law',
    'father_in_law': 'father_in_law', 'mother in law': 'mother_in_law', 'mother_in_law': 'mother_in_law',
    'grandfather': 'grandfather', 'grand father': 'grandfather', 'grandmother': 'grandmother', 'grand mother': 'grandmother',
    'other': 'other', 'others': 'other',
}, 'Spouse (Husband or Wife), Father, Mother, Son, Daughter, Sibling, Brother, Sister, Father in law, Mother in law, '
   'Grandfather, Grandmother or Other')
RELATION_LABEL = {'spouse': 'Spouse', 'father': 'Father', 'mother': 'Mother', 'son': 'Son', 'daughter': 'Daughter',
                  'sibling': 'Sibling', 'brother': 'Brother', 'sister': 'Sister', 'father_in_law': 'Father in law', 'mother_in_law': 'Mother in law',
                  'grandfather': 'Grandfather', 'grandmother': 'Grandmother', 'other': 'Other'}

CODE = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code'), 'code', required=True,
           note="The employee code (Rigo's employee ID)", width=12)


def columns(options: dict) -> list[Col]:
    d = 'A BS date, YYYY-MM-DD' if options.get('dateSystem') == 'bs' else 'An AD date, YYYY-MM-DD'
    return [
        CODE,
        Col('employee', 'Employee Name', ('employee name',), info=True, width=28),
        Col('name', 'Name', ('member name', 'family member', 'family member name', 'full name', 'name of member'), required=True,
            note="The family member's full name", width=28),
        Col('relation', 'Relation', ('relationship', 'relation with employee'), required=True,
            note='Spouse, Husband, Wife, Father, Mother, Son, Daughter, Sibling, Brother, Sister, Father in law, Mother in law, '
                 'Grandfather, Grandmother or Other'),
        Col('dob', 'Date of Birth', ('dob', 'birth date', 'date of birth'), 'date', note=d),
        Col('occupation', 'Occupation', ('profession',)),
        Col('phone', 'Contact Number', ('phone', 'mobile', 'mobile no', 'phone no', 'contact no')),
        Col('dependent', 'Dependent', ('is dependent', 'dependant'), 'bool', note='Yes or No (the default)'),
        Col('nominee', 'Nominee', ('is nominee',), 'bool', note='Yes or No (the default)'),
        Col('share', 'Nominee share (%)', ('nominee share', 'share', 'share percent'), 'percent',
            note="A nominee's share; a single nominee gets 100%"),
        Col('nationality', 'Nationality', ('country',)),
        Col('citizenship_no', 'Citizenship No', ('citizenship number', 'citizenship'), secret=True, note='Kept encrypted'),
        Col('national_id', 'National ID No', ('national id', 'nid', 'nid no', 'national id number'), secret=True,
            note='Kept encrypted'),
        Col('insurance', 'Health Insurance', ('eligible for health insurance', 'insurance', 'health insurance eligible'), 'bool',
            note='Yes or No (the default): eligible for health insurance'),
        Col('note', 'Note', ('remarks', 'remark')),
        *[Col(k, lbl, aliases, note="A nominee's address") for k, lbl, aliases in NOMINEE_ADDRESS],
    ]


# A nominee's address, with the column names of Rigo's Nominee report.
NOMINEE_ADDRESS = (
    ('nominee_province', 'Province', ('nominee province',)),
    ('nominee_district', 'District', ('nominee district',)),
    ('nominee_local_body', 'Local Body', ('local body', 'nominee local body', 'municipality')),
    ('nominee_ward', 'Ward No', ('ward', 'ward no', 'ward number', 'nominee ward')),
    ('nominee_locality', 'House Number and Locality', ('house number and locality', 'locality', 'house no locality', 'address')),
)
NOMINEE_KEYS = {'nominee_province': 'province', 'nominee_district': 'district', 'nominee_local_body': 'municipality',
                'nominee_locality': 'street'}


def _member_key(m: dict) -> tuple[str, str]:
    return (m['relation'], key_of(m['name']))


class FamilyKind(Kind):
    key = 'family'
    label = 'Employee family'
    description = 'Family members and nominees from Rigo, into each person’s profile.'
    sheet = 'Family'
    group = 'History'

    def parse_options(self, company_id: str, raw: dict) -> dict:
        from empora.core.errors import BadRequestError
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        return {'dateSystem': ds}

    def option_text(self, options: dict) -> list[str]:
        return ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates']

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return columns(options)

    def secret_keys(self) -> set[str]:
        return {'citizenship_no', 'national_id'}

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'employee', 'label': 'Employee'},
                {'key': 'name', 'label': 'Family member'}, {'key': 'relation', 'label': 'Relation'}]

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = columns(options)
        lines = ['One row per family member. A member already recorded (same employee, relation and name) is updated; '
                 'members the sheet does not name are kept.',
                 "Nominees' shares add up to 100% for each person; a single nominee needs no share."]
        return [Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols]),
                instructions(self, cols, options, lines)]

    def read_member(self, r: Checked, options: dict) -> dict | None:
        m: dict = {}
        name = r.text('name').strip()
        if not name:
            r.issue('Name', 'is required')
        m['name'] = name[:120]
        if not r.text('relation'):
            r.issue('Relation', 'is required')
        else:
            try:
                m['relation'] = RELATION(r.text('relation'))
            except CellError as e:
                r.issue('Relation', str(e))
        if r.text('dob'):
            try:
                d = parse_date(r.text('dob'), typed_number=r.typed('dob'), date_system=options['dateSystem'], date1904=r.date1904)
                m['dob'] = d.isoformat()
            except CellError as e:
                r.issue('Date of Birth', str(e))
        for k, field in (('occupation', 'occupation'), ('phone', 'phone'), ('nationality', 'nationality'), ('note', 'note'),
                         ('citizenship_no', 'citizenshipNo'), ('national_id', 'nationalId')):
            if r.text(k):
                m[field] = r.text(k).strip()
        addr = {a: r.text(k).strip() for k, a in NOMINEE_KEYS.items() if r.text(k)}
        if r.text('nominee_ward'):
            try:
                addr['ward'] = int(parse_money(r.text('nominee_ward')))
            except (CellError, ValueError):
                r.issue('Ward No', 'must be a number')
        if addr:
            m['nomineeAddress'] = addr
        for k, field in (('dependent', 'isDependent'), ('nominee', 'isNominee'), ('insurance', 'insuranceEligible')):
            if r.text(k):
                try:
                    m[field] = parse_bool(r.text(k))
                except CellError as e:
                    r.issue({'insurance': 'Health Insurance'}.get(k, k.capitalize()), str(e))
        if r.text('share'):
            try:
                m['nomineeShare'] = float(parse_money(r.text('share').rstrip('%')))
            except CellError as e:
                r.issue('Nominee share (%)', str(e))
        return None if r.issues else m

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        by_emp: dict[str, list[Checked]] = {}
        seen: dict[tuple, int] = {}
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'employee': '', 'name': r.raw.get('name', ''), 'relation': r.raw.get('relation', '')}
            if not code:
                r.issue(CODE, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE, f'"{code}" is not an employee in Empora')
                continue
            r.display['employee'] = emp['name_en']
            r.employee_id = str(emp['id'])
            m = self.read_member(r, options)
            if m is None:
                continue
            k = (r.employee_id, *_member_key(m))
            if k in seen:
                r.issue('', f'{m["name"]} ({RELATION_LABEL[m["relation"]]}) is in this sheet twice for {code} (row {seen[k]})')
                continue
            seen[k] = r.row
            r.value = {'member': m}
            by_emp.setdefault(r.employee_id, []).append(r)
        for eid, rs in by_emp.items():
            current = read_profile(eid)['family']['members']
            merged = [dict(m) for m in current]
            index = {_member_key(m): i for i, m in enumerate(merged)}
            for r in rs:
                m = r.value['member']
                i = index.get(_member_key(m))
                if i is None:
                    index[_member_key(m)] = len(merged)
                    merged.append({'isDependent': False, 'isNominee': False, 'nomineeShare': None, 'dob': None, 'occupation': None,
                                   'phone': None, 'insuranceEligible': False, **m})
                    r.changes = [{'field': 'member', 'label': 'Family member', 'from': None,
                                  'to': f"{m['name']} ({RELATION_LABEL[m['relation']]})"}]
                else:
                    old = merged[i]
                    new = {**old, **m}
                    if old.get('nomineeAddress') and m.get('nomineeAddress'):
                        new['nomineeAddress'] = {**old['nomineeAddress'], **m['nomineeAddress']}
                    r.changes = [{'field': f, 'label': lbl, 'from': _shown(old.get(f)), 'to': _shown(new.get(f))}
                                 for f, lbl in FAMILY_FIELDS if _shown(old.get(f)) != _shown(new.get(f))]
                    # ID numbers: the record shows them masked; a sheet number that is the same once masked is the same.
                    for f, lbl in (('citizenshipNo', 'Citizenship No'), ('nationalId', 'National ID No')):
                        if m.get(f) and mask(m[f]) != old.get(f):
                            r.changes.append({'field': f, 'label': lbl, 'from': old.get(f), 'to': mask(m[f])})
                    merged[i] = new
                    if not r.changes:
                        r.unchanged = True
            nominees = [m for m in merged if m.get('isNominee')]
            if len(nominees) == 1 and not nominees[0].get('nomineeShare'):
                nominees[0]['nomineeShare'] = 100
            for m in merged:
                if not m.get('isNominee'):
                    m['nomineeShare'] = None
            for r in rs:
                m = r.value['member']
                if m.get('nomineeAddress') and not next((x for x in merged if _member_key(x) == _member_key(m)), {}).get('isNominee'):
                    r.warnings.append('The address is kept only for a nominee; mark this member as a nominee to keep it')
            try:
                _, value = parse_section('family', {'members': [{k: v for k, v in m.items() if v is not None or k in ('dob',)}
                                                                for m in merged]})
            except ValidationError as e:
                msg = '; '.join(sorted({str(i['message']) for i in e.issues}))
                for r in rs:
                    r.unchanged = False
                    r.issue('', f'The family of {r.display["emp_code"]} cannot be saved this way: {msg}')
                continue
            for r in rs:
                r.value = {**r.value, 'family': value}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.profile import apply_section
        cid = company_id_of(user)
        done: set[str] = set()
        for r in rows:
            if r.status != 'ok' or r.employee_id in done:
                continue
            done.add(r.employee_id)
            apply_section(company_id=cid, employee_id=r.employee_id, section='family', value=r.value['family'], actor_id=user.id,
                          source='import', ref_id=job['id'])


FAMILY_FIELDS = (('dob', 'Date of birth'), ('occupation', 'Occupation'), ('phone', 'Phone'), ('isDependent', 'Dependent'),
                 ('isNominee', 'Nominee'), ('nomineeShare', 'Share'), ('nationality', 'Nationality'),
                 ('insuranceEligible', 'Health insurance'), ('note', 'Note'), ('nomineeAddress', 'Nominee address'))


def _shown(v) -> str | None:
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        return 'Yes' if v else 'No'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        from empora.people.profile import display
        return display('nomineeAddress', v)
    return str(v)
