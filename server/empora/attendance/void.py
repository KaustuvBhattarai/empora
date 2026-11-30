"""
RigoHR's Delete attendance (AT-24): HR removes a wrong punch with a reason. Nothing is deleted: a removal row (a
punch_event with source 'void') supersedes the punch, so live_punches no longer pairs it and the day is recalculated;
the Day drawer and the punch audit report still show both. A locked day is refused. A removal counts as a row of
attendance entered by hand (attendance_tools.second_approval): past the company's daily limits it waits for a second HR
user, as a manual punch does.
"""
from __future__ import annotations

from django.db import transaction
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import NPT
from empora.core.crypto import sha256_hex
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee, PunchEvent

from .repo import live_punches, to_ms
from .service import is_attendance_locked, recompute_for_punch

VOID = 'void'


class VoidIn(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=500, trim_whitespace=True)


def _key(punch_id: str) -> str:
    return sha256_hex(f'void|{punch_id}')


def _target(company_id: str, punch_id: str) -> dict:
    p = (PunchEvent.objects.for_company(company_id).filter(id=punch_id)
         .values('id', 'punched_at', 'employee_id', 'local_date', 'direction', 'source', 'device_id', 'device_sn', 'vendor',
                 'device_user_pin', 'device_local_time').first())
    if p is None or p['employee_id'] is None:
        raise NotFoundError('punch not found')
    if p['source'] == VOID:
        raise BadRequestError('this is a removal, not a punch')
    at = to_ms(p['punched_at'])
    if not live_punches(at, at + 1).filter(id=p['id']).exists():
        raise ConflictError('this punch was already replaced or removed')
    return p


def _insert(p: dict, raw: dict) -> PunchEvent | None:
    from empora.punch.services import insert_punch
    # The removal keeps the punch's time, so live_punches finds it in the same window (repo.live_punches).
    return insert_punch(
        device_id=p['device_id'], device_sn=p['device_sn'], vendor=p['vendor'], device_user_pin=p['device_user_pin'],
        employee_id=p['employee_id'], punched_at=p['punched_at'], device_local_time=p['device_local_time'],
        local_date=p['local_date'], direction=p['direction'], verify_mode=VOID, source=VOID, raw=raw,
        idempotency_key=_key(str(p['id'])), supersedes_id=p['id'])


def _payload(p: dict, reason: str) -> dict:
    return {'punchId': str(p['id']), 'employeeId': str(p['employee_id']), 'localDate': p['local_date'].isoformat(),
            'punchedAt': p['punched_at'].isoformat(), 'time': p['punched_at'].astimezone(NPT).strftime('%H:%M'),
            'direction': p['direction'], 'reason': reason}


def void_punch(user: AuthUser, punch_id: str, body: dict) -> tuple[int, dict]:
    """POST /attendance/punches/<id>/void {reason}: 201 {voidId, day}, or 202 {pending, requestId, message} when it
    waits for a second HR user."""
    from empora.attendance_tools import second_approval as second
    from empora.punch.services import LOCKED_DAY, require_module
    require_module(user, 'attendance')
    reason = plain(validate(VoidIn, body))['reason']
    cid = company_id_of(user)
    p = _target(cid, parse_uuid(punch_id))
    emp, day = str(p['employee_id']), p['local_date'].isoformat()
    # Nobody changes their own attendance, administrators included (SEC-A-02, SEC-C-03).
    if emp == user.employee_id:
        raise ForbiddenError('someone else must remove punches from your own attendance')
    if is_attendance_locked(emp, day):
        raise ConflictError(LOCKED_DAY)
    payload = _payload(p, reason)
    with transaction.atomic():
        second.lock_maker(user.id)
        over = second.over_limit(cid, user.id, 1, [emp], [day])
        if over:
            name = Employee.objects.for_company(cid).filter(pk=emp).values_list('name_en', flat=True).first()
            return 202, second.request(
                user=user, company_id=cid, kind=second.Kind.VOID_PUNCH, payload=payload, reason=reason, rows=1,
                employee_ids=[emp], dates=[day], over=over,
                body=f"{user.name or user.email} removed a {'clock-in' if p['direction'] == 'in' else 'clock-out'} on {day} "
                     f'for {name}: {reason}')
        ins = _insert(p, {'reason': reason, 'removedBy': user.id, 'removed': str(p['id'])})
        if ins is None:
            raise ConflictError('this punch was already removed')
        audit('void_punch', 'punch_event', actor_id=user.id, row_id=str(p['id']),
              after={**payload, 'voidId': str(ins.id)})
        second.record_applied(user=user, company_id=cid, kind=second.Kind.VOID_PUNCH, payload=payload, reason=reason,
                              rows=1, employee_ids=[emp], dates=[day], result={'voidId': str(ins.id)})
    result = recompute_for_punch(emp, to_ms(p['punched_at']), str(ins.id))
    return 201, {'voidId': str(ins.id), 'day': result.day.to_dict()}


def apply_void(*, company_id: str, body: dict, maker_id: str, approver_id: str, request_id: str) -> dict:
    """A removal a second HR user approved (inside the decision's transaction): the same checks again, then the
    removal, recorded against the approver with the maker named."""
    from empora.punch.services import LOCKED_DAY
    p = _target(company_id, parse_uuid(body['punchId']))
    if is_attendance_locked(str(p['employee_id']), p['local_date'].isoformat()):
        raise ConflictError(f'{LOCKED_DAY}; reject this request')
    ins = _insert(p, {'reason': body['reason'], 'removedBy': maker_id, 'approvedBy': approver_id,
                      'removed': str(p['id']), 'changeRequest': request_id})
    if ins is None:
        return {'duplicate': True}
    audit('void_punch', 'punch_event', actor_id=approver_id, row_id=str(p['id']),
          after={**body, 'voidId': str(ins.id), 'requestedBy': maker_id, 'requestId': request_id})
    recompute_for_punch(str(p['employee_id']), to_ms(p['punched_at']), str(ins.id))
    return {'duplicate': False, 'voidId': str(ins.id)}
