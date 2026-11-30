"""
Education, training and reference records from Rigo (docs/rigo-parity CH-11): the rows of Rigo's Employee Education,
Employee Trainings and Employee Reference reports, one record per row.

- Education and references go into each person's profile section (field history, source "import"). A record is found
  by employee and its key (level, degree and institution; a reference by its name): a row for a record already there
  updates it, a new one is added, and records the sheet does not name are kept. The same sheet again changes nothing.
- A training becomes a completed enrolment on an external course of that name and provider (as on the record's
  Learning list); one already recorded is left as it is.
- Rigo's report names its columns (EID, Name of the degree, Qualification level, Faculty, Institution name, University
  or board, Country, Pass year/month, Grade, Major subjects; Training name, Year, Start date, Duration (days),
  Institution name, Country; Referrer Name, Organization, Referrer Postion, Referrer Phone, Referrer Email); EID is the
  employee code.
"""
from __future__ import annotations

import re
from datetime import date

from engines.bs_calendar import BS_MONTH_NAMES_EN, BsDate, BsRangeError, bs_to_ad

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, ValidationError
from empora.people.profile import parse_section, read_profile

from .base import Checked, Kind, employees_by_code, instructions, key_of
from .sheets import CellError, Col, code_text, norm, parse_date, parse_money
from .xlsx import Sheet

CODE = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code'), 'code', required=True,
           note="The employee code (Rigo's employee ID)", width=12)
NAME = Col('employee', 'Employee Name', ('employee name', 'employee'), info=True, width=28)

# Rigo's qualification levels (a master list with several spellings) and Empora's.
LEVEL = {
    'phd': 'phd', 'ph d': 'phd', 'doctorate': 'phd', 'mphil': 'mphil', 'mphill': 'mphil', 'm phil': 'mphil',
    'master': 'master', 'masters': 'master', 'post graduates': 'master', 'post graduate': 'master',
    'post graduates master': 'master', 'master s': 'master', 'master s degree': 'master',
    'graduates': 'bachelor', 'graduate': 'bachelor', 'bachelor': 'bachelor', 'bachelors': 'bachelor', 'bachelor s': 'bachelor',
    'bachelor s degree': 'bachelor', 'bachelors degree': 'bachelor', 'bachelor s dergee': 'bachelor',
    'graduates bachelor s degree': 'bachelor', 'diploma': 'diploma', 'undergraduates': 'plus_two', 'undergraduate': 'plus_two',
    'intermediate': 'plus_two', '10 2': 'plus_two', 'plus two': 'plus_two', '2': 'plus_two', 'higher secondary': 'plus_two',
    'see': 'see', 'slc': 'see', 'see slc': 'see', '10th': 'see', 'high school': 'see', 'school level': 'school',
    'school': 'school', 'vocational': 'vocational', 'professional': 'professional', 'literate': 'literate',
    'iliterate': 'illiterate', 'illiterate': 'illiterate', 'other': 'other', 'others': 'other',
}
AD_MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november',
             'december')
# BS month names as Rigo and people spell them.
BS_MONTHS = {norm(n): i + 1 for i, n in enumerate(BS_MONTH_NAMES_EN)}
BS_MONTHS.update({'baisakh': 1, 'baishakh': 1, 'jestha': 2, 'jeth': 2, 'asar': 3, 'ashadh': 3, 'asadh': 3, 'shrawan': 4,
                  'saun': 4, 'bhadra': 5, 'bhadau': 5, 'ashwin': 6, 'asoj': 6, 'kartik': 7, 'mangsir': 8, 'poush': 9,
                  'push': 9, 'magh': 10, 'falgun': 11, 'phalgun': 11, 'chaitra': 12, 'chait': 12})


def passed_on(text: str) -> tuple[int, int | None]:
    """'2015', '2015/06', 'June 2015', '2072 Asar' or '2072-03' as the AD year and month passed. A year from 2040
    or a BS month name is a BS date, turned into AD (its month's first day)."""
    t = norm(text)
    year = next((int(y) for y in re.findall(r'\b(\d{4})\b', t)), None)
    if not year:
        raise CellError('must be a year, with the month if known (2015/06, June 2015 or 2072 Asar)')
    rest = re.sub(r'\b\d{4}\b', ' ', t)
    month, bs = None, year >= 2040
    for w in rest.split():
        if w.isdigit() and 1 <= int(w) <= 12:
            month = int(w)
        elif w in BS_MONTHS:
            month, bs = BS_MONTHS[w], True
        elif w in AD_MONTHS or w in [m[:3] for m in AD_MONTHS]:
            month = next(i + 1 for i, m in enumerate(AD_MONTHS) if m.startswith(w[:3]))
    if bs:
        try:
            ad = date.fromisoformat(bs_to_ad(BsDate(year, month or 1, 1)))
        except BsRangeError as e:
            raise CellError('is not a date the Nepali calendar has') from e
        return ad.year, ad.month if month else None
    if not 1950 <= year <= 2200:
        raise CellError('must be a year from 1950')
    return year, month


