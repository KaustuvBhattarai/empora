"""
Profile change requests and the company-wide change history (EV-8), as RigoHR's Data Change Request.

General and Critical: critical changes are the bank and ID sections and HR's own job, pay, exit, disciplinary and
calibration requests; everything else is general. Both lists filter by date, employee, section, action (worked out
from the change: a value only added is "add", one only cleared is "delete", anything else "edit") and who initiated
it ("self" for the employee's own request, "admin" for HR), and page.

The change history is EmployeeFieldHistory across every employee: what changed, before and after (already masked),
who changed it and when. Its section is the request's section for an approved request, "career" for a career event,
the bank or ID section for those fields edited by HR, and "record" for the rest of the employee record.

An HR user does not see HR-raised changes about themselves (SEC-A-02), in either list.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.db.models import BooleanField, Case, CharField, Count, F, OuterRef, Q, Subquery, Value, When
from django.db.models.expressions import RawSQL
from django.db.models.fields.json import KeyTextTransform
from django.http import HttpResponse

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import NPT
from empora.core.errors import ForbiddenError
from empora.core.validation import plain, validate
from empora.db.models import EmployeeFieldHistory, ProfileChangeRequest, WorkflowInstance
from empora.reports.csv import Table, cols, table_response

from .change_requests import CHANGE_TYPES, HR_ONLY_SECTIONS, REQ_COLS, req_row
from .profile import SECTION_LABEL, SECTIONS, SENSITIVE_SECTIONS
from .serializers import ChangeHistoryQueryIn, ChangeRequestsQueryIn

CRITICAL_SECTIONS = (*SENSITIVE_SECTIONS, *HR_ONLY_SECTIONS)
RECORD = 'record'
LABEL = {**SECTION_LABEL, RECORD: 'Employee record'}
# Fields of the employee record (history.EMPLOYEE_FIELDS labels) that belong to the bank and ID sections.
BANK_FIELDS = ('Bank', 'Bank branch', 'Bank account')
ID_FIELDS = ('SSF ID', 'PF number', 'CIT ID', 'PAN')
CSV_LIMIT = 20000
Status = ProfileChangeRequest.Status


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _query(serializer, query) -> dict:
    return plain(validate(serializer, {k: v for k, v in (query or {}).items() if v not in ('', None)}))


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _between(field: str, q: dict) -> Q:
    """`field` (a timestamp) on or after `from` and on or before `to`, as Nepal dates."""
    out = Q()
    if q.get('from'):
        out &= Q(**{f'{field}__gte': datetime.combine(_day(q['from']), time(0), tzinfo=NPT)})
    if q.get('to'):
        out &= Q(**{f'{field}__lt': datetime.combine(_day(q['to']) + timedelta(days=1), time(0), tzinfo=NPT)})
    return out


def _sections(view: str | None) -> list[dict]:
    """The sections a view can show, to filter by."""
    general = [s for s in SECTIONS if s not in CRITICAL_SECTIONS]
    keys = {'general': [*general, RECORD], 'critical': list(CRITICAL_SECTIONS)}.get(view, [*SECTIONS, *HR_ONLY_SECTIONS, RECORD])
    return [{'value': k, 'label': LABEL.get(k, k)} for k in dict.fromkeys(keys)]


# ---------------------------------------------------------------- change requests

def _has(side: str) -> RawSQL:
    """Whether any change of the request has a value on this side ('from' or 'to')."""
    path = f'$.changes[*] ? (@."{side}" != null && @."{side}" != "")'
    return RawSQL('jsonb_path_exists("profile_change_request"."summary", %s::jsonpath)', (path,), output_field=BooleanField())


def _requests(user: AuthUser, cid: str):
    qs = ProfileChangeRequest.objects.for_company(cid)
    if user.employee_id:
        qs = qs.exclude(employee_id=user.employee_id, section__in=HR_ONLY_SECTIONS)
    return qs.annotate(
        has_from=_has('from'), has_to=_has('to'), by_hr=KeyTextTransform('byHr', 'summary'),
    ).annotate(
        action=Case(When(Q(has_to=True, has_from=False), then=Value('add')),
                    When(Q(has_from=True, has_to=False), then=Value('delete')), default=Value('edit'), output_field=CharField()),
        initiated=Case(When(Q(by_hr='true') | Q(section__in=HR_ONLY_SECTIONS), then=Value('admin')), default=Value('self'),
                       output_field=CharField()),
    )


def _view_q(view: str | None, section_field: str = 'section') -> Q:
    critical = Q(**{f'{section_field}__in': CRITICAL_SECTIONS})
    return {'general': ~critical, 'critical': critical}.get(view, Q())


def _filters(q: dict, *, date_field: str, section_field: str = 'section') -> Q:
    out = _between(date_field, q)
    if q.get('employeeId'):
        out &= Q(employee_id=q['employeeId'])
    if q.get('section'):
        out &= Q(**{section_field: q['section']})
    if q.get('action'):
        out &= Q(action=q['action'])
    if q.get('initiatedBy'):
        out &= Q(initiated=q['initiatedBy'])
    return out


def change_requests(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/change-requests: a page of requests in a status (pending unless asked; 'all'), General or Critical
    (both when not asked), with the filters, the count of each status and each view from the same filters, and the
    sections to filter by. Each request has its action, who initiated it and whether it is critical."""
    cid = _hr(user)
    q = _query(ChangeRequestsQueryIn, query)
    status, view = q.get('status') or 'pending', q.get('view')
    base = _requests(user, cid).filter(_filters(q, date_field='created_at'))
    in_status = base if status == 'all' else base.filter(status=status)
    statuses = base.filter(_view_q(view)).aggregate(**{s: Count('pk', filter=Q(status=s)) for s in Status.values})
    counts = in_status.aggregate(general=Count('pk', filter=_view_q('general')), critical=Count('pk', filter=_view_q('critical')))
    qs = in_status.filter(_view_q(view))
    size, page = q['pageSize'], q['page']
    return {'requests': _request_rows(_ordered(qs)[(page - 1) * size:page * size]), 'total': qs.count(), 'page': page,
            'pageSize': size, 'statuses': statuses, 'counts': counts, 'sections': _sections(view)}


