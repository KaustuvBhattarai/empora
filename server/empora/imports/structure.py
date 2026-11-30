"""
Structure masters from Rigo (docs/rigo-parity EV-4): Branch, Department and Job Title, written through the same services
as Employees › Org structure (validated and audited as there).

- A row is matched to what Empora has by its code, or, without a code, by its name (a department by its name within
  its branch and parent). A match is updated where the sheet differs, otherwise it is "No change"; the rest are added.
- Without a code, the name is the code when it fits (20 characters); a department whose name is already a code gets
  the branch's code after it.
- A department's branch must be a branch in Empora or in a Branch import before it: an unknown branch is a row issue.
  Its parent may be a department in Empora or another row of the same sheet. Names are kept exactly as Rigo has them.
"""
from __future__ import annotations

import re

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, HttpError, ValidationError
from empora.core.validation import plain, validate
from empora.db.models import Branch, Designation, OrgUnit
from empora.people.serializers import BranchIn, DesignationIn, UnitIn

from .base import Checked, Kind, Refs, instructions, key_of, lookup_sheet
from .sheets import CellError, Col, choice, parse_bool
from .xlsx import Sheet

UNIT_KIND = choice({**{v: v for v in OrgUnit.Kind.values}, **{lbl: v for v, lbl in OrgUnit.Kind.choices}, 'line': 'line'},
                   'Department, Team, Section, Production line or Cell')


def _code_from(name: str, suffix: str = '') -> str | None:
    base = re.sub(r'\s+', ' ', name).strip()
    code = f'{base}-{suffix}' if suffix else base
    return code if len(code) <= 20 else None


def _issues(r: Checked, e: Exception) -> None:
    if isinstance(e, ValidationError):
        for i in e.issues:
            r.issue(str(i.get('path') or ''), i['message'])
    elif isinstance(e, HttpError):
        r.issue('', e.message[:1].upper() + e.message[1:])
    else:
        raise e


class StructureKind(Kind):
    group = 'Structure'
    model = None
    serializer = None
    fields: dict[str, str] = {}

    def secret_keys(self) -> set[str]:
        return set()

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'code', 'label': 'Code'}, {'key': 'name', 'label': 'Name'}]

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = self.columns(company_id_of(user), options)
        lines = ['One row per record. A row with the code (or, without a code, the name) of a record already in Empora '
                 'updates it; the others are added. Nothing is deleted.', *self.lines]
        return [Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols]),
                instructions(self, cols, options, lines), *self.lookups(company_id_of(user))]

    lines: list[str] = []

    def lookups(self, company_id: str) -> list[Sheet]:
        return []

    @staticmethod
    def changed(old: dict | None, body: dict, labels: dict[str, str], shown=None) -> list[dict]:
        shown = shown or (lambda k, v: v)
        if old is None:
            return [{'field': 'new', 'label': 'New', 'from': None, 'to': body.get('nameEn')}]
        return [{'field': k, 'label': labels[k], 'from': shown(k, old.get(k)), 'to': shown(k, v)}
                for k, v in body.items() if k in labels and (old.get(k) or None) != (v or None)]


# ---------------------------------------------------------------- Branch

BRANCH_COLS = [
    Col('code', 'Branch Code', ('code', 'branch code'), note='Blank: the name is the code (20 characters at most)', width=14),
    Col('name', 'Branch Name', ('name', 'branch', 'branch name'), required=True, width=28),
    Col('address', 'Address', ('branch address',), width=28),
    Col('phone', 'Phone', ('phone no', 'contact no', 'contact number')),
    Col('province', 'Province', ('state',), note='e.g. Bagmati; holidays of a province follow the branch'),
    Col('district', 'District', ()),
    Col('municipality', 'Local Body', ('municipality', 'local level', 'local body')),
]
_BRANCH_OUT = {'code': 'code', 'nameEn': 'name_en', 'address': 'address', 'phone': 'phone', 'province': 'province',
               'district': 'district', 'municipality': 'municipality'}
_BRANCH_LABEL = {'code': 'Code', 'nameEn': 'Name', 'address': 'Address', 'phone': 'Phone', 'province': 'Province',
                 'district': 'District', 'municipality': 'Local body'}


