"""
Approval chains brought over from Rigo, and the check that they match (AD-4, Rigo's Approval Flows "Import Excel",
"Verify Approval Flow" and Approval Rule Verification).

- `verification`: one row per active employee and request type, with the flow that applies, the approvers of steps 1
  to 3 and a state: OK, Falls back to HR (a step names nobody, so HR decides), Nobody, or Tie (two flows match
  equally and only the order they were made in decides). Filters for branch, department, designation and state; CSV.
- `compare`: Rigo's export (emp_code, request_type, l1, l2, l3) next to what Empora resolves, Match or Differs.
- `plan` / `apply`: the same export turned into a default chain per request type (the chain most employees share,
  in relationship terms: line manager, manager's manager, department head, branch head, else the named person) and
  flows for the rest, by department or branch where a whole one shares a chain, else by people (at most 500 each).
  A level naming two people becomes one step where any one decides (AD-5). Apply is all or nothing and audited;
  flows are matched by type and name, so a second run creates nothing new.
- `flows_for_person`: the flows a person starts (their conditions match them) or approves in (named, or in a group).

An L cell names an employee code, a position (line manager, manager's manager, department head, branch head, HR) or
several of them separated by ';' or '|'.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date

from django.db import transaction
from django.db.models import OuterRef, Subquery

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.validation import parse_uuid
from empora.db.models import ApprovalFlow, Branch, Employee, EmployeeAssignment, OrgUnit, UserGroupMember, WorkflowDefinition

from .flows import (REQUEST_TYPES, FlowChooser, branch_head, department_head, employee_users, fell_back_to_hr, kind_of,
                    line_manager, match_score, members_of, normalise_step, resolve_step, step_label, subject_of,
                    to_step_input, visible_notes)
from .service import npt_today

MAX_ROWS = 20000
LEVELS = ('l1', 'l2', 'l3')
STATES = ('ok', 'hr', 'nobody', 'tie')
STATE_LABEL = {'ok': 'OK', 'hr': 'Falls back to HR', 'nobody': 'Nobody', 'tie': 'Tie'}
FLOW_PREFIX = 'Rigo'
MAX_PEOPLE = 500
_TYPE_WORDS = {
    'leave': 'leave_request', 'time': 'regularisation_request', 'attendance': 'regularisation_request',
    'overtime': 'ot_request', 'ot': 'ot_request', 'travel': 'travel_request', 'expense': 'expense_claim',
    'allowance': 'allowance_request', 'settlement': 'travel_settlement', 'travel settlement': 'travel_settlement',
    'timesheet': 'timesheet', 'shift': 'shift_swap', 'letter': 'letter_request', 'training': 'training_nomination',
}
_POSITIONS = {
    'manager': {'kind': 'manager'}, 'line manager': {'kind': 'manager'}, 'supervisor': {'kind': 'manager'},
    'reporting manager': {'kind': 'manager'}, "manager's manager": {'kind': 'manager2'}, 'manager2': {'kind': 'manager2'},
    'second level manager': {'kind': 'manager2'}, 'department head': {'kind': 'department_head'},
    'head of department': {'kind': 'department_head'}, 'branch head': {'kind': 'branch_head'},
    'hr': {'kind': 'role', 'role': 'hr'},
}


def _require_hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _types(object_type: str | None = None):
    return [t for t in REQUEST_TYPES if t.subject == 'employee' and (not object_type or t.type == object_type)]


def _type_of(text: str) -> str | None:
    t = (text or '').strip()
    known = {r.type for r in REQUEST_TYPES}
    if t in known:
        return t
    low = t.lower()
    by_label = {r.label.lower(): r.type for r in REQUEST_TYPES}
    return by_label.get(low) or _TYPE_WORDS.get(low) or _TYPE_WORDS.get(re.sub(r'\s*(request|approval)s?$', '', low))


def _placed(company_id: str):
    here = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=OuterRef('pk'),
                                                                    valid__contains=date.fromisoformat(npt_today()))
    return (Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
            .annotate(branch_now=Subquery(here.values('branch_id')[:1]), unit_now=Subquery(here.values('org_unit_id')[:1])))


# ---------------------------------------------------------------- the check, one row per employee and type

def _ties(chooser: FlowChooser, object_type: str, employee_id: str) -> list[str]:
    """Names of the flows that match this employee equally well (same specificity and priority) as the one chosen."""
    flows = chooser.flows.get(object_type, [])
    if len(flows) < 2:
        return []
    s = chooser._subject(employee_id)
    scored = [(match_score(r['conditions'] or {}, employee_id, s), r) for r in flows if r['steps']]
    scored = [(sc, r) for sc, r in scored if sc >= 0]
    if len(scored) < 2:
        return []
    top = max(sc for sc, _ in scored)
    best = [r for sc, r in scored if sc == top]
    prio = max(r['priority'] for r in best)
    tied = [r['name'] for r in best if r['priority'] == prio]
    return tied if len(tied) > 1 else []


def verification(user: AuthUser, query: dict | None = None) -> dict:
    """
    GET /workflow/verify?objectType&branchId&orgUnitId&designationId&state -> {'checked', 'rows', 'counts'}: each
    row {employeeId, empCode, name, objectType, typeLabel, flow, steps: [{label, approvers}], state, stateLabel,
    ties}. Counts per state are taken before the state filter.
    """
    from .flow_admin import _SUGGESTION, parse_type
    company_id = _require_hr(user)
    q = {k: v for k, v in (query or {}).items() if v not in (None, '')}
    if q.get('objectType'):
        parse_type(q['objectType'])
    if q.get('state') and q['state'] not in STATES:
        raise BadRequestError(f"state must be one of {', '.join(STATES)}")
    emps = _placed(company_id)
    for key, field in (('branchId', 'branch_now'), ('orgUnitId', 'unit_now'), ('designationId', 'designation_ref_id')):
        if q.get(key):
            emps = emps.filter(**{field: parse_uuid(q[key])})
    emps = list(emps.order_by('emp_code').values('id', 'emp_code', 'name_en'))
    types = _types(q.get('objectType'))
    today = npt_today()
    chooser = FlowChooser(company_id)
    cache, names = {}, {}
    rows, problems = [], []
    for e in emps:
        eid = str(e['id'])
        for t in types:
            flow = chooser.choose(t.type, eid)
            steps, state = [], 'ok'
            for i, s in enumerate(flow.steps):
                key = f'{eid}|{json.dumps(s, sort_keys=True)}'
                res = cache.get(key) or cache.setdefault(key, resolve_step(company_id, eid, s, today))
                missing = [u for u in res.users if u not in names]
                if missing:
                    names.update({str(i): n for i, n in employee_names(missing)})
                notes = visible_notes(res)
                steps.append({'label': step_label(s), 'approvers': [names.get(u, '?') for u in res.users],
                              'userIds': list(res.users), 'fallback': fell_back_to_hr(res), 'notes': notes})
                if not res.users:
                    state = 'nobody'
                elif fell_back_to_hr(res) and state == 'ok':
                    state = 'hr'
                if fell_back_to_hr(res) or not res.users or any(n.startswith('No ') for n in notes):
                    # The problem list the Check tab has shown since before AD-4: one entry per step, with a fix.
                    problems.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'],
                                     'objectType': t.type, 'typeLabel': t.label, 'flow': flow.flow_name, 'step': i + 1,
                                     'stepLabel': step_label(s), 'problem': '; '.join(notes) or 'Nobody can approve',
                                     'suggestion': _SUGGESTION.get(kind_of(s), 'Give the role to at least one active user')})
            ties = _ties(chooser, t.type, eid)
            if ties and state in ('ok', 'hr'):
                state = 'tie'
            rows.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'objectType': t.type,
                         'typeLabel': t.label, 'flow': flow.flow_name or 'Default chain', 'steps': steps,
                         'state': state, 'stateLabel': STATE_LABEL[state], 'ties': ties})
    counts = Counter(r['state'] for r in rows)
    shown = [r for r in rows if not q.get('state') or r['state'] == q['state']]
    return {'checked': len(rows), 'rows': shown, 'counts': {s: counts.get(s, 0) for s in STATES}, 'problems': problems}


def employee_names(user_ids) -> list[tuple[str, str]]:
    """(id, name) of the accounts a resolution named (the previews' and the old check's lookup)."""
    from .flow_admin import names
    return [(r['id'], r['name']) for r in names(list(user_ids))]


VERIFY_CSV_COLUMNS = [{'key': k, 'header': h} for k, h in (
    ('empCode', 'emp_code'), ('name', 'name'), ('typeLabel', 'request_type'), ('flow', 'flow'), ('l1', 'l1'),
    ('l2', 'l2'), ('l3', 'l3'), ('stateLabel', 'state'), ('ties', 'tied_flows'))]


def verification_csv_rows(rows: list[dict]) -> list[dict]:
    return [{**r, **{f'l{i + 1}': '; '.join(r['steps'][i]['approvers']) if i < len(r['steps']) else '' for i in range(3)},
             'ties': '; '.join(r['ties'])} for r in rows]


# ---------------------------------------------------------------- Rigo's export

def _read(text: str | None) -> list[tuple[int, dict]]:
    if not text or not text.strip():
        raise BadRequestError('send the CSV as a text/csv body or {"csv": "..."}')
    rows = list(csv.reader(io.StringIO(text.lstrip('﻿'))))
    if len(rows) < 2:
        raise BadRequestError('the CSV needs a header row and at least one data row')
    if len(rows) > MAX_ROWS + 1:
        raise BadRequestError(f'the CSV has more than {MAX_ROWS:,} data rows; split the file')
    header = [re.sub(r'[^a-z0-9]+', '_', h.strip().lower()).strip('_') for h in rows[0]]
    header = ['emp_code' if h in ('emp_code', 'employee_code', 'ein', 'code') else
              'request_type' if h in ('request_type', 'type', 'flow_type') else
              {'level_1': 'l1', 'level_2': 'l2', 'level_3': 'l3', 'approver_1': 'l1', 'approver_2': 'l2',
               'approver_3': 'l3'}.get(h, h) for h in header]
    if 'emp_code' not in header or 'request_type' not in header or 'l1' not in header:
        raise BadRequestError('the CSV needs the columns emp_code, request_type and l1 (l2 and l3 are optional)')
    out = []
    for i in range(1, len(rows)):
        rec = {h: (rows[i][j].strip() if j < len(rows[i]) else '') for j, h in enumerate(header)}
        if any(rec.values()):
            out.append((i + 1, rec))
    return out


class _Book:
    """What the export's cells name, for one company: employees by code and their accounts, today."""

    def __init__(self, company_id: str):
        self.company_id = company_id
        self.today = npt_today()
        self.emps = {c.strip().lower(): str(i) for i, c in Employee.objects.for_company(company_id).values_list('id', 'emp_code')}
        self._users: dict[str, str | None] = {}
        self._rel: dict[str, dict] = {}

    def user_of(self, employee_id: str) -> str | None:
        if employee_id not in self._users:
            self._users[employee_id] = next((str(u) for u in employee_users([employee_id]).values_list('id', flat=True)), None)
        return self._users[employee_id]

    def relations(self, employee_id: str) -> dict:
        """The employee's line manager, manager's manager, department head and branch head (employee ids)."""
        if employee_id not in self._rel:
            m = line_manager(employee_id, self.today)
            self._rel[employee_id] = {'manager': m, 'manager2': line_manager(m, self.today) if m else None,
                                      'department_head': department_head(employee_id, self.today),
                                      'branch_head': branch_head(employee_id, self.today)}
        return self._rel[employee_id]

    def step(self, employee_id: str, cell: str) -> tuple[dict | None, str | None]:
        """One L cell as an approval step for this employee, or (None, why)."""
        parts = [p.strip() for p in re.split(r'[;|]', cell) if p.strip()]
        if not parts:
            return None, None
        members = []
        for p in parts:
            m, why = self._member(employee_id, p)
            if why:
                return None, why
            if m not in members:
                members.append(m)
        if len(members) == 1:
            return members[0], None
        return {'kind': 'any', 'role': 'any', 'members': members}, None

    def _member(self, employee_id: str, text: str) -> tuple[dict | None, str | None]:
        pos = _POSITIONS.get(text.lower())
        if pos:
            return {**pos, 'role': pos.get('role', pos['kind'])}, None
        approver = self.emps.get(text.lower())
        if approver is None:
            return None, f'no employee with code {text}'
        for kind, who in self.relations(employee_id).items():
            if who == approver:
                return {'kind': kind, 'role': kind}, None
        uid = self.user_of(approver)
        if uid is None:
            return None, f'{text} has no account: create one first (Users & roles)'
        return {'kind': 'user', 'role': 'user', 'userId': uid}, None

    def users_for(self, employee_id: str, cell: str) -> tuple[set[str], str | None]:
        """The accounts an L cell names for this employee (positions resolved as Empora would)."""
        step, why = self.step(employee_id, cell)
        if why or step is None:
            return set(), why
        return set(resolve_step(self.company_id, employee_id, normalise_step(step), self.today).users), None