def grade_of(text: str) -> tuple[str | None, str]:
    """'72%' or '72 %' -> percent; 'GPA 3.6', '3.6' (up to 4) -> GPA; anything else (a division) stays as written."""
    t = text.strip()
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*%', t)
    if m:
        return 'percent', m[1]
    m = re.fullmatch(r'(?i:gpa|cgpa)?\s*:?\s*(\d(?:\.\d+)?)', t)
    if m and float(m[1]) <= 4:
        return 'gpa', m[1]
    return None, t[:40]


class _ListKind(Kind):
    """Rows into one list section of the profile, merged by a key."""
    section = ''
    group = 'History'
    record = 'record'

    def columns(self, company_id: str, options: dict) -> list[Col]:
        raise NotImplementedError

    def read_item(self, r: Checked, options: dict) -> dict | None:
        raise NotImplementedError

    def item_key(self, x: dict) -> tuple:
        raise NotImplementedError

    def item_text(self, x: dict) -> str:
        raise NotImplementedError

    FIELDS: tuple = ()

    def secret_keys(self) -> set[str]:
        return set()

    def lines(self) -> list[str]:
        return [f'One row per {self.record}. A {self.record} already recorded is updated; the ones the sheet does not name '
                'are kept.']

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = self.columns(company_id_of(user), options)
        return [Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols]),
                instructions(self, cols, options, self.lines())]

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        by_emp: dict[str, list[Checked]] = {}
        seen: dict[tuple, int] = {}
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
            r.employee_id = str(emp['id'])
            x = self.read_item(r, options)
            if x is None:
                continue
            r.display['record'] = self.item_text(x)
            k = (r.employee_id, *self.item_key(x))
            if k in seen:
                r.issue('', f'{self.item_text(x)} is in this sheet twice for {code} (row {seen[k]})')
                continue
            seen[k] = r.row
            r.value = {'item': x}
            by_emp.setdefault(r.employee_id, []).append(r)
        for eid, rs in by_emp.items():
            merged = [dict(x) for x in read_profile(eid)[self.section]['items']]
            index = {self.item_key(x): i for i, x in enumerate(merged)}
            for r in rs:
                x = r.value['item']
                i = index.get(self.item_key(x))
                if i is None:
                    index[self.item_key(x)] = len(merged)
                    merged.append(x)
                    r.changes = [{'field': 'record', 'label': self.label, 'from': None, 'to': self.item_text(x)}]
                    continue
                old, new = merged[i], {**merged[i], **x}
                r.changes = [{'field': f, 'label': lbl, 'from': _shown(old.get(f)), 'to': _shown(new.get(f))}
                             for f, lbl in self.FIELDS if _shown(old.get(f)) != _shown(new.get(f))]
                merged[i] = new
                r.unchanged = not r.changes
            try:
                _, value = parse_section(self.section, {'items': [{k: v for k, v in x.items() if v is not None}
                                                                  for x in merged]})
            except ValidationError as e:
                msg = '; '.join(sorted({str(i['message']) for i in e.issues}))
                for r in rs:
                    r.unchanged = False
                    r.issue('', f'The records of {r.display["emp_code"]} cannot be saved this way: {msg}')
                continue
            for r in rs:
                r.value = {**r.value, 'list': value}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.profile import apply_section
        cid = company_id_of(user)
        done: set[str] = set()
        for r in rows:
            if r.status != 'ok' or r.employee_id in done:
                continue
            done.add(r.employee_id)
            apply_section(company_id=cid, employee_id=r.employee_id, section=self.section, value=r.value['list'],
                          actor_id=user.id, source='import', ref_id=job['id'])


def _shown(v) -> str | None:
    return None if v is None or v == '' else str(v)