class BranchKind(StructureKind):
    key = 'branch'
    label = 'Branch'
    description = 'Branches with their address, phone and place, from Rigo.'
    sheet = 'Branches'

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return BRANCH_COLS

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        have = list(Branch.objects.for_company(cid).values('id', *_BRANCH_OUT.values()))
        by_code = {key_of(b['code']): b for b in have}
        by_name: dict[str, list] = {}
        for b in have:
            by_name.setdefault(key_of(b['name_en']), []).append(b)
        seen: dict[str, int] = {}
        for r in rows:
            name, code = r.text('name').strip(), r.text('code').strip()
            r.display = {'code': code, 'name': name}
            if not name:
                r.issue('Branch Name', 'is required')
                continue
            match = by_code.get(key_of(code)) if code else None
            if match is None and not code:
                hits = by_name.get(key_of(name)) or []
                if len(hits) > 1:
                    r.issue('Branch Name', f'"{name}" names more than one branch in Empora; give its code')
                    continue
                match = hits[0] if hits else None
            if not code:
                code = match['code'] if match else _code_from(name)
                if not code:
                    r.issue('Branch Code', 'is required when the name is longer than 20 characters')
                    continue
            r.display['code'] = code
            if key_of(code) in seen:
                r.issue('Branch Code', f'"{code}" is in this sheet twice (row {seen[key_of(code)]})')
                continue
            seen[key_of(code)] = r.row
            body = {'code': code, 'nameEn': name}
            for c in BRANCH_COLS[2:]:
                if r.text(c.key):
                    body[{'address': 'address', 'phone': 'phone'}.get(c.key, c.key)] = r.text(c.key)
            try:
                body = plain(validate(BranchIn, body, partial=match is not None))
            except ValidationError as e:
                _issues(r, e)
                continue
            old = {k: match[col] for k, col in _BRANCH_OUT.items()} if match else None
            r.changes = self.changed(old, body, _BRANCH_LABEL)
            if match and not r.changes:
                r.unchanged = True
            r.value = {'id': str(match['id']) if match else None, 'body': body}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.service import create_branch, update_branch
        for r in rows:
            if r.status != 'ok':
                continue
            if r.value['id']:
                update_branch(user, r.value['id'], r.value['body'])
            else:
                create_branch(user, r.value['body'])


# ---------------------------------------------------------------- Department

DEPT_COLS = [
    Col('code', 'Department Code', ('code', 'department code'),
        note='Blank: the name is the code (with the branch code after it when the name is taken)', width=16),
    Col('name', 'Department Name', ('name', 'department', 'department name'), required=True, width=28),
    Col('branch', 'Branch', ('branch name', 'branch code'), note='A branch in Empora (code or name); blank for none', width=24),
    Col('parent', 'Parent Department', ('parent', 'parent department', 'under', 'main department'),
        note='For a sub-department: its department (code, name or path), in Empora or in this sheet', width=24),
    Col('kind', 'Type', ('kind', 'unit type'), note='Department (the default; Team when it has a parent), Team, Section, '
                                                     'Production line or Cell'),
    Col('description', 'Description', ()),
]
_UNIT_LABEL = {'code': 'Code', 'nameEn': 'Name', 'branchId': 'Branch', 'parentId': 'Parent', 'kind': 'Type',
               'description': 'Description'}


