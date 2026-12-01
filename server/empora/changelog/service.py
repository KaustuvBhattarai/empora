"""
The company-wide change log (docs/rigo-parity/10-admin.md AD-8, Rigo's Security and Audit › Change Logs), read from the
audit log and the employee field history, in three streams:

- signins: sign-ins and accounts. Sign-ins (and failed ones), password and two-step changes, company switches and
  sessions ended, accounts and memberships created or changed, custom roles given or taken away.
- records: employee records. Every field change of the employee record (EmployeeFieldHistory, the same rows as the
  change history of EV-8), plus pay assignments and leave balance adjustments from the audit log. Pay is shown only to
  people with payroll rights.
- settings: company settings and setup lists (branches, departments, job titles and levels, leave types, approval
  flows, shifts, pay heads, roles and the others in SETTINGS).

A row's company is the request context written with it (empora.core.audit_context). An older row without one counts
when it is about an account (sign-ins), an employee (records) or a setup row (settings) of the company; a settings save
of an older row cannot be placed and is left out. There is no location: Empora keeps no geo-IP database, so the address
and the device are shown instead.

Pages are newest first and say whether there are more (no total, so a large audit log is never counted).
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from django.db.models import CharField, F, Q, TextField
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from django.http import HttpResponse
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, describe_user_agent, has_module, has_role
from empora.core.clock import NPT
from empora.core.errors import ForbiddenError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import AppUser, AuditLog, CompanyMembership, Employee, EmployeeAssignment
from empora.reports.csv import Table, cols, table_response

STREAMS = ('signins', 'records', 'settings')
CSV_LIMIT = 20000
VALUE_MAX = 200

# ---------------------------------------------------------------- what each stream reads

SIGNIN_TABLES = ('app_user', 'session', 'company_membership', 'company_role_member', 'sign_in_pin', 'password_reset_token')
SIGNIN_SECTIONS = {'app_user': 'Accounts', 'session': 'Sessions', 'company_membership': 'Company access',
                   'company_role_member': 'Custom roles', 'sign_in_pin': 'PINs', 'password_reset_token': 'Password resets'}
# Audit actions that are bookkeeping, not something a person did to an account.
SIGNIN_NOISE = ('password_rehash', 'tour_seen', 'login_password_ok')
SIGNIN_LABEL = {
    'login': 'Signed in', 'owner_login': 'Support signed in', 'login_failed': 'Sign-in failed',
    'login_2fa_failed': 'Two-step code wrong', 'login_locked': 'Sign-in paused after failed attempts',
    'password_change': 'Password changed', 'password_reset': 'Password reset', 'company_switch': 'Switched company',
    'session_revoke': 'Signed out a device', 'session_revoke_others': 'Signed out other devices',
    'two_factor_enable': 'Two-step sign-in on', 'two_factor_disable': 'Two-step sign-in off',
    'two_factor_reset': 'Two-step sign-in reset', 'two_factor_recovery_codes': 'New recovery codes',
    'create': 'Created', 'update': 'Changed', 'assign': 'Role given', 'unassign': 'Role taken away',
    'refused': 'Refused',
}

# Setup tables and their section names (Rigo's System Settings sections).
SETTINGS: dict[str, str] = {
    'company_setting': 'Company settings', 'company': 'Company', 'branch': 'Branches', 'org_unit': 'Departments',
    'designation': 'Job titles', 'job_level': 'Levels', 'job_family': 'Job families', 'business_unit': 'Units',
    'work_location': 'Locations', 'cost_centre': 'Cost centres', 'leave_type': 'Leave types',
    'approval_flow': 'Approval flows', 'workflow_definition': 'Approval flows', 'user_group': 'User groups',
    'holiday': 'Holidays', 'holiday_calendar': 'Holidays', 'shift': 'Shifts', 'shift_pattern': 'Shifts',
    'worker_category': 'Worker categories', 'ot_type': 'Overtime', 'ot_auto_rule': 'Overtime',
    'allowance_type': 'Allowances', 'allowance_rule': 'Allowances', 'salary_component': 'Pay heads',
    'salary_structure': 'Salary structures', 'salary_structure_version': 'Salary structures', 'loan_scheme': 'Loans',
    'company_policy': 'Policies', 'document_category': 'Document categories', 'location': 'Locations',
    'remote_category': 'Remote areas', 'rule_version': 'Statutory rules', 'notification_template': 'Messages',
    'letter_template': 'Letters', 'gl_account': 'Accounts', 'gl_mapping': 'Accounts', 'expense_category': 'Expenses',
    'expense_limit': 'Expenses', 'tada_rate': 'Travel rates', 'helpdesk_category': 'Helpdesk',
    'grievance_category': 'Grievances', 'company_role': 'Roles', 'festival_rule': 'Festival allowance',
    'pay_matrix': 'Pay matrix', 'insurance_policy': 'Insurance', 'access_system': 'Systems and access',
    'access_system_role': 'Systems and access', 'access_group': 'Systems and access', 'licence_type': 'Licences',
    'disciplinary_stage': 'Disciplinary', 'pay_change_reason': 'Pay change reasons', 'device': 'Devices',
    'kiosk': 'Kiosks', 'engage_setting': 'Engagement',
}
# Setup tables an older row (without a request context) can be placed in a company by: the row's id is one of the
# company's rows of that table.
_PLACEABLE = {
    'branch': 'Branch', 'org_unit': 'OrgUnit', 'designation': 'Designation', 'job_level': 'JobLevel',
    'job_family': 'JobFamily', 'business_unit': 'BusinessUnit', 'work_location': 'WorkLocation', 'leave_type': 'LeaveType',
    'company_role': 'CompanyRole',
}

# Employee-record audit rows beyond the field history: (table, section, label, pay only, how the employee is found).
RECORD_AUDITS = (
    ('salary_assignment', 'salary', 'Pay', True, 'row'),
    ('leave_ledger', 'leave', 'Leave balance', False, 'after'),
)
RECORD_EXTRA_LABEL = {'salary': 'Pay', 'leave': 'Leave balance'}


class ChangesQueryIn(serializers.Serializer):
    stream = serializers.ChoiceField(STREAMS)
    employeeId = serializers.UUIDField(required=False)
    actorId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    section = serializers.CharField(max_length=60, required=False)
    action = serializers.CharField(max_length=60, required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=200, default=50)


ChangesQueryIn._declared_fields['from'] = IsoDateField(required=False)
ChangesQueryIn._declared_fields['to'] = IsoDateField(required=False)


def _hr(user: AuthUser) -> str:
    if user.must_change_password:
        raise ForbiddenError('password change required')
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr or admin')
    return company_id_of(user)


def _query(query) -> dict:
    return plain(validate(ChangesQueryIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _between(field: str, q: dict) -> Q:
    out = Q()
    if q.get('from'):
        out &= Q(**{f'{field}__gte': datetime.combine(_day(q['from']), time(0), tzinfo=NPT)})
    if q.get('to'):
        out &= Q(**{f'{field}__lt': datetime.combine(_day(q['to']) + timedelta(days=1), time(0), tzinfo=NPT)})
    return out


def _text_ids(qs, field: str = 'id'):
    """A subquery of uuids as text, to compare with audit_log.row_id."""
    return qs.annotate(_t=Cast(field, TextField())).values('_t')


# ---------------------------------------------------------------- values shown

def _plain(v, employee_id: str | None, reveal: bool) -> str:
    """A value as words: a protected (encrypted) amount block is opened for a viewer who may see pay (the same rule as
    the pay history of the employee record: payroll rights) and is "(protected)" for anyone else; a dict or list
    becomes "field: value" pairs."""
    if isinstance(v, dict):
        if isinstance(v.get('protected'), str):
            opened = None
            if reveal and employee_id:
                from empora.payroll.salary_history import reveal_amounts
                opened = reveal_amounts(employee_id, v)
            return _plain(opened, employee_id, reveal) if opened is not None else '(protected)'
        return ', '.join(f'{k}: {_plain(x, employee_id, reveal)}' for k, x in v.items()
                         if not str(k).startswith('_') and x not in (None, ''))
    if isinstance(v, (list, tuple)):
        return '; '.join(t for t in (_plain(x, employee_id, reveal) for x in v) if t)
    if isinstance(v, bool):
        return 'Yes' if v else 'No'
    return str(v)


def _show(v, employee_id: str | None = None, reveal: bool = False) -> str | None:
    if v is None or v == '':
        return None
    s = v if isinstance(v, str) else _plain(v, employee_id, reveal)
    if not s:
        return None
    return s if len(s) <= VALUE_MAX else s[:VALUE_MAX - 1] + '…'


_HIDDEN_KEYS = ('password', 'secret', 'token', 'hash', 'totp', 'recovery', 'pin', 'baseamounts', 'amounts', 'enc')


def _hidden(key: str) -> bool:
    k = key.lower()
    return any(h in k for h in _HIDDEN_KEYS)


def _changes(before, after, employee_id: str | None = None, reveal: bool = False) -> list[dict]:
    """Field by field: what was there and what is there now. Keys starting with '_' are bookkeeping; secrets show as
    changed, never their value. Protected pay amounts are opened only for `reveal` (a viewer with payroll rights)."""
    b = before if isinstance(before, dict) else ({} if before is None else {'value': before})
    a = after if isinstance(after, dict) else ({} if after is None else {'value': after})
    out = []
    for k in dict.fromkeys([*b, *a]):
        if str(k).startswith('_') or b.get(k) == a.get(k):
            continue
        blob = any(isinstance(x.get(k), dict) and 'protected' in x[k] for x in (b, a))
        if _hidden(str(k)) and not (reveal and employee_id and blob):
            out.append({'field': k, 'from': '(protected)' if b.get(k) is not None else None,
                        'to': '(protected)' if a.get(k) is not None else None})
        else:
            out.append({'field': k, 'from': _show(b.get(k), employee_id, reveal), 'to': _show(a.get(k), employee_id, reveal)})
    return out[:40]


def _audit_rows(qs, cut: int) -> list[dict]:
    return list(qs.order_by('-id').values('id', 'occurred_at', 'actor_id', 'action', 'table_name', 'row_id', 'before',
                                          'after', ip=F('context__ip'), ua=F('context__user_agent'),
                                          channel=F('context__channel'))[:cut])


def _names(cid: str, user_ids) -> dict[str, str]:
    """Names of people who can act in the company. The owner (support) account is not among them, so its rows show
    no name."""
    ids = {str(x) for x in user_ids if x}
    return {str(i): n for i, n in AppUser.objects.for_company(cid).filter(pk__in=ids).values_list('id', 'name')} if ids else {}


def _employees(cid: str, ids) -> dict[str, dict]:
    ids = {str(x) for x in ids if x}
    if not ids:
        return {}
    return {str(e['id']): e for e in Employee.objects.for_company(cid).filter(pk__in=ids).values('id', 'name_en', 'emp_code')}


def _base(r: dict, stream: str, actors: dict) -> dict:
    return {'id': f"a{r['id']}", 'at': r['occurred_at'], 'stream': stream, 'action': r['action'],
            'changedById': str(r['actor_id']) if r['actor_id'] else None,
            'changedBy': actors.get(str(r['actor_id'])) if r['actor_id'] else None,
            'ip': r.get('ip'), 'device': describe_user_agent(r['ua']) if r.get('ua') else None, 'channel': r.get('channel')}


# ---------------------------------------------------------------- sign-ins and accounts

def _signins(cid: str, q: dict, cut: int) -> list[dict]:
    accounts = _text_ids(AppUser.objects.home_of(cid))
    members = _text_ids(CompanyMembership.objects.for_company(cid), 'user_id')
    qs = (AuditLog.objects.filter(table_name__in=SIGNIN_TABLES).exclude(action__in=SIGNIN_NOISE)
          .filter(Q(context__company_id=cid)
                  | Q(context__company_id__isnull=True) & (Q(row_id__in=accounts) | Q(row_id__in=members)))
          .filter(_between('occurred_at', q)))
    if q.get('actorId'):
        qs = qs.filter(actor_id=q['actorId'])
    if q.get('action'):
        qs = qs.filter(action=q['action'])
    if q.get('employeeId'):
        linked = [str(x) for x in AppUser.objects.home_of(cid).filter(employee_id=q['employeeId']).values_list('id', flat=True)]
        linked += [str(x) for x in CompanyMembership.objects.for_company(cid).filter(employee_id=q['employeeId'])
                   .values_list('user_id', flat=True)]
        qs = qs.filter(Q(row_id__in=linked) | Q(actor_id__in=linked))
    if q.get('section'):
        qs = qs.filter(table_name=q['section'])
    rows = _audit_rows(qs, cut)
    names = _names(cid, [r['actor_id'] for r in rows] + [r['row_id'] for r in rows if r['table_name'] != 'session'
                                                    or r['action'] == 'company_switch'])
    out = []
    for r in rows:
        row = _base(r, 'signins', names)
        about = r['row_id'] if r['table_name'] != 'session' or r['action'] == 'company_switch' else r['actor_id']
        row.update(section=r['table_name'], sectionLabel=SIGNIN_LABEL.get(r['action'], r['action'].replace('_', ' ').capitalize()),
                   subjectId=str(about) if about else None, subject=names.get(str(about)) if about else None,
                   changes=[] if r['action'] in ('login', 'owner_login', 'login_failed', 'login_2fa_failed')
                   else _changes(r['before'], r['after']))
        out.append(row)
    return out


# ---------------------------------------------------------------- settings

def _settings(cid: str, q: dict, cut: int) -> list[dict]:
    from empora.db import models as m
    older = Q()
    for table, model in _PLACEABLE.items():
        older |= Q(table_name=table, row_id__in=_text_ids(getattr(m, model).objects.for_company(cid)))
    qs = (AuditLog.objects.filter(table_name__in=list(SETTINGS))
          .filter(Q(context__company_id=cid) | Q(context__company_id__isnull=True) & older)
          .filter(_between('occurred_at', q)))
    if q.get('actorId'):
        qs = qs.filter(actor_id=q['actorId'])
    if q.get('action'):
        qs = qs.filter(action=q['action'])
    if q.get('section'):
        tables = [t for t, label in SETTINGS.items() if t == q['section'] or label == q['section']]
        qs = qs.filter(table_name__in=tables)
    rows = _audit_rows(qs, cut)
    names = _names(cid, (r['actor_id'] for r in rows))
    out = []
    for r in rows:
        row = _base(r, 'settings', names)
        after = r['after'] if isinstance(r['after'], dict) else {}
        before = r['before'] if isinstance(r['before'], dict) else {}
        label = next((x.get(k) for x in (after, before) for k in ('nameEn', 'name', 'name_en', 'title', 'code')
                      if isinstance(x.get(k), str)), None)
        subject = r['row_id'] if r['table_name'] == 'company_setting' else label
        row.update(section=r['table_name'], sectionLabel=SETTINGS.get(r['table_name'], r['table_name']),
                   subjectId=r['row_id'], subject=subject, changes=_changes(r['before'], r['after']))
        out.append(row)
    return out


# ---------------------------------------------------------------- employee records

def _branch_employees(cid: str, branch_id) -> list[str]:
    from empora.core.clock import npt_today
    today = npt_today()
    return [str(x) for x in EmployeeAssignment.objects.for_company(cid).filter(branch_id=branch_id, valid__contains=today)
            .values_list('employee_id', flat=True)]


def _records(user: AuthUser, cid: str, q: dict, cut: int) -> list[dict]:
    from empora.people.change_register import LABEL, _history
    pay = has_module(user, 'payroll')
    only = None
    if q.get('branchId'):
        only = _branch_employees(cid, q['branchId'])
    section = q.get('section')

    # The field history (EV-8's change history): employee record fields, profile requests, career events.
    hist = _history(user, cid).filter(_between('changed_at', q))
    if not pay:
        hist = hist.exclude(sec='salary')
    if q.get('employeeId'):
        hist = hist.filter(employee_id=q['employeeId'])
    if only is not None:
        hist = hist.filter(employee_id__in=only)
    if q.get('actorId'):
        hist = hist.filter(changed_by_id=q['actorId'])
    if q.get('action'):
        hist = hist.filter(action=q['action'])
    if section:
        hist = hist.filter(sec=section)
    hist_rows = list(hist.order_by('-changed_at', '-id').values(
        'id', 'employee_id', 'field', 'old_value', 'new_value', 'changed_at', 'sec', 'action', 'changed_by_id')[:cut])

    # Pay assignments and leave adjustments from the audit log.
    audit_rows: list[dict] = []
    staff = _text_ids(Employee.objects.for_company(cid))
    for table, sec, _label, pay_only, how in RECORD_AUDITS:
        if (pay_only and not pay) or (section and section != sec) or q.get('action') not in (None, 'edit', 'add'):
            continue
        qs = AuditLog.objects.filter(table_name=table).filter(_between('occurred_at', q))
        key = F('row_id') if how == 'row' else KeyTextTransform('employeeId', 'after')
        qs = qs.annotate(emp=Cast(key, CharField())).filter(emp__in=staff)
        if table == 'leave_ledger':
            qs = qs.filter(action='adjust')
        if q.get('employeeId'):
            qs = qs.filter(emp=q['employeeId'])
        if only is not None:
            qs = qs.filter(emp__in=only)
        if q.get('actorId'):
            qs = qs.filter(actor_id=q['actorId'])
        for r in qs.order_by('-id').values('id', 'occurred_at', 'actor_id', 'action', 'table_name', 'row_id', 'before',
                                           'after', 'emp', ip=F('context__ip'), ua=F('context__user_agent'),
                                           channel=F('context__channel'))[:cut]:
            r['sec'] = sec
            audit_rows.append(r)

    names = _names(cid, [r['changed_by_id'] for r in hist_rows] + [r['actor_id'] for r in audit_rows])
    people = _employees(cid, [r['employee_id'] for r in hist_rows] + [r['emp'] for r in audit_rows])
    out = []
    for r in hist_rows:
        e = people.get(str(r['employee_id']), {})
        out.append({'id': f"h{r['id']}", 'at': r['changed_at'], 'stream': 'records', 'action': r['action'],
                    'section': r['sec'], 'sectionLabel': LABEL.get(r['sec'], r['sec']),
                    'subjectId': str(r['employee_id']), 'subject': e.get('name_en'), 'subjectCode': e.get('emp_code'),
                    'changes': [{'field': r['field'], 'from': _show(r['old_value']), 'to': _show(r['new_value'])}],
                    'changedById': str(r['changed_by_id']) if r['changed_by_id'] else None,
                    'changedBy': names.get(str(r['changed_by_id'])), 'ip': None, 'device': None, 'channel': None})
    for r in audit_rows:
        e = people.get(str(r['emp']), {})
        row = _base(r, 'records', names)
        row.update(action='edit' if r['action'] in ('update', 'adjust') else 'add' if r['action'] == 'create' else r['action'],
                   section=r['sec'], sectionLabel=RECORD_EXTRA_LABEL[r['sec']], subjectId=str(r['emp']),
                   subject=e.get('name_en'), subjectCode=e.get('emp_code'),
                   changes=_changes(r['before'], {k: v for k, v in (r['after'] or {}).items() if k != 'employeeId'}
                                    if isinstance(r['after'], dict) else r['after'], str(r['emp']), pay))
        out.append(row)
    out.sort(key=lambda x: x['at'], reverse=True)
    return out[:cut]


# ---------------------------------------------------------------- the page and the CSV

def _rows(user: AuthUser, cid: str, q: dict, cut: int) -> list[dict]:
    stream = q['stream']
    if stream == 'signins':
        return _signins(cid, q, cut)
    if stream == 'settings':
        return _settings(cid, q, cut)
    return _records(user, cid, q, cut)


def sections(user: AuthUser, stream: str) -> list[dict]:
    if stream == 'signins':
        return [{'value': t, 'label': SIGNIN_SECTIONS[t]} for t in SIGNIN_TABLES]
    if stream == 'settings':
        return [{'value': label, 'label': label} for label in dict.fromkeys(SETTINGS.values())]
    from empora.people.change_register import _sections
    out = [s for s in _sections(None) if has_module(user, 'payroll') or s['value'] != 'salary']
    out += [{'value': 'leave', 'label': 'Leave balance'}]
    return out


def changes(user: AuthUser, query: dict | None = None) -> dict:
    """GET /audit/changes: one page of a stream, newest first, with whether there are more and the sections to filter
    by."""
    cid = _hr(user)
    q = _query(query)
    size, page = q['pageSize'], q['page']
    rows = _rows(user, cid, q, page * size + 1)
    return {'stream': q['stream'], 'rows': rows[(page - 1) * size:page * size], 'page': page, 'pageSize': size,
            'hasMore': len(rows) > page * size, 'sections': sections(user, q['stream'])}


CSV = (('date', 'Date', 'date'), ('time', 'Time'), ('sectionLabel', 'Section'), ('subject', 'About'),
       ('subjectCode', 'Employee code'), ('field', 'Information'), ('from', 'Before'), ('to', 'After'),
       ('action', 'Action'), ('changedBy', 'Changed by'), ('ip', 'Address'), ('device', 'Device'))


def changes_csv(user: AuthUser, query: dict | None = None) -> HttpResponse:
    """GET /audit/changes?format=csv: every row the stream and filters select (no paging, at most CSV_LIMIT), one line
    per changed field, dates in Bikram Sambat. The download is audited."""
    cid = _hr(user)
    q = _query(query)
    out = []
    for r in _rows(user, cid, q, CSV_LIMIT):
        at = r['at'].astimezone(NPT)
        base = {**r, 'date': at.date(), 'time': at.strftime('%H:%M'), 'subjectCode': r.get('subjectCode')}
        for ch in r['changes'] or [{'field': None, 'from': None, 'to': None}]:
            out.append({**base, **ch})
    audit('export', 'audit_log', actor_id=user.id,
          after={'stream': q['stream'], 'rows': len(out),
                 'filters': {k: v for k, v in q.items() if k not in ('page', 'pageSize', 'stream')}})
    return table_response(Table(cols(*CSV), out, f"change-log-{q['stream']}"))

