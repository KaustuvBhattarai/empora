"""
Employee address (docs/rigo-parity CH-10): the permanent and current address, personal e-mail and phone, address type,
geo location and preferred address for correspondence of people already in Empora, with the column names of Rigo's
Address Report (Province, District, Local Body, Ward no., House No. / Locality, under Permanent and Current).

- Rows are found by employee code. A blank cell keeps what is on file; an address is merged field by field.
- Local body and ward are kept as given (Rigo is the source of truth). A district outside its province, a local body
  not in its district or a ward beyond the local body's wards is a warning, not an issue (engines.nepal_divisions).
- Written as an HR edit of the profile's contact section is (field history, source "import"); nobody is notified.
"""
from __future__ import annotations

from engines.nepal_divisions import province_of, wards_of

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import ValidationError
from empora.people.profile import diff_section, parse_section, read_profile

from .base import Checked, Kind, employees_by_code, instructions
from .sheets import CellError, Col, choice, code_text, parse_money
from .xlsx import Sheet

CODE = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code'), 'code', required=True,
           note="The employee code (Rigo's employee ID) of someone already in Empora", width=12)
PARTS = (('country', 'Country', ('country',)), ('province', 'Province', ('province',)), ('district', 'District', ('district',)),
         ('municipality', 'Local Body', ('local body', 'municipality', 'local level')),
         ('ward', 'Ward No', ('ward', 'ward no', 'ward number')),
         ('street', 'House No / Locality', ('house no locality', 'house number and locality', 'locality', 'house no', 'tole')),
         ('street2', 'Locality 2', ('locality 2', 'second locality')))
# Rigo's HR master field names are "Address.P.Province" and "Address.C.Province".
SIDES = (('permanent', 'Permanent', 'P', 'permanentAddress'), ('current', 'Current', 'C', 'temporaryAddress'))
ADDRESS_TYPE = choice({'i own the house': 'own', 'own': 'own', 'my family owns the house': 'family', 'family': 'family',
                       'the house is on rent': 'rent', 'rent': 'rent', 'rented': 'rent'},
                      'I own the house, My family owns the house or The house is on rent')
CORRESPONDENCE = choice({'permanent address': 'permanent', 'permanent': 'permanent', 'current address': 'current',
                         'current': 'current', 'temporary': 'current', 'temporary address': 'current'},
                        'Permanent Address or Current Address')


def _cols() -> list[Col]:
    out = [CODE, Col('employee', 'Employee Name', ('employee name', 'name'), info=True, width=28),
           Col('personal_email', 'Personal Email', ('personal e mail', 'email personal')),
           Col('personal_phone', 'Personal Phone', ('personal mobile', 'personal mobile number', 'mobile'))]
    for side, label, letter, _ in SIDES:
        alt = ('temporary',) if side == 'current' else ()
        for part, plabel, aliases in PARTS:
            names = [f'{label} {a}' for a in aliases] + [f'address {letter} {a}' for a in aliases] + \
                    [f'{label} address {a}' for a in aliases] + [f'{t} {a}' for t in alt for a in aliases]
            out.append(Col(f'{side}_{part}', f'{label} {plabel}', tuple(names), width=16))
    out += [Col('address_type', 'Current Address Type', ('address type',),
                note='I own the house, My family owns the house or The house is on rent'),
            Col('geo_location', 'Geo Location', ('geo location', 'location', 'lat long', 'coordinates'),
                note='Latitude,longitude, e.g. 27.7172,85.3240'),
            Col('correspondence', 'Preferred Address to Correspondence', ('preferred address', 'correspondence address'),
                note='Permanent Address or Current Address')]
    return out


class AddressKind(Kind):
    key = 'address'
    label = 'Employee address'
    description = 'Permanent and current address, personal e-mail and phone of people already in Empora.'
    sheet = 'Address'

    def parse_options(self, company_id: str, raw: dict) -> dict:
        return {}

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return _cols()

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'employee', 'label': 'Employee'}]

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = _cols()
        lines = ['One row per person, found by the employee code (EID). A blank cell keeps what Empora has.',
                 'Local body and ward are kept as written; a district, local body or ward that does not match Nepal’s '
                 'list is shown as a warning.']
        return [Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols]),
                instructions(self, cols, options, lines)]

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        seen: dict[str, int] = {}
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'employee': ''}
            if not code:
                r.issue(CODE, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE, f'"{code}" is not an employee in Empora')
                continue
            r.display['employee'] = emp['name_en']
            if code in seen:
                r.issue(CODE, f'"{code}" is in this sheet more than once (rows {seen[code]} and {r.row})')
                continue
            seen[code] = r.row
            r.employee_id = str(emp['id'])
            self._row(r)
        return rows

    def _row(self, r: Checked) -> None:
        current = read_profile(r.employee_id)['contact']
        value: dict = {}
        for k, out in (('personal_email', 'personalEmail'), ('personal_phone', 'personalPhone')):
            if r.text(k):
                value[out] = r.text(k).strip()
        for side, label, _, out in SIDES:
            given = {}
            for part, plabel, _ in PARTS:
                t = r.text(f'{side}_{part}').strip()
                if not t:
                    continue
                if part == 'ward':
                    try:
                        given['ward'] = int(parse_money(t))
                    except (CellError, ValueError):
                        r.issue(f'{label} {plabel}', 'must be a number')
                        continue
                else:
                    given[part] = t
            if given:
                a = {**(current.get(out) or {}), **given}
                value[out] = a
                self._warn(r, label, a)
        for k, out, parse in (('address_type', 'addressType', ADDRESS_TYPE), ('correspondence', 'correspondence', CORRESPONDENCE)):
            if r.text(k):
                try:
                    value[out] = parse(r.text(k))
                except CellError as e:
                    r.issue({'address_type': 'Current Address Type'}.get(k, 'Preferred Address to Correspondence'), str(e))
        if r.text('geo_location'):
            value['geoLocation'] = r.text('geo_location').strip()
        if r.issues:
            return
        if not value:
            r.unchanged = True
            return
        try:
            _, value = parse_section('contact', value)
        except ValidationError as e:
            for i in e.issues:
                r.issue('', f"{i.get('path') or 'Address'}: {i['message']}")
            return
        r.changes = diff_section(r.employee_id, 'contact', value)
        r.unchanged = not r.changes
        r.value = {'contact': value}

    @staticmethod
    def _warn(r: Checked, label: str, a: dict) -> None:
        district, body = a.get('district'), a.get('municipality')
        prov = province_of(district) if district else None
        if district and not prov:
            r.warnings.append(f'{label} district "{district}" is not one of Nepal’s 77 districts; it is kept as given')
        elif prov and a.get('province') and prov.lower() != str(a['province']).strip().lower():
            r.warnings.append(f'{label} district {district} is in {prov} province, not {a["province"]}; kept as given')
        if prov and body:
            wards = wards_of(district, body)
            if wards is None:
                r.warnings.append(f'{label} local body "{body}" is not in {district} district’s list; it is kept as given')
            elif a.get('ward') and a['ward'] > wards:
                r.warnings.append(f'{label} ward {a["ward"]} is more than the {wards} wards of {body}; it is kept as given')

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.profile import apply_section
        cid = company_id_of(user)
        for r in rows:
            if r.status != 'ok':
                continue
            apply_section(company_id=cid, employee_id=r.employee_id, section='contact', value=r.value['contact'], actor_id=user.id,
                          source='import', ref_id=job['id'])