class DepartmentKind(StructureKind):
    key = 'department'
    label = 'Department'
    description = 'Departments and sub-departments with their branch, from Rigo.'
    sheet = 'Departments'
    lines = ['A sub-department names its parent: a department in Empora or another row of this sheet.',
             'The branch must already be in Empora (import branches first).']

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return DEPT_COLS

    def lookups(self, company_id: str) -> list[Sheet]:
        refs = Refs(company_id)
        return [lookup_sheet('Branches', ['Name', 'Code'], [[b['name_en'], b['code']] for b in refs.branches])]

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        refs = Refs(cid)
        have = list(OrgUnit.objects.for_company(cid).values('id', 'code', 'name_en', 'branch_id', 'parent_id', 'kind',
                                                             'description'))
        codes = {key_of(u['code']): u for u in have}
        branch_code = {str(b['id']): b['code'] for b in refs.branches}
        sheet_codes: dict[str, Checked] = {}
        pending: list[tuple[Checked, str | None]] = []
        for r in rows:
            name, code = r.text('name').strip(), r.text('code').strip()
            r.display = {'code': code, 'name': name}
            if not name:
                r.issue('Department Name', 'is required')
                continue
            branch_id = None
            if r.text('branch'):
                try:
                    branch_id = refs.branch(r.text('branch'))
                except CellError as e:
                    r.issue('Branch', str(e))
                    continue
            kind = None
            if r.text('kind'):
                try:
                    kind = UNIT_KIND(r.text('kind'))
                except CellError as e:
                    r.issue('Type', str(e))
            r.value = {'name': name, 'code': code, 'branchId': branch_id, 'kind': kind}
            pending.append((r, branch_id))
        # Codes first (given, or found by name, or made from the name), so parents in the sheet can be found.
        for r, branch_id in pending:
            if r.issues:
                continue
            v = r.value
            match = codes.get(key_of(v['code'])) if v['code'] else None
            if match is None and not v['code']:
                hits = [u for u in have if key_of(u['name_en']) == key_of(v['name'])
                        and str(u['branch_id'] or '') == str(branch_id or '')]
                if len(hits) > 1:
                    r.issue('Department Name', f'"{v["name"]}" names more than one department of that branch; give its code')
                    continue
                match = hits[0] if hits else None
            code = v['code'] or (match['code'] if match else None)
            if not code:
                code = _code_from(v['name'])
                if code and (key_of(code) in codes or key_of(code) in sheet_codes):
                    code = _code_from(v['name'], branch_code.get(str(branch_id or ''), '')) if branch_id else None
                if not code or key_of(code) in codes or key_of(code) in sheet_codes:
                    r.issue('Department Code', 'is required: the name is too long or already a code')
                    continue
            if key_of(code) in sheet_codes:
                r.issue('Department Code', f'"{code}" is in this sheet twice (row {sheet_codes[key_of(code)].row})')
                continue
            sheet_codes[key_of(code)] = r
            r.display['code'] = code
            r.value.update(code=code, match=str(match['id']) if match else None)
        # Parents: a unit in Empora, or a row of this sheet.
        for r, branch_id in pending:
            if r.issues:
                continue
            v = r.value
            parent_ref = None
            pt = r.text('parent')
            if pt:
                row = sheet_codes.get(key_of(pt)) or next((x for x in sheet_codes.values() if key_of(x.value['name']) == key_of(pt)
                                                           and x is not r), None)
                if row is not None and row is not r:
                    parent_ref = {'row': row.row}
                else:
                    try:
                        parent_ref = {'id': refs.department(pt)}
                    except CellError as e:
                        r.issue('Parent Department', str(e))
                        continue
            kind = v['kind'] or (OrgUnit.Kind.TEAM if parent_ref else OrgUnit.Kind.DEPARTMENT)
            body = {'kind': kind, 'code': v['code'], 'nameEn': v['name'], 'branchId': branch_id}
            if r.text('description'):
                body['description'] = r.text('description')
            if parent_ref and 'id' in parent_ref:
                body['parentId'] = parent_ref['id']
            elif not parent_ref:
                body['parentId'] = None
            try:
                body = plain(validate(UnitIn, body, partial=bool(v['match'])))
            except ValidationError as e:
                _issues(r, e)
                continue
            old = None
            if v['match']:
                u = next(x for x in have if str(x['id']) == v['match'])
                old = {'code': u['code'], 'nameEn': u['name_en'], 'branchId': u['branch_id'] and str(u['branch_id']),
                       'parentId': u['parent_id'] and str(u['parent_id']), 'kind': u['kind'], 'description': u['description']}
                if v['kind'] is None:
                    body['kind'] = u['kind']
                if not r.text('description'):
                    body.pop('description', None)
            names = {str(b['id']): b['name_en'] for b in refs.branches}

            def shown(k, x):
                if k == 'branchId':
                    return names.get(str(x)) if x else None
                if k == 'parentId':
                    return refs.unit_path(x) if x else None
                return x
            r.changes = self.changed(old, body, _UNIT_LABEL, shown)
            if parent_ref and 'row' in parent_ref:
                r.changes.append({'field': 'parent', 'label': 'Parent', 'from': None, 'to': pt})
            if old is not None and not r.changes:
                r.unchanged = True
            r.value = {'id': v['match'], 'body': body, 'parentRow': parent_ref.get('row') if parent_ref else None}
        # A parent row with an issue makes its children issues too.
        status = {r.row: r for r, _ in pending}
        for r, _ in pending:
            pr = r.value.get('parentRow') if not r.issues else None
            if pr and status[pr].issues:
                r.issue('Parent Department', f'is row {pr}, which has an issue')
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.service import create_unit, update_unit
        made: dict[int, str] = {r.row: r.value['id'] for r in rows if r.status in ('ok', 'unchanged') and r.value.get('id')}
        todo = [r for r in rows if r.status == 'ok']
        for _ in range(len(todo) + 1):
            if not todo:
                break
            later = []
            for r in todo:
                body = dict(r.value['body'])
                pr = r.value.get('parentRow')
                if pr:
                    if pr not in made:
                        later.append(r)
                        continue
                    body['parentId'] = made[pr]
                if r.value['id']:
                    update_unit(user, r.value['id'], body)
                    made[r.row] = r.value['id']
                else:
                    made[r.row] = create_unit(user, body)['id']
            if len(later) == len(todo):
                raise BadRequestError('some departments name each other as parent; correct the sheet')
            todo = later


