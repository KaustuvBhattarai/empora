"""
The disciplinary ladder (CH-18), as RigoHR's Disciplinary Action: a case moves Counselling, then Verbal warning, then
Written warning (First, Second, Third; delivered by e-mail or in person), then Take action (a stage of the action list:
Stop promotions, Grade stop, Suspension, Termination), then Close. Each step keeps its date, the people (by, in
presence of, authorised by), its note (encrypted like the case's other texts) and a file.

It runs beside the Labour Act flow (relations/services.py): an action is a punishment, so like a decision it needs a
show-cause notice and its reply period first (Labour Act 2074 Sec 135), or HR's confirmation that one was served
outside Empora. Suspension and termination are applied through Decide (with the second HR approval and the exit for a
termination); Stop promotions and Grade stop are dated blocks that career events check (assert_not_blocked). Close
decides the case through the same decision path, so it also waits for a second HR user when maker-checker is on.
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import F

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.bsdate import bs_label
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.settings_store import get_setting, put_setting
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Designation, DisciplinaryCase, DisciplinaryStage, DisciplinaryStep, Employee

CStatus = DisciplinaryCase.Status
Effect = DisciplinaryStage.Effect
LADDER_KEY = 'relations.disciplinaryLadder'
STEPS = ('counselling', 'verbal', 'written', 'action', 'close')
# RigoHR's four stages (renamable) and its written warning levels.
DEFAULT_LADDER = {'names': {'counselling': 'Counselling', 'verbal': 'Verbal warning', 'written': 'Written warning',
                            'action': 'Take action'},
                  'writtenLevels': ['First', 'Second', 'Third']}
ACTION_EFFECTS = (Effect.SUSPENSION, Effect.TERMINATION, Effect.STOP_PROMOTION, Effect.GRADE_STOP)
BLOCK_EFFECTS = (Effect.STOP_PROMOTION, Effect.GRADE_STOP)
DECIDE_EFFECTS = (Effect.SUSPENSION, Effect.TERMINATION)
DELIVERY_LABEL = {'email': 'E-mail', 'in_person': 'In person'}
TABS = ('open', 'counselling', 'verbal', 'written', 'action', 'closed')


def ladder_of(company_id: str) -> dict:
    v = get_setting(company_id, LADDER_KEY)
    v = v if isinstance(v, dict) else {}
    names = {**DEFAULT_LADDER['names'], **(v.get('names') or {})}
    levels = v.get('writtenLevels') or DEFAULT_LADDER['writtenLevels']
    return {'names': names, 'writtenLevels': list(levels)}


def save_ladder(company_id: str, user_id: str, value: dict) -> None:
    before = ladder_of(company_id)
    put_setting(company_id, LADDER_KEY, value, updated_by=user_id)
    audit('update', 'company_setting', actor_id=user_id, row_id=LADDER_KEY, before=before, after=value)


def _aad(company_id: str, case_id: str, step_id: str) -> str:
    from .services import case_aad
    return case_aad(company_id, case_id, f'step:{step_id}')


def step_label(kind: str, level: int | None, stage_name: str | None, ladder: dict) -> str:
    if kind == 'close':
        return 'Close'
    if kind == 'written' and level:
        levels = ladder['writtenLevels']
        lvl = levels[level - 1] if level <= len(levels) else str(level)
        return f"{ladder['names']['written']} ({lvl})"
    if kind == 'action' and stage_name:
        return f"{ladder['names']['action']}: {stage_name}"
    return ladder['names'].get(kind, kind)


def steps_of(company_id: str, case_id: str) -> list[dict]:
    """The case's steps, oldest first, for HR."""
    from .services import dec_text
    ladder = ladder_of(company_id)
    rows = (DisciplinaryStep.objects.for_company(company_id).filter(case_id=case_id).order_by('step_date', 'created_at', 'id')
            .values('id', 'kind', 'level', 'stage_id', 'step_date', 'effective_from', 'effective_to', 'by_text', 'delivery',
                    'note_enc', 'file_id', 'created_at', stage_name=F('stage__name'), stage_effect=F('stage__effect'),
                    file_name=F('file__filename'), created_by_name=F('created_by__name')))
    out = []
    for r in rows:
        sid = str(r['id'])
        out.append({
            'id': sid, 'kind': r['kind'], 'label': step_label(r['kind'], r['level'], r['stage_name'], ladder),
            'level': r['level'], 'stageId': str(r['stage_id']) if r['stage_id'] else None, 'stageName': r['stage_name'],
            'stageEffect': r['stage_effect'], 'date': r['step_date'].isoformat(),
            'effectiveFrom': r['effective_from'] and r['effective_from'].isoformat(),
            'effectiveTo': r['effective_to'] and r['effective_to'].isoformat(), 'by': r['by_text'],
            'delivery': r['delivery'], 'deliveryLabel': DELIVERY_LABEL.get(r['delivery']),
            'note': dec_text(r['note_enc'], _aad(company_id, str(case_id), sid)),
            'file': {'id': str(r['file_id']), 'filename': r['file_name']} if r['file_id'] else None,
            'recordedBy': r['created_by_name'], 'recordedAt': r['created_at'],
        })
    return out


