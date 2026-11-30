"""
What every import kind shares: the checked row, the kind's interface, the instructions sheet of a template, and
look-ups of the company's records by the code or name a sheet gives (branches, departments, worker categories,
employees).

Names are matched as Rigo exports them: exactly, ignoring only case and repeated spaces. Nothing is renamed or merged:
a department that does not line up with its branch in Rigo is taken as it is (the owner's rule: Rigo is the source of
truth for HKU).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from empora.core.auth import AuthUser, has_role
from empora.core.errors import ForbiddenError
from empora.db.models import Branch, Employee, OrgUnit, WorkerCategory

from .sheets import CellError, Col
from .xlsx import Sheet


def key_of(s) -> str:
    """A name as compared with the records: lower case, spaces collapsed (punctuation kept: 'Jr.Officer' stays itself)."""
    return re.sub(r'\s+', ' ', str(s or '')).strip().lower()


@dataclass
class Checked:
    """One data row after checking. `value` is what apply writes; it is worked out again when the job is applied."""
    row: int
    raw: dict
    num: list
    secrets: dict
    date1904: bool = False
    issues: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    display: dict = field(default_factory=dict)
    employee_id: str | None = None
    unchanged: bool = False
    value: dict = field(default_factory=dict)

    @property
    def status(self) -> str:
        return 'issue' if self.issues else 'unchanged' if self.unchanged else 'ok'

    def text(self, key: str) -> str:
        return self.secrets.get(key) or self.raw.get(key) or ''

    def typed(self, key: str) -> bool:
        return key in self.num

    def issue(self, col: Col | str, message: str) -> None:
        label = col.label if isinstance(col, Col) else col
        self.issues.append(f'{label} {message}' if label else message)


def checked_rows(rows: list[dict], secret_keys: set[str]) -> list[Checked]:
    out = []
    for r in rows:
        raw = dict(r['raw'])
        secrets = {k: raw.pop(k) for k in list(raw) if k in secret_keys}
        secrets.update(r.get('secrets') or {})
        out.append(Checked(row=r['row'], raw=raw, num=list(r.get('num') or []), secrets=secrets, date1904=bool(r.get('date1904'))))
    return out


class Kind:
    key = ''
    label = ''
    description = ''
    sheet = 'Employees'
    # The heading the kind's card sits under on Settings › Data import: Employees, History or Structure.
    group = 'Employees'
    # True: the rows without issues are imported (Rigo's "Import Valid Records"). False: all rows or none.
    partial = True
    role_text = 'HR'

    def allowed(self, user: AuthUser) -> bool:
        return has_role(user, 'hr')

    def require(self, user: AuthUser) -> None:
        if not self.allowed(user):
            raise ForbiddenError(f'requires role {self.role_text.lower()}')

    def parse_options(self, company_id: str, raw: dict) -> dict:
        return {}

    def columns(self, company_id: str, options: dict) -> list[Col]:
        raise NotImplementedError

    def extra_header(self, company_id: str, options: dict):
        return None

    def secret_keys(self) -> set[str]:
        return {'pan', 'bank_account'}

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'}]

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        raise NotImplementedError

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        raise NotImplementedError

    def second_approval(self, company_id: str, rows: list[Checked], options: dict) -> str | None:
        """Why applying this job needs a second person (None: the uploader may apply it)."""
        return None

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        raise NotImplementedError

    def option_text(self, options: dict) -> list[str]:
        return []


def instructions(kind: Kind, cols: list[Col], options: dict, lines: list[str]) -> Sheet:
    rows = [['Column', 'Required', 'What to enter']]
    for c in cols:
        rows.append([c.label, 'Yes' if c.required else '', c.note + (' (for reading; not imported)' if c.info else '')])
    rows.append([])
    for line in lines:
        rows.append([line])
    return Sheet('Instructions', rows, widths=[28, 10, 90])


def lookup_sheet(name: str, header: list[str], rows: list[list]) -> Sheet:
    return Sheet(name, [header, *rows], widths=[36] + [22] * (len(header) - 1))


# ---------------------------------------------------------------- the company's records by code or name

class Refs:
    """Branches, departments, worker categories and employees of one company, found by the code or name in a cell."""

    def __init__(self, company_id: str):
        self.company_id = company_id
        self.branches = list(Branch.objects.for_company(company_id).values('id', 'code', 'name_en'))
        self.units = list(OrgUnit.objects.for_company(company_id).values('id', 'code', 'name_en', 'parent_id'))
        self.categories = list(WorkerCategory.objects.for_company(company_id).filter(active=True)
                               .values('id', 'code', 'name_en'))
        self._unit_by_id = {str(u['id']): u for u in self.units}
        self._lists: dict[str, set[str]] | None = None

    # The managed lists (CH-3): a level, unit or location naming no item is kept as Rigo has it, with a warning.
    LISTS = {'job_level': ('levels', 'Level'), 'business_unit': ('units', 'Unit'), 'work_location': ('locations', 'Location')}

    def unlisted(self, col: str, text: str) -> str | None:
        """A warning when `text` (a level, unit or location) names no item of a list that has items, else None."""
        from empora.db.models import BusinessUnit, JobLevel, WorkLocation
        if self._lists is None:
            self._lists = {c: {key_of(n) for n in m.objects.for_company(self.company_id).values_list('name_en', flat=True)}
                           for c, m in (('job_level', JobLevel), ('business_unit', BusinessUnit), ('work_location', WorkLocation))}
        names = self._lists.get(col)
        if not text or not names or key_of(text) in names:
            return None
        plural, label = self.LISTS[col]
        return f'{label} "{text}" is not in the list of {plural} (Employees › Org structure); it is kept as given'

    @staticmethod
    def _one(rows, text: str, what: str, *, keys=('code', 'name_en')) -> dict:
        k = key_of(text)
        for col in keys:
            hits = [r for r in rows if key_of(r[col]) == k]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                raise CellError(f'"{text}" names more than one {what}; give its code instead')
        raise CellError(f'"{text}" is not a {what} set up in Empora')

    def branch(self, text: str) -> str:
        return str(self._one(self.branches, text, 'branch')['id'])

    def category(self, text: str) -> str:
        return str(self._one(self.categories, text, 'job status (worker category)')['id'])

    def unit_path(self, unit_id: str) -> str:
        names, seen = [], set()
        u = self._unit_by_id.get(str(unit_id))
        while u and u['id'] not in seen:
            seen.add(u['id'])
            names.append(u['name_en'])
            u = self._unit_by_id.get(str(u['parent_id'])) if u['parent_id'] else None
        return ' › '.join(reversed(names))

    def department(self, text: str) -> str:
        """By code, by name, or by its path ('Production › Maida Mill', with › or >)."""
        parts = [p.strip() for p in re.split(r'\s*[›>]\s*', text) if p.strip()]
        if len(parts) > 1:
            k = ' › '.join(key_of(p) for p in parts)
            hits = [u for u in self.units if key_of(self.unit_path(u['id'])).endswith(k)]
            if len(hits) == 1:
                return str(hits[0]['id'])
            if len(hits) > 1:
                raise CellError(f'"{text}" names more than one department; give its code instead')
            raise CellError(f'"{text}" is not a department set up in Empora')
        return str(self._one(self.units, text, 'department')['id'])

    def sub_department(self, parent_id: str | None, text: str) -> str:
        """A unit directly below the department (by code or name); without a department, any unit of that name."""
        rows = [u for u in self.units if parent_id is None or str(u['parent_id']) == str(parent_id)]
        try:
            return str(self._one(rows, text, 'sub-department of that department' if parent_id else 'sub-department')['id'])
        except CellError:
            if parent_id is None:
                raise
            raise CellError(f'"{text}" is not a sub-department of {self.unit_path(parent_id)} in Empora')


def employees_by_code(company_id: str, codes) -> dict[str, dict]:
    """The company's employees with these codes (exact, as Rigo's employee IDs are), with what the update kinds need."""
    wanted = {c for c in codes if c}
    if not wanted:
        return {}
    return {r['emp_code']: r for r in Employee.objects.for_company(company_id).filter(emp_code__in=wanted)
            .values('id', 'emp_code', 'name_en', 'status')}