def _rows(company_id: str, text: str | None) -> tuple[_Book, list[dict], list[dict]]:
    book = _Book(company_id)
    errors, rows = [], []
    for n, rec in _read(text):
        eid = book.emps.get(rec.get('emp_code', '').lower())
        t = _type_of(rec.get('request_type', ''))
        if eid is None:
            errors.append({'row': n, 'message': f"no employee with code {rec.get('emp_code', '')}"})
            continue
        if t is None:
            errors.append({'row': n, 'message': f"unknown request type {rec.get('request_type', '')}"})
            continue
        rows.append({'row': n, 'employeeId': eid, 'empCode': rec['emp_code'], 'objectType': t,
                     'levels': [rec.get(k, '') for k in LEVELS]})
    return book, rows, errors


def compare(user: AuthUser, text: str | None) -> dict:
    """POST /workflow/verify/compare (Rigo's export) -> {'rows': [{empCode, objectType, rigo: [l1..l3], empora:
    [names per step], result: 'match'|'differs', why}], 'counts', 'errors'}."""
    company_id = _require_hr(user)
    book, rows, errors = _rows(company_id, text)
    chooser = FlowChooser(company_id)
    labels = {t.type: t.label for t in REQUEST_TYPES}
    out, cache = [], {}
    for r in rows:
        eid = r['employeeId']
        flow = chooser.choose(r['objectType'], eid)
        resolved = []
        for s in flow.steps:
            key = f'{eid}|{json.dumps(s, sort_keys=True)}'
            res = cache.get(key) or cache.setdefault(key, resolve_step(company_id, eid, s, book.today))
            resolved.append(set(res.users))
        rigo_levels = [c for c in r['levels'] if c]
        why = None
        if len(rigo_levels) != len(resolved):
            why = f'Rigo has {len(rigo_levels)} levels, Empora {len(resolved)}'
        else:
            for i, cell in enumerate(rigo_levels):
                want, problem = book.users_for(eid, cell)
                if problem:
                    why = f'level {i + 1}: {problem}'
                    break
                if want != resolved[i]:
                    why = f'level {i + 1} differs'
                    break
        names = dict(employee_names({u for s in resolved for u in s}))
        out.append({'row': r['row'], 'employeeId': eid, 'empCode': r['empCode'], 'objectType': r['objectType'],
                    'typeLabel': labels[r['objectType']], 'flow': flow.flow_name or 'Default chain',
                    'rigo': r['levels'], 'empora': ['; '.join(sorted(names.get(u, '?') for u in s)) for s in resolved],
                    'result': 'differs' if why else 'match', 'why': why})
    counts = Counter(x['result'] for x in out)
    return {'rows': out, 'counts': {'match': counts.get('match', 0), 'differs': counts.get('differs', 0)}, 'errors': errors}