def record_step(k: dict, *, kind: str, step_date: str, actor_id: str | None, level: int | None = None,
                stage_id: str | None = None, effective_from: str | None = None, effective_to: str | None = None,
                by: str | None = None, delivery: str | None = None, note: str | None = None, file_id: str | None = None) -> str:
    """Write one step and move the case's ladder to it (inside the caller's transaction)."""
    from .services import _update_case, enc_text, new_id
    sid = new_id()
    DisciplinaryStep.objects.create(
        id=sid, company_id=k['company_id'], case_id=k['id'], kind=kind, level=level, stage_id=stage_id, step_date=step_date,
        effective_from=effective_from, effective_to=effective_to, by_text=by or None, delivery=delivery,
        note_enc=enc_text(note, _aad(k['company_id'], k['id'], sid)) if note else None, file_id=file_id,
        created_by_id=actor_id)
    _update_case(k, ladder='closed' if kind == 'close' else kind)
    return sid


def _confirm_noticed(k: dict, force: bool) -> str | None:
    """An action is a punishment: the Labour Act's chance to explain first (as decide_case checks)."""
    from empora.people import labour
    from .services import today
    window = labour.rule('labour.show_cause_days')
    if window is None:
        return None
    early = k['status'] == CStatus.SHOW_CAUSE and k['response_due'] and k['response_due'] >= today()
    if early and not force:
        raise ConflictError(f"the employee has until {bs_label(k['response_due'])} to respond; take action after that, or "
                            'confirm they have already given their explanation (Labour Act 2074 Sec 135)')
    if k['status'] == CStatus.OPEN and not force:
        raise ConflictError(f"no show-cause notice was sent: the Labour Act requires one giving the employee "
                            f"{window['value']['days']} days to explain before any punishment ({labour.cite(window)}). Send "
                            'one first, or confirm a notice was served outside Empora and its time to explain has passed')
    if k['status'] == CStatus.OPEN:
        return 'notice_outside'
    return 'explained_early' if early else None


def add_step(user: AuthUser, case_id: str, body: dict) -> dict:
    """POST /relations/disciplinary/:id/steps."""
    from empora.files.store import attach_file
    from .serializers import StepIn
    from .services import (OPEN_CASE, _require_hr, decide_case, load_hr_case, pending_decision, today)
    _require_hr(user)
    cid = parse_uuid(case_id)
    b = plain(validate(StepIn, body))
    kind = b['kind']
    if b['date'] > today():
        raise BadRequestError('the date is in the future')
    if kind == 'close':
        # Close decides the case: the latest action's stage, or no action (the decision path, with its approvals).
        with transaction.atomic():
            k = load_hr_case(user, cid)
            last = (DisciplinaryStep.objects.for_company(k['company_id']).filter(case_id=k['id'], kind='action')
                    .exclude(stage__effect__in=DECIDE_EFFECTS).order_by('-step_date', '-created_at')
                    .values_list('stage_id', flat=True).first())
        return decide_case(user, case_id, {'stageId': str(last) if last else None, 'note': b['note'], 'force': True,
                                           'closeDate': b['date']})
    with transaction.atomic():
        k = load_hr_case(user, cid, lock=True)
        if k['status'] not in OPEN_CASE:
            raise ConflictError(f"this case is {k['status']}")
        if pending_decision(k['company_id'], k['id']):
            raise ConflictError('a decision on this case is waiting for a second HR approval')
        ladder = ladder_of(k['company_id'])
        fields: dict = {'by': b.get('by'), 'note': b['note']}
        confirmed = None
        if kind == 'written':
            if not b.get('level') or b['level'] > len(ladder['writtenLevels']):
                raise BadRequestError('choose the level of the written warning')
            if not b.get('delivery'):
                raise BadRequestError('choose how the warning was delivered')
            fields.update(level=b['level'], delivery=b['delivery'])
        if kind == 'action':
            stage = (DisciplinaryStage.objects.for_company(k['company_id']).filter(pk=b.get('stageId'), active=True)
                     .values('id', 'name', 'effect').first() if b.get('stageId') else None)
            if not stage or stage['effect'] not in ACTION_EFFECTS:
                raise BadRequestError('choose an action from the action list')
            if stage['effect'] in DECIDE_EFFECTS:
                raise ConflictError(f"{stage['name']} is decided with Decide: it needs a show-cause notice and its reply "
                                    'period (Labour Act 2074 Sec 135), and a second HR approval')
            if not b.get('effectiveFrom') or not b.get('effectiveTo'):
                raise BadRequestError('enter the dates the action applies from and until')
            if b['effectiveTo'] < b['effectiveFrom']:
                raise BadRequestError('the action ends before it starts')
            confirmed = _confirm_noticed(k, b['force'])
            fields.update(stage_id=str(stage['id']), effective_from=b['effectiveFrom'], effective_to=b['effectiveTo'])
        if b.get('fileId'):
            attach_file(company_id=k['company_id'], file_id=str(b['fileId']), user_id=user.id, purpose='career_event',
                        attached_to=f"disciplinary_case:{k['id']}")
        sid = record_step(k, kind=kind, step_date=b['date'], actor_id=user.id, file_id=b.get('fileId'), **fields)
        audit('step', 'disciplinary_case', actor_id=user.id, row_id=k['id'],
              after={'kind': kind, 'stepId': sid, 'level': fields.get('level'), 'stageId': fields.get('stage_id'),
                     **({'confirmed': confirmed} if confirmed else {})})
    return {'id': sid}


