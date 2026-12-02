"""
Directory visibility and fields (AD-12; Rigo's Company Setup > Team Directory). The company setting people.directory
says which fields the directory shows, whether a person sees only their branch's or department's colleagues, which job
levels and people see everyone, and who is left out of the directory.

Who is not restricted: HR; the person's own card; people who report to the viewer; a viewer with a job level or a name
in the "can see everyone" lists. Everyone else sees only the allowed fields and, with branch or department
visibility, only colleagues of their branch or department. People on the hide list are left out for them, by search
and by id. The default (everything shown, everyone visible) is how the directory worked before.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from empora.company_settings.schemas import DIRECTORY_FIELDS, DirectoryPolicyIn, OrgChartPolicyIn
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.settings_store import get_setting
from empora.core.validation import plain, validate
from empora.db.models import Employee

# Directory field -> the columns of a directory row it controls (a column that is the person's identity stays).
FIELD_COLUMNS = {
    'photo': {'has_avatar': False},
    'department': {'unit_name': None, 'org_unit_id': None},
    'branch': {'branch_name': None, 'branch_id': None},
    'title': {'designation': None},
    'phone': {'work_phone': None},
    'email': {'work_email': None},
    'functionalTitle': {'functional_title': None},
}


def directory_settings(company_id: str) -> dict:
    return plain(validate(DirectoryPolicyIn, get_setting(company_id, 'people.directory') or {}))


@dataclass
class Viewer:
    """What one viewer may see of the directory."""
    policy: dict
    unrestricted: bool = False
    branch_id: str | None = None
    org_unit_id: str | None = None
    employee_id: str | None = None
    hidden: set[str] = field(default_factory=set)

    @property
    def enabled(self) -> bool:
        return self.unrestricted or self.policy['enabled']


def viewer_for(user: AuthUser, company_id: str | None = None) -> Viewer:
    company_id = company_id or company_id_of(user)
    policy = directory_settings(company_id)
    if has_role(user, 'hr'):
        return Viewer(policy, unrestricted=True)
    v = Viewer(policy, employee_id=user.employee_id, hidden=set(policy['hiddenEmployeeIds']))
    if user.employee_id:
        from empora.people.service import directory_rows
        level = (Employee.objects.for_company(company_id).filter(pk=user.employee_id)
                 .values_list('job_level_ref_id', flat=True).first())
        if user.employee_id in set(policy['seeAllEmployeeIds']) or (level and str(level) in set(policy['seeAllLevelIds'])):
            v.unrestricted = True
        else:
            place = directory_rows(company_id).filter(pk=user.employee_id).values('branch_id', 'org_unit_id').first() or {}
            v.branch_id = str(place['branch_id']) if place.get('branch_id') else None
            v.org_unit_id = str(place['org_unit_id']) if place.get('org_unit_id') else None
    return v


def restrict(qs, v: Viewer):
    """The directory rows this viewer may see (a queryset from directory_rows)."""
    if v.unrestricted:
        return qs
    if v.hidden:
        qs = qs.exclude(pk__in=[h for h in v.hidden if h != v.employee_id])
    mode = v.policy['visibility']
    if mode == 'branch':
        qs = qs.filter(branch_id=v.branch_id) if v.branch_id else qs.filter(pk=v.employee_id) if v.employee_id else qs.none()
    elif mode == 'department':
        qs = qs.filter(org_unit_id=v.org_unit_id) if v.org_unit_id else qs.filter(pk=v.employee_id) if v.employee_id else qs.none()
    return qs


def in_full(row: dict, v: Viewer) -> bool:
    """Whether the viewer sees this row with every field: HR and people who see everyone, their own row and the rows
    of the people who report to them."""
    return bool(v.unrestricted or str(row.get('id')) == v.employee_id
                or (v.employee_id and str(row.get('manager_id')) == v.employee_id))


def blank_fields(row: dict, v: Viewer) -> dict:
    """The row with the fields the directory does not show left empty. A person's own row, and one of someone who
    reports to the viewer, is shown in full."""
    if in_full(row, v):
        return row
    shown = set(v.policy['fields'])
    for name in DIRECTORY_FIELDS:
        if name in shown or name == 'name':
            continue
        row.update(FIELD_COLUMNS.get(name, {}))
    return row


ORG_CHART = 'people.orgChart'


def org_chart_audience(company_id: str) -> str:
    """Who may open the whole org chart: 'everyone', 'managers_hr' or 'hr' (the people.orgChart setting)."""
    return plain(validate(OrgChartPolicyIn, get_setting(company_id, ORG_CHART) or {}))['audience']


def org_chart_allowed(user: AuthUser, company_id: str | None = None) -> bool:
    """Whether this person may open the whole org chart. HR and administrators always may; with 'managers_hr' so may
    managers and heads (who hold the manager role)."""
    if has_role(user, 'hr'):
        return True
    company_id = company_id or user.company_id
    if not company_id:
        return False
    audience = org_chart_audience(company_id)
    return audience == 'everyone' or (audience == 'managers_hr' and has_role(user, 'manager'))