# ---------------------------------------------------------------- Job Title

TITLE_COLS = [
    Col('code', 'Job Title Code', ('code', 'job title code', 'designation code'),
        note='Blank: the title is the code (20 characters at most)', width=14),
    Col('name', 'Job Title', ('name', 'designation', 'job title', 'title', 'position'), required=True, width=28),
    Col('grade', 'Grade', ()),
    Col('rank', 'Level rank', ('level rank', 'rank', 'level number'), note='A number from 1 to 20; blank for none', width=10),
    Col('department', 'Department', ('department name',), note='A department in Empora (code, name or path); blank for any'),
    Col('description', 'Description', ()),
    Col('active', 'Active', ('is active',), 'bool', note='Yes (the default) or No'),
    # Job architecture (AD-11), as Rigo's Job Titles tab.
    Col('levels', 'Levels', ('level', 'job levels', 'allowed levels'),
        note='Levels the title is open to, by code or name, separated by ";" or ","', width=28),
    Col('family', 'Job Family', ('family', 'job family name'), note='A job family in Empora (code or name)', width=20),
    Col('category', 'Category', ('job category',), note='Administration or Technical; blank or "-" for none', width=14),
    Col('order', 'Order', ('sort order', 'display order', 'title order'), note='A number; titles are listed by it', width=8),
]
_TITLE_LABEL = {'code': 'Code', 'nameEn': 'Name', 'grade': 'Grade', 'jobLevel': 'Level rank', 'orgUnitId': 'Department',
                'description': 'Description', 'active': 'Active', 'levelIds': 'Levels', 'familyId': 'Job family',
                'category': 'Category', 'sortOrder': 'Order'}
_CATEGORIES = {'administration': 'administration', 'admin': 'administration', 'technical': 'technical'}


def _job_refs(cid: str) -> tuple[list[dict], list[dict]]:
    from empora.db.models import JobFamily, JobLevel
    return (list(JobLevel.objects.for_company(cid).values('id', 'code', 'name_en')),
            list(JobFamily.objects.for_company(cid).values('id', 'code', 'name_en')))


def _find(rows: list[dict], text: str, what: str) -> str:
    k = key_of(text)
    hits = [r for r in rows if key_of(r.get('code') or '') == k] or [r for r in rows if key_of(r['name_en']) == k]
    if not hits:
        raise CellError(f'no {what} "{text}" in Empora')
    if len(hits) > 1:
        raise CellError(f'"{text}" names more than one {what}; give its code')
    return str(hits[0]['id'])