def on_decided(k: dict, stage: dict | None, b: dict, actor_id: str) -> None:
    """A decision applied (relations/services._apply_decision): a suspension or termination is the case's action, and
    the case is closed on the ladder."""
    from .services import today
    day = b.get('closeDate') or today()
    if stage and stage.get('effect') in DECIDE_EFFECTS:
        record_step(k, kind='action', step_date=day, actor_id=actor_id, stage_id=stage['id'],
                    effective_from=b.get('suspensionFrom') or b.get('lastWorkingDay'),
                    effective_to=b.get('suspensionTo') or b.get('lastWorkingDay'))
    record_step(k, kind='close', step_date=day, actor_id=actor_id)


def on_withdrawn(k: dict, actor_id: str) -> None:
    from .services import today
    record_step(k, kind='close', step_date=today(), actor_id=actor_id)


def _changes_grade(company_id: str, employee_id: str, kind: str, d: dict) -> bool:
    """Whether a career event changes the employee's grade: a grade change always; a promotion when it gives a grade, or
    its new designation carries one, other than the grade they hold."""
    if kind == 'grade_change':
        return True
    if kind != 'promotion':
        return False
    new = d.get('grade')
    if not new and d.get('designationId'):
        new = (Designation.objects.for_company(company_id).filter(pk=d['designationId'])
               .values_list('grade', flat=True).first())
    if not new:
        return False
    held = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('grade', flat=True).first()
    return str(new).strip() != str(held or '').strip()


def assert_not_blocked(company_id: str, employee_id: str, kind: str, details: dict | None, effective: str | date) -> None:
    """Stop promotions and Grade stop (dated blocks of a disciplinary action): a promotion, or a career event that changes
    the grade, is refused while one covers its date, with the case and the end date."""
    d = details or {}
    effects = []
    if kind == 'promotion':
        effects.append(Effect.STOP_PROMOTION)
    if _changes_grade(company_id, employee_id, kind, d):
        effects.append(Effect.GRADE_STOP)
    if not effects:
        return
    day = effective if isinstance(effective, str) else effective.isoformat()
    hit = (DisciplinaryStep.objects.for_company(company_id)
           .filter(kind='action', case__employee_id=employee_id, stage__effect__in=effects, effective_from__lte=day,
                   effective_to__gte=day)
           .exclude(case__status=CStatus.WITHDRAWN)
           .values('effective_to', number=F('case__number'), effect=F('stage__effect'), name=F('stage__name'))
           .order_by('-effective_to').first())
    if hit:
        what = 'Promotions are stopped' if hit['effect'] == Effect.STOP_PROMOTION else 'Grade changes are stopped'
        raise ConflictError(f"{what} for this employee until {bs_label(hit['effective_to'])} "
                            f"({hit['name']}, disciplinary case D-{hit['number']})")


def tab_counts(qs) -> dict:
    """Cases per tab (RigoHR's Open, Counselling, Verbal, Written, Take action, Closed)."""
    from django.db.models import Count
    got = dict(qs.order_by().values_list('ladder').annotate(n=Count('id')))
    return {t: got.get(t, 0) for t in TABS}


def case_file(user: AuthUser, case_id: str, file_id: str) -> dict:
    """GET /relations/disciplinary/:id/files/:fileId: the case's file or one of its steps' files (HR of the company)."""
    from empora.files.store import read_file
    from .services import _require_hr, load_hr_case
    _require_hr(user)
    k = load_hr_case(user, parse_uuid(case_id))
    fid = parse_uuid(file_id)
    own = k.get('file_id') == fid or (DisciplinaryStep.objects.for_company(k['company_id'])
                                      .filter(case_id=k['id'], file_id=fid).exists())
    if not own:
        raise NotFoundError('file not found')
    audit('view_file', 'disciplinary_case', actor_id=user.id, row_id=k['id'], after={'fileId': fid})
    return read_file(k['company_id'], fid)