# ---------------------------------------------------------------- the migration

def _key(steps: list[dict]) -> str:
    return json.dumps(steps, sort_keys=True)


def plan(user: AuthUser, text: str | None) -> dict:
    """POST /workflow/migrate/preview (Rigo's export) -> {'types': [{objectType, typeLabel, defaultSteps, people,
    flows: [{name, conditions, steps, people, by}]}], 'errors'}. Posts nothing."""
    company_id = _require_hr(user)
    book, rows, errors = _rows(company_id, text)
    chains: dict[str, dict[str, list]] = defaultdict(dict)       # type -> employee -> steps
    for r in rows:
        steps, bad = [], None
        for i, cell in enumerate(r['levels']):
            if not cell:
                continue
            s, why = book.step(r['employeeId'], cell)
            if why:
                bad = f'level {i + 1}: {why}'
                break
            steps.append(normalise_step(s))
        if bad:
            errors.append({'row': r['row'], 'message': bad})
            continue
        if not steps:
            errors.append({'row': r['row'], 'message': 'no approver at level 1'})
            continue
        if r['employeeId'] in chains[r['objectType']]:
            errors.append({'row': r['row'], 'message': f"{r['empCode']} appears twice for this request type"})
            continue
        chains[r['objectType']][r['employeeId']] = steps
    placed = {str(e['id']): (e['unit_now'] and str(e['unit_now']), e['branch_now'] and str(e['branch_now']))
              for e in _placed(company_id).values('id', 'unit_now', 'branch_now')}
    unit_people, branch_people = defaultdict(set), defaultdict(set)
    for eid, (u, b) in placed.items():
        if u:
            unit_people[u].add(eid)
        if b:
            branch_people[b].add(eid)
    # A flow by department also matches everyone in its sub-departments, so a department counts its whole subtree.
    children = defaultdict(list)
    for uid_, parent in OrgUnit.objects.for_company(company_id).values_list('id', 'parent_id'):
        if parent:
            children[str(parent)].append(str(uid_))

    def subtree(u: str, seen: set | None = None) -> set:
        seen = seen if seen is not None else set()
        if u in seen:
            return set()
        seen.add(u)
        out = set(unit_people.get(u, ()))
        for ch in children.get(u, ()):
            out |= subtree(ch, seen)
        return out
    unit_people = {u: subtree(u) for u in {*unit_people, *children}}
    unit_people = {u: p for u, p in unit_people.items() if p}
    unit_names = {str(k): v for k, v in OrgUnit.objects.for_company(company_id).values_list('id', 'name_en')}
    branch_names = {str(k): v for k, v in Branch.objects.for_company(company_id).values_list('id', 'name_en')}
    labels = {t.type: t.label for t in REQUEST_TYPES}
    out = []
    for t, by_emp in sorted(chains.items()):
        groups: dict[str, set] = defaultdict(set)
        for eid, steps in by_emp.items():
            groups[_key(steps)].add(eid)
        # The chain most employees share; on a tie, one without named people (it fits newcomers too).
        default_key = max(groups, key=lambda k: (len(groups[k]), '"userId"' not in k, k))
        flows = []
        for k, people in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if k == default_key:
                continue
            steps = json.loads(k)
            left = set(people)
            for unit, everyone in sorted(unit_people.items(), key=lambda kv: -len(kv[1])):
                if len(everyone) > 1 and everyone <= left:
                    flows.append(_flow(t, labels[t], f'{unit_names.get(unit, "department")}', {'orgUnitIds': [unit]},
                                       steps, len(everyone), 'department'))
                    left -= everyone
            for branch, everyone in sorted(branch_people.items(), key=lambda kv: -len(kv[1])):
                if len(everyone) > 1 and everyone <= left:
                    flows.append(_flow(t, labels[t], f'{branch_names.get(branch, "branch")}', {'branchIds': [branch]},
                                       steps, len(everyone), 'branch'))
                    left -= everyone
            ids = sorted(left)
            for n, i in enumerate(range(0, len(ids), MAX_PEOPLE)):
                chunk = ids[i:i + MAX_PEOPLE]
                label = ', '.join(step_label(s) for s in steps)[:50]
                flows.append(_flow(t, labels[t], f'{label} {n + 1}' if len(ids) > MAX_PEOPLE else label,
                                   {'employeeIds': chunk}, steps, len(chunk), 'people'))
        out.append({'objectType': t, 'typeLabel': labels[t], 'defaultSteps': json.loads(default_key),
                    'defaultLabel': ' → '.join(step_label(s) for s in json.loads(default_key)),
                    'people': len(by_emp), 'onDefault': len(groups[default_key]), 'flows': flows})
    return {'types': out, 'errors': errors, 'flowCount': sum(len(x['flows']) for x in out)}


