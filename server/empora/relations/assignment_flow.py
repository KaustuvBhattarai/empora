"""
Approval of acting and deputation (CH-9), as RigoHR's Acting Employees and Employees on Deputation: when the company
has an approval flow for 'acting' or 'deputation' (Settings, Approval flows), an appointment waits for it (status
pending, shown as Waiting) and starts only once approved; ending one early or cancelling it waits the same way
(end_request). Without a flow HR records them directly, as before.

The approval's object is the assignment itself for an appointment, and end_request.id for an early end, so each
approval has its own object.
"""
from __future__ import annotations

from django.db.models import F, Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.bsdate import bs_label
from empora.core.errors import ConflictError, NotFoundError
from empora.db.models import ApprovalFlow, EmployeeTempAssignment, WorkflowDefinition
from empora.notifications.service import notify

TKind = EmployeeTempAssignment.Kind
TStatus = EmployeeTempAssignment.Status
OBJECT_TYPES = (TKind.ACTING, TKind.DEPUTATION)
LABEL = {TKind.ACTING: 'Acting', TKind.DEPUTATION: 'Deputation'}


def needs_approval(company_id: str, kind: str) -> bool:
    """Whether the company has configured an approval flow for this kind (a flow, or a chain under Approval flows)."""
    return (ApprovalFlow.objects.for_company(company_id).filter(object_type=kind, active=True).exists()
            or WorkflowDefinition.objects.for_company(company_id).filter(object_type=kind).exists())


def _row_of(company_id: str | None, object_id: str):
    """(the assignment, 'start' or 'end') an approval is about. Read by the id of the approval being decided (its
    company is the approval's); everything after is scoped to it."""
    qs = (EmployeeTempAssignment.objects.for_company(company_id) if company_id
          else EmployeeTempAssignment.objects).select_for_update()
    a = qs.filter(pk=object_id).first()
    if a is not None:
        return a, 'start'
    a = qs.filter(end_request__id=str(object_id)).first()
    if a is not None:
        return a, 'end'
    return None, None


def _what(a) -> str:
    if a.kind == TKind.ACTING:
        return f'acting as {a.designation}'
    place = ', '.join(x for x in (a.branch.name_en if a.branch_id else None, a.org_unit.name_en if a.org_unit_id else None) if x)
    return f'deputation to {place}' if place else 'deputation'