def all_requests(user: AuthUser, status: str = 'pending') -> list[dict]:
    """Every request in a status ('all' for every status), newest first, without paging (people.service.change_requests)."""
    cid = _hr(user)
    status = _query(ChangeRequestsQueryIn, {'status': status or 'pending'}).get('status') or 'pending'
    qs = _requests(user, cid)
    return _request_rows(_ordered(qs if status == 'all' else qs.filter(status=status)))


def _ordered(qs):
    instance = (WorkflowInstance.objects.for_company(OuterRef('company_id')).filter(object_type__in=CHANGE_TYPES, object_id=OuterRef('pk'))
                .order_by('-created_at').values('id')[:1])
    return (qs.annotate(employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                        requested_by_name=F('requested_by__name'), instance_id=Subquery(instance))
            .order_by('-created_at', '-id')
            .values(*REQ_COLS, 'employee_name', 'emp_code', 'requested_by_name', 'instance_id', 'action', 'initiated'))


def _request_rows(rows) -> list[dict]:
    from .service import _with_label
    out = []
    for r in rows:
        row = _with_label(req_row(r))
        row['initiatedBy'] = row.pop('initiated')
        row['critical'] = row['section'] in CRITICAL_SECTIONS
        out.append(row)
    return out


# ---------------------------------------------------------------- change history