def _flow(object_type: str, type_label: str, what: str, conditions: dict, steps: list, people: int, by: str) -> dict:
    name = f'{FLOW_PREFIX}: {type_label} – {what}'[:100]
    return {'name': name, 'conditions': {k: conditions.get(k, []) for k in
                                         ('employeeIds', 'groupIds', 'designationIds', 'orgUnitIds', 'branchIds')},
            'steps': steps, 'people': people, 'by': by,
            'stepsLabel': ' → '.join(step_label(s) for s in steps)}


def apply(user: AuthUser, text: str | None) -> dict:
    """POST /workflow/migrate/apply (the same export): the plan, all or nothing. Default chains are set; flows are
    created, or updated when a flow of that type and name exists -> {'defaults', 'created', 'updated'}."""
    from . import flow_admin
    p = plan(user, text)
    if p['errors']:
        raise BadRequestError('some rows have errors; nothing was applied', {'errors': p['errors']})
    company_id = company_id_of(user)
    created = updated = defaults = 0
    with transaction.atomic():
        for t in p['types']:
            current = WorkflowDefinition.objects.for_company(company_id).filter(object_type=t['objectType']) \
                .values_list('steps', flat=True).first()
            if current != t['defaultSteps']:
                flow_admin.set_default(user, t['objectType'], {'steps': [to_step_input(s) for s in t['defaultSteps']]})
                defaults += 1
            for f in t['flows']:
                body = {'name': f['name'], 'conditions': f['conditions'], 'steps': [to_step_input(s) for s in f['steps']]}
                existing = ApprovalFlow.objects.for_company(company_id).filter(object_type=t['objectType'], name=f['name']) \
                    .values_list('id', flat=True).first()
                if existing:
                    flow_admin.update_flow(user, str(existing), body)
                    updated += 1
                else:
                    flow_admin.create_flow(user, {**body, 'objectType': t['objectType']})
                    created += 1
        audit('import', 'approval_flow', actor_id=user.id,
              after={'source': 'rigo', 'defaults': defaults, 'created': created, 'updated': updated,
                     'types': [t['objectType'] for t in p['types']]})
    return {'defaults': defaults, 'created': created, 'updated': updated}