class JobTitleKind(StructureKind):
    key = 'job_title'
    label = 'Job title'
    description = 'Job titles (designations) with their grade and department, from Rigo.'
    sheet = 'Job titles'

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return TITLE_COLS

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = company_id_of(user)
        refs = Refs(cid)
        levels, families = _job_refs(cid)
        level_name = {str(x['id']): x['name_en'] for x in levels}
        family_name = {str(x['id']): x['name_en'] for x in families}
        from empora.people.job_architecture import title_levels
        has_levels = title_levels(cid)
        have = list(Designation.objects.for_company(cid).values('id', 'code', 'name_en', 'grade', 'job_level', 'org_unit_id',
                                                                 'description', 'active', 'job_family_id', 'category',
                                                                 'sort_order'))
        by_code = {key_of(d['code']): d for d in have}
        seen: dict[str, int] = {}
        for r in rows:
            name, code = r.text('name').strip(), r.text('code').strip()
            r.display = {'code': code, 'name': name}
            if not name:
                r.issue('Job Title', 'is required')
                continue
            match = by_code.get(key_of(code)) if code else None
            if match is None and not code:
                hits = [d for d in have if key_of(d['name_en']) == key_of(name)]
                if len(hits) > 1:
                    r.issue('Job Title', f'"{name}" names more than one job title in Empora; give its code')
                    continue
                match = hits[0] if hits else None
            code = code or (match['code'] if match else _code_from(name))
            if not code:
                r.issue('Job Title Code', 'is required when the title is longer than 20 characters')
                continue
            if key_of(code) in seen:
                r.issue('Job Title Code', f'"{code}" is in this sheet twice (row {seen[key_of(code)]})')
                continue
            seen[key_of(code)] = r.row
            r.display['code'] = code
            body: dict = {'code': code, 'nameEn': name}
            if r.text('grade'):
                body['grade'] = r.text('grade')
            if r.text('rank'):
                body['jobLevel'] = r.text('rank')
            if r.text('description'):
                body['description'] = r.text('description')
            if r.text('department'):
                try:
                    body['orgUnitId'] = refs.department(r.text('department'))
                except CellError as e:
                    r.issue('Department', str(e))
            if r.text('active'):
                try:
                    body['active'] = parse_bool(r.text('active'))
                except CellError as e:
                    r.issue('Active', str(e))
            if r.text('levels'):
                try:
                    body['levelIds'] = list(dict.fromkeys(_find(levels, t.strip(), 'level')
                                                          for t in re.split(r'[;,]', r.text('levels')) if t.strip()))
                except CellError as e:
                    r.issue('Levels', str(e))
            if r.text('family'):
                try:
                    body['familyId'] = _find(families, r.text('family').strip(), 'job family')
                except CellError as e:
                    r.issue('Job Family', str(e))
            cat = r.text('category').strip().lower()
            if cat and cat != '-':
                if cat not in _CATEGORIES:
                    r.issue('Category', 'is Administration or Technical')
                else:
                    body['category'] = _CATEGORIES[cat]
            if r.text('order'):
                body['sortOrder'] = r.text('order')
            if r.issues:
                continue
            try:
                body = plain(validate(DesignationIn, body, partial=match is not None))
            except ValidationError as e:
                _issues(r, e)
                continue
            old = None
            if match:
                old = {'code': match['code'], 'nameEn': match['name_en'], 'grade': match['grade'], 'jobLevel': match['job_level'],
                       'orgUnitId': match['org_unit_id'] and str(match['org_unit_id']), 'description': match['description'],
                       'active': match['active'], 'familyId': match['job_family_id'] and str(match['job_family_id']),
                       'category': match['category'], 'sortOrder': match['sort_order'],
                       'levelIds': has_levels.get(str(match['id']), [])}
                if 'levelIds' in body and sorted(body['levelIds']) == sorted(old['levelIds']):
                    body['levelIds'] = old['levelIds']

            def shown(k, x):
                if k == 'levelIds':
                    return ', '.join(level_name.get(str(i), str(i)) for i in x or []) or None
                if k == 'familyId':
                    return family_name.get(str(x)) if x else None
                return (refs.unit_path(x) if x else None) if k == 'orgUnitId' else x
            r.changes = self.changed(old, body, _TITLE_LABEL, shown)
            if match and not r.changes:
                r.unchanged = True
            r.value = {'id': str(match['id']) if match else None, 'body': body}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.service import create_designation, update_designation
        for r in rows:
            if r.status != 'ok':
                continue
            if r.value['id']:
                update_designation(user, r.value['id'], r.value['body'])
            else:
                create_designation(user, r.value['body'])