def _history(user: AuthUser, cid: str):
    req = ProfileChangeRequest.objects.for_company(OuterRef('company_id')).filter(pk=OuterRef('ref_id'))
    qs = EmployeeFieldHistory.objects.for_company(cid).annotate(
        req_section=Subquery(req.values('section')[:1]),
        req_by_hr=Subquery(req.annotate(b=KeyTextTransform('byHr', 'summary')).values('b')[:1]),
    ).annotate(
        sec=Case(When(source=EmployeeFieldHistory.Source.CHANGE_REQUEST, req_section__isnull=False, then=F('req_section')),
                 When(source=EmployeeFieldHistory.Source.CAREER_EVENT, then=Value('career')),
                 When(field__in=BANK_FIELDS, then=Value('bank')), When(field__in=ID_FIELDS, then=Value('ids')),
                 default=Value(RECORD), output_field=CharField()),
        action=Case(When(Q(old_value__isnull=True) | Q(old_value=''), then=Value('add')),
                    When(Q(new_value__isnull=True) | Q(new_value=''), then=Value('delete')),
                    default=Value('edit'), output_field=CharField()),
        initiated=Case(When(Q(source=EmployeeFieldHistory.Source.CHANGE_REQUEST) & ~Q(req_by_hr='true')
                            & ~Q(req_section__in=HR_ONLY_SECTIONS), then=Value('self')),
                       default=Value('admin'), output_field=CharField()),
    )
    if user.employee_id:
        qs = qs.exclude(Q(employee_id=user.employee_id) & Q(sec__in=HR_ONLY_SECTIONS))
    return qs


def _history_selected(user: AuthUser, q: dict):
    cid = _hr(user)
    base = _history(user, cid).filter(_filters(q, date_field='changed_at', section_field='sec'))
    return base, base.filter(_view_q(q.get('view'), 'sec')).order_by('-changed_at', '-id')


_HISTORY_FIELDS = ('id', 'employee_id', 'field', 'old_value', 'new_value', 'source', 'changed_at', 'sec', 'action', 'initiated')


def _history_rows(qs) -> list[dict]:
    return [{'id': r['id'], 'employeeId': str(r['employee_id']), 'name': r['name'], 'code': r['code'], 'field': r['field'],
             'from': r['old_value'], 'to': r['new_value'], 'section': r['sec'], 'sectionLabel': LABEL.get(r['sec'], r['sec']),
             'action': r['action'], 'initiatedBy': r['initiated'], 'source': r['source'], 'changedBy': r['by'],
             'at': r['changed_at']}
            for r in qs.values(*_HISTORY_FIELDS, name=F('employee__name_en'), code=F('employee__emp_code'), by=F('changed_by__name'))]


def field_history(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/field-history: a page of every recorded change of every employee's record, newest first, with the
    count of General and Critical changes from the same filters and the sections to filter by."""
    q = _query(ChangeHistoryQueryIn, query)
    base, qs = _history_selected(user, q)
    counts = base.aggregate(general=Count('pk', filter=_view_q('general', 'sec')), critical=Count('pk', filter=_view_q('critical', 'sec')))
    size, page = q['pageSize'], q['page']
    return {'history': _history_rows(qs[(page - 1) * size:page * size]), 'total': qs.count(), 'page': page, 'pageSize': size,
            'counts': counts, 'sections': _sections(q.get('view'))}


HISTORY_CSV = (('date', 'Date', 'date'), ('time', 'Time'), ('code', 'Employee code'), ('name', 'Employee'),
               ('sectionLabel', 'Section'), ('field', 'Information'), ('from', 'Before'), ('to', 'After'),
               ('actionLabel', 'Action'), ('changedBy', 'Changed by'), ('initiatedLabel', 'Self or Admin'))


def field_history_csv(user: AuthUser, query: dict | None = None) -> HttpResponse:
    """GET /people/field-history.csv: every change the view and filters select (no paging), dates in Bikram Sambat."""
    q = _query(ChangeHistoryQueryIn, query)
    _base, qs = _history_selected(user, q)
    rows = _history_rows(qs[:CSV_LIMIT])
    for r in rows:
        at = r['at'].astimezone(NPT)
        r.update(date=at.date(), time=at.strftime('%H:%M'), actionLabel=r['action'].capitalize(),
                 initiatedLabel=r['initiatedBy'].capitalize())
    audit('export', 'employee_field_history', actor_id=user.id,
          after={'rows': len(rows), 'filters': {k: v for k, v in q.items() if k not in ('page', 'pageSize')}})
    return table_response(Table(cols(*HISTORY_CSV), rows, f"change-history-{q.get('view') or 'all'}"))