# ---------------------------------------------------------------- flows by person

def flows_for_person(user: AuthUser, employee_id: str) -> dict:
    """GET /workflow/flows?person=<employeeId> -> {'flows': [{id, objectType, name, as: ['initiator'|'approver']}]}:
    flows whose conditions name or match the person, and flows whose steps name them or a group they are in."""
    company_id = _require_hr(user)
    if not Employee.objects.for_company(company_id).filter(pk=employee_id).exists():
        return {'flows': []}
    uid = next((str(u) for u in employee_users([employee_id]).values_list('id', flat=True)), None)
    groups = {str(g) for g in UserGroupMember.objects.for_company(company_id).filter(user_id=uid)
              .values_list('group_id', flat=True)} if uid else set()
    s = subject_of(employee_id)
    out = []
    for f in ApprovalFlow.objects.for_company(company_id).order_by('object_type', 'name').values(
            'id', 'object_type', 'name', 'conditions', 'steps'):
        roles = []
        c = f['conditions'] or {}
        if any(c.get(k) for k in c) and match_score(c, employee_id, s) >= 0:
            roles.append('initiator')
        named = {m.get('userId') for st in f['steps'] or [] for m in members_of(st)}
        in_group = {m.get('groupId') for st in f['steps'] or [] for m in members_of(st)} & groups
        if (uid and uid in named) or in_group:
            roles.append('approver')
        if roles:
            out.append({'id': str(f['id']), 'objectType': f['object_type'], 'name': f['name'], 'as': roles})
    return {'flows': out}