# ---------------------------------------------------------------- Level (CH-3)

LEVEL_COLS = [
    Col('code', 'Level Code', ('code', 'level code'), note='Blank: the name is the code (20 characters at most)', width=14),
    Col('name', 'Level Name', ('name', 'level', 'level name', 'job level'), required=True, width=28),
    Col('rank', 'Rank', ('level rank', 'order', 'sort order', 'level number'),
        note='Orders the levels in lists and reports: 1 first, up to 999; levels may share one', width=10),
    Col('type', 'Job Type', ('type', 'level type', 'clerical'), note='Clerical or Non-Clerical; blank for none', width=14),
    Col('active', 'Active', ('is active',), 'bool', note='Yes (the default) or No'),
]
_LEVEL_LABEL = {'code': 'Code', 'nameEn': 'Name', 'rank': 'Rank', 'jobType': 'Job type', 'active': 'Active'}
_JOB_TYPES = {'clerical': 'clerical', 'non-clerical': 'non_clerical', 'non clerical': 'non_clerical',
              'nonclerical': 'non_clerical', 'non_clerical': 'non_clerical'}


class LevelKind(StructureKind):
    key = 'level'
    label = 'Level'
    description = 'Levels in their rank order, from Rigo; people whose level has that name are linked to it.'
    sheet = 'Levels'
    lines = ['Rank orders the levels: 1 is listed first.']

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return LEVEL_COLS

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        from empora.db.models import JobLevel
        from empora.people.lists import LevelIn
        cid = company_id_of(user)
        have = list(JobLevel.objects.for_company(cid).values('id', 'code', 'name_en', 'rank', 'job_type', 'active'))
        by_code = {key_of(x['code']): x for x in have}
        by_name = {key_of(x['name_en']): x for x in have}
        seen: dict[str, int] = {}
        for r in rows:
            name, code = r.text('name').strip(), r.text('code').strip()
            r.display = {'code': code, 'name': name}
            if not name:
                r.issue('Level Name', 'is required')
                continue
            match = by_code.get(key_of(code)) if code else by_name.get(key_of(name))
            code = code or (match['code'] if match else _code_from(name))
            if not code:
                r.issue('Level Code', 'is required when the name is longer than 20 characters')
                continue
            for k, label in ((key_of(code), 'Level Code'), ('name:' + key_of(name), 'Level Name')):
                if k in seen:
                    r.issue(label, f'is in this sheet twice (row {seen[k]})')
                seen.setdefault(k, r.row)
            if r.issues:
                continue
            r.display['code'] = code
            body: dict = {'code': code, 'nameEn': name}
            if r.text('rank'):
                body['rank'] = r.text('rank')
            kind = r.text('type').strip().lower()
            if kind and kind != '-':
                if kind not in _JOB_TYPES:
                    r.issue('Job Type', 'is Clerical or Non-Clerical')
                    continue
                body['jobType'] = _JOB_TYPES[kind]
            if r.text('active'):
                try:
                    body['active'] = parse_bool(r.text('active'))
                except CellError as e:
                    r.issue('Active', str(e))
                    continue
            try:
                body = plain(validate(LevelIn, body, partial=match is not None))
            except ValidationError as e:
                _issues(r, e)
                continue
            old = ({'code': match['code'], 'nameEn': match['name_en'], 'rank': match['rank'], 'jobType': match['job_type'],
                    'active': match['active']} if match else None)
            r.changes = self.changed(old, body, _LEVEL_LABEL)
            if match and not r.changes:
                r.unchanged = True
            r.value = {'id': str(match['id']) if match else None, 'body': body}
        return rows

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        from empora.people.lists import create_item, update_item
        for r in rows:
            if r.status != 'ok':
                continue
            if r.value['id']:
                update_item(user, 'levels', r.value['id'], r.value['body'])
            else:
                create_item(user, 'levels', r.value['body'])