def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision handler (inside the decision's transaction)."""
    from . import services
    a, side = _row_of(None, object_id)
    if a is None:
        raise NotFoundError('assignment not found')
    cid, actor = str(a.company_id), str(ctx.actor_id)
    if side == 'start':
        if a.status != TStatus.PENDING:
            raise ConflictError(f'this assignment is already {a.status}')
        maker = str(a.created_by_id) if a.created_by_id else None
        if state == 'approved':
            services.activate_assignment(a, actor_id=actor)
            new = TStatus.ACTIVE
        else:
            new = TStatus.CANCELLED if actor == maker else TStatus.DECLINED
            EmployeeTempAssignment.objects.for_company(cid).filter(pk=a.pk).update(status=new, ended_at=Now())
        audit(str(state), 'employee_temp_assignment', actor_id=actor, row_id=str(a.pk), after={'status': str(new), 'reason': ctx.reason})
        what = _what(a)
    else:
        req = a.end_request or {}
        maker = req.get('requestedBy')
        if state == 'approved':
            services.apply_end(a, req, actor_id=actor)
        else:
            EmployeeTempAssignment.objects.for_company(cid).filter(pk=a.pk).update(end_request=None)
        audit(f'end_{state}', 'employee_temp_assignment', actor_id=actor, row_id=str(a.pk),
              after={'endDate': req.get('endDate'), 'cancel': bool(req.get('cancel')), 'reason': ctx.reason})
        what = f"{'cancelling' if req.get('cancel') else 'ending'} {_what(a)}"
    if maker and maker != actor:
        notify(company_id=cid, user_id=maker, template=f'relations.assignment.{state}',
               title=f'{LABEL[a.kind]} approved' if state == 'approved' else f'{LABEL[a.kind]} not approved',
               body=(f'{what.capitalize()} for {a.employee.name_en} was approved.' if state == 'approved'
                     else f"{what.capitalize()} for {a.employee.name_en} was not approved: {ctx.reason or 'no reason given'}"),
               payload={'assignmentId': str(a.pk)})


def _assignment(inst: dict):
    cid = inst['company_id']
    oid = str(inst['object_id'])
    return (EmployeeTempAssignment.objects.for_company(cid).filter(Q(pk=oid) | Q(end_request__id=oid))
            .values('id', 'kind', 'designation', 'job_level', 'start_date', 'end_date', 'reason', 'letter_no', 'commute_days',
                    'note', 'end_request', 'created_by_id', employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                    branch_name=F('branch__name_en'), unit_name=F('org_unit__name_en'))
            .first())


def summarise(inst: dict) -> dict:
    """The approval inbox card: who, what, the period, and for an early end the new end date."""
    a = _assignment(inst)
    if not a:
        return {}
    oid = str(inst['object_id'])
    ending = str(a['id']) != oid
    where = (a['designation'] if a['kind'] == TKind.ACTING
             else ', '.join(x for x in (a['branch_name'], a['unit_name']) if x))
    label = 'Acting as' if a['kind'] == TKind.ACTING else 'Deputation to'
    lines = [{'label': 'Period', 'value': f"{bs_label(a['start_date'])} to {bs_label(a['end_date'])}"}]
    for key, lbl in (('job_level', 'Acting level'), ('reason', 'Reason'), ('letter_no', 'Letter'), ('commute_days', 'Commute days'),
                     ('note', 'Note')):
        if a[key] not in (None, ''):
            lines.append({'label': lbl, 'value': str(a[key])})
    req = a['end_request'] or {}
    if ending:
        headline = f"{'Cancel' if req.get('cancel') else 'End early'}: {label.lower()} {where}"
        if not req.get('cancel'):
            lines.insert(0, {'label': 'New end date', 'value': bs_label(req.get('endDate'))})
    else:
        headline = f'{label} {where}'
    return {'headline': headline, 'detail': f"{a['employee_name']} ({a['emp_code']})", 'kind': a['kind'], 'lines': lines,
            'assignmentId': str(a['id']), 'ending': ending}


def makers(inst: dict) -> set[str]:
    a = _assignment(inst)
    if not a:
        return set()
    if str(a['id']) != str(inst['object_id']):
        who = (a['end_request'] or {}).get('requestedBy')
        return {str(who)} if who else set()
    return {str(a['created_by_id'])} if a['created_by_id'] else set()


def parties(inst: dict) -> set[str]:
    """The employee it is about (they never approve their own appointment)."""
    r = (EmployeeTempAssignment.objects.for_company(inst['company_id'])
         .filter(Q(pk=str(inst['object_id'])) | Q(end_request__id=str(inst['object_id']))).values_list('employee_id', flat=True).first())
    return {str(r)} if r else set()


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    extra = [s['detail']] if s.get('detail') else []
    extra += [f"{x['label']}: {x['value']}" for x in (s.get('lines') or [])[:3]]
    return {'main': s.get('headline') or 'Acting or deputation', 'extra': extra}


def withdraw(user, object_id: str) -> dict:
    """The request withdrawn from the approvals tracker: an appointment waiting is cancelled; an early end waiting is
    dropped and the assignment runs on."""
    from django.db import transaction

    from empora.core.auth import company_id_of
    from empora.workflow.service import cancel_workflow
    from . import services
    services._require_hr(user)
    cid = company_id_of(user)
    with transaction.atomic():
        a, side = _row_of(cid, object_id)
        if a is None:
            raise NotFoundError('assignment not found')
        if side == 'start':
            return services.end_assignment(user, str(a.pk), {})
        cancel_workflow(a.kind, str(object_id))
        EmployeeTempAssignment.objects.for_company(cid).filter(pk=a.pk).update(end_request=None)
        audit('withdraw_end', 'employee_temp_assignment', actor_id=user.id, row_id=str(a.pk))
    return {'ok': True}


def register() -> None:
    """Wire the decision handler, inbox summary, makers and parties (called from RelationsConfig.ready)."""
    from empora.workflow.services import (register_card, register_handler, register_makers, register_parties,
                                          register_summariser)
    for t in OBJECT_TYPES:
        register_handler(t, decided)
        register_summariser(t, summarise)
        register_makers(t, makers)
        register_parties(t, parties)
        register_card(t, _card)