class EducationKind(_ListKind):
    key = 'education'
    label = 'Employee education'
    description = "Qualifications from Rigo's Employee Education report, into each person's profile."
    sheet = 'Education'
    section = 'education'
    record = 'qualification'
    FIELDS = (('level', 'Qualification level'), ('faculty', 'Faculty'), ('board', 'University or board'),
              ('country', 'Country'), ('endYear', 'Pass year'), ('passedMonth', 'Pass month'), ('result', 'Grade'),
              ('gradeType', 'Grade type'), ('majorSubjects', 'Major subjects'))

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return [
            CODE, NAME,
            Col('degree', 'Name of the degree', ('degree', 'degree name', 'name of degree', 'course'), note='e.g. BBS, BE Civil'),
            Col('level', 'Qualification level', ('level', 'education level', 'level name', 'qualification'), required=True,
                note="Rigo's level: PhD, MPhil, Master, Bachelor's Degree, Diploma, Intermediate, 10+2, 10th, School Level, "
                     'Vocational, Professional, Literate or Illiterate'),
            Col('faculty', 'Faculty', ('stream',)),
            Col('institution', 'Institution name', ('institution', 'college', 'school', 'institute'), required=True),
            Col('board', 'University or board', ('university', 'board', 'university board')),
            Col('country', 'Country', ('education country',)),
            Col('passed', 'Pass year/month', ('pass year month', 'passed year', 'pass year', 'passed year month', 'passedyear'),
                note='The year, with the month if known: 2015/06, June 2015 or 2072 Asar (a BS year is turned into AD)'),
            Col('grade', 'Grade', ('percentage', 'result', 'gpa', 'division'), note='72% or a GPA such as 3.6'),
            Col('subjects', 'Major subjects', ('major subject', 'subjects')),
        ]

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'employee', 'label': 'Employee'},
                {'key': 'record', 'label': 'Qualification'}]

    def read_item(self, r: Checked, options: dict) -> dict | None:
        x: dict = {'degree': r.text('degree').strip()[:120] or None, 'institution': r.text('institution').strip()[:160]}
        if not x['institution']:
            r.issue('Institution name', 'is required')
        lv = norm(r.text('level'))
        if not lv:
            r.issue('Qualification level', 'is required')
        else:
            x['level'] = LEVEL.get(lv) or LEVEL.get(lv.replace(' ', '')) or 'other'
            if x['level'] == 'other' and lv not in ('other', 'others'):
                r.warnings.append(f'Qualification level "{r.text("level").strip()}" is kept as Other')
                x['degree'] = x['degree'] or r.text('level').strip()[:120]
        for k, f, n in (('faculty', 'faculty', 120), ('board', 'board', 160), ('country', 'country', 80),
                        ('subjects', 'majorSubjects', 500)):
            if r.text(k).strip():
                x[f] = r.text(k).strip()[:n]
        if r.text('passed').strip():
            try:
                x['endYear'], month = passed_on(r.text('passed'))
                if month:
                    x['passedMonth'] = month
            except CellError as e:
                r.issue('Pass year/month', str(e))
        if r.text('grade').strip():
            kind, val = grade_of(r.text('grade'))
            x['result'] = val
            if kind:
                x['gradeType'] = kind
        return None if r.issues else x

    def item_key(self, x: dict) -> tuple:
        return (x.get('level'), key_of(x.get('degree')), key_of(x.get('institution')))

    def item_text(self, x: dict) -> str:
        return ', '.join(v for v in (x.get('degree'), x.get('institution')) if v)


class ReferenceKind(_ListKind):
    key = 'references'
    label = 'Employee references'
    description = "References from Rigo's Employee Reference report, into each person's profile."
    sheet = 'References'
    section = 'references'
    record = 'reference'
    FIELDS = (('organisation', 'Organisation'), ('jobTitle', 'Position'), ('phone', 'Phone'), ('email', 'Email'))

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return [
            CODE, NAME,
            Col('name', 'Referrer Name', ('reference name', 'referee name', 'name', 'person name'), required=True),
            Col('organisation', 'Organization', ('organisation', 'referrer organization', 'company')),
            Col('referrer_position', 'Referrer Position', ('referrer postion', 'referrer job title', 'referrer designation')),
            Col('phone', 'Referrer Phone', ('phone', 'mobile', 'contact number')),
            Col('email', 'Referrer Email', ('email',)),
        ]

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'employee', 'label': 'Employee'},
                {'key': 'record', 'label': 'Reference'}]

    def read_item(self, r: Checked, options: dict) -> dict | None:
        x = {'name': r.text('name').strip()[:120]}
        if not x['name']:
            r.issue('Referrer Name', 'is required')
        for k, f, n in (('organisation', 'organisation', 160), ('referrer_position', 'jobTitle', 120), ('phone', 'phone', 30),
                        ('email', 'email', 200)):
            if r.text(k).strip():
                x[f] = r.text(k).strip()[:n]
        if x.get('email') and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', x['email']):
            r.issue('Referrer Email', 'is not an email address')
        return None if r.issues else x

    def item_key(self, x: dict) -> tuple:
        return (key_of(x.get('name')),)

    def item_text(self, x: dict) -> str:
        return ', '.join(v for v in (x.get('name'), x.get('organisation')) if v)


class TrainingKind(Kind):
    """Past trainings: completed enrolments on external courses (the record's Learning list)."""
    key = 'trainings'
    label = 'Employee trainings'
    description = "Trainings from Rigo's Employee Trainings report, onto each person's Learning list."
    sheet = 'Trainings'
    group = 'History'

    def parse_options(self, company_id: str, raw: dict) -> dict:
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        return {'dateSystem': ds}

    def option_text(self, options: dict) -> list[str]:
        return ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates']

    def secret_keys(self) -> set[str]:
        return set()

    def columns(self, company_id: str, options: dict) -> list[Col]:
        d = 'A BS date, YYYY-MM-DD' if options.get('dateSystem') == 'bs' else 'An AD date, YYYY-MM-DD'
        return [
            CODE, NAME,
            Col('name', 'Training name', ('training', 'name', 'course', 'training title'), required=True),
            Col('year', 'Year', ('training year',), note='Needed when there is no start date'),
            Col('start', 'Start date', ('start', 'date', 'from'), 'date', note=d),
            Col('days', 'Duration (days)', ('duration', 'days', 'duration days')),
            Col('provider', 'Institution name', ('institution', 'provider', 'training provided by', 'organiser')),
            Col('country', 'Country', ()),
            Col('funded_by', 'Funded by', ('training funded by', 'funded'), note='Self, Company or Other'),
            Col('cost', 'Training cost', ('cost',), 'money'),
            Col('bond', 'Bond period (months)', ('bond months', 'bond period', 'bond'), note='Whole months'),
        ]

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'employee', 'label': 'Employee'},
                {'key': 'record', 'label': 'Training'}]

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = self.columns(company_id_of(user), options)
        lines = ['One row per training. A training already on the person’s record (same name and institution) is left as it is.']
        return [Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols]),
                instructions(self, cols, options, lines)]

    def read_item(self, r: Checked, options: dict) -> dict | None:
        x: dict = {'name': r.text('name').strip()[:200], 'provider': r.text('provider').strip()[:200] or None}
        if not x['name']:
            r.issue('Training name', 'is required')
        if r.text('start').strip():
            try:
                x['startDate'] = parse_date(r.text('start'), typed_number=r.typed('start'), date_system=options['dateSystem'],
                                            date1904=r.date1904).isoformat()
            except CellError as e:
                r.issue('Start date', str(e))
        if r.text('year').strip():
            try:
                y, _ = passed_on(r.text('year'))
                x['year'] = y
            except CellError as e:
                r.issue('Year', str(e))
        if not x.get('startDate') and not x.get('year') and not r.issues:
            r.issue('Start date', 'or Year is required')
        if r.text('days').strip():
            try:
                d = int(parse_money(r.text('days'), places=0))
                if not 1 <= d <= 3650:
                    raise CellError('must be from 1 to 3650')
                x['days'] = d
            except CellError as e:
                r.issue('Duration (days)', str(e))
        if r.text('country').strip():
            x['country'] = r.text('country').strip()[:80]
        fb = norm(r.text('funded_by'))
        if fb:
            if fb in ('self', 'company', 'other'):
                x['fundedBy'] = fb
            else:
                r.issue('Funded by', 'must be Self, Company or Other')
        if r.text('cost').strip():
            try:
                x['cost'] = parse_money(r.text('cost'))
            except CellError as e:
                r.issue('Training cost', str(e))
        if r.text('bond').strip():
            try:
                b = int(parse_money(r.text('bond'), places=0))
                if not 1 <= b <= 240:
                    raise CellError('must be from 1 to 240 months')
                x['bondMonths'] = b
            except CellError as e:
                r.issue('Bond period (months)', str(e))
        return None if r.issues else x

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        from empora.learning.services import already_recorded
        cid = company_id_of(user)
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        seen: dict[tuple, int] = {}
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
            r.employee_id = str(emp['id'])
            x = self.read_item(r, options)
            if x is None:
                continue
            r.display['record'] = ', '.join(v for v in (x['name'], x.get('provider')) if v)
            k = (r.employee_id, key_of(x['name']), key_of(x.get('provider')))
            if k in seen:
                r.issue('', f'{x["name"]} is in this sheet twice for {code} (row {seen[k]})')
                continue
            seen[k] = r.row
            r.value = {'training': {k2: (str(v) if k2 == 'cost' else v) for k2, v in x.items()}}
            if already_recorded(cid, r.employee_id, x['name'], x.get('provider')):
                r.unchanged = True
            else:
                r.changes = [{'field': 'training', 'label': 'Training', 'from': None, 'to': r.display['record']}]
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.learning.services import create_training_record
        cid = company_id_of(user)
        for r in rows:
            if r.status == 'ok':
                create_training_record(cid, r.employee_id, r.value['training'], user.id)
