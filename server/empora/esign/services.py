"""
E-signature requests: HR uploads a PDF, chooses the employees who sign it and where each one's fields go, and sends
it. Each signer opens it in Empora, reads it, fills in their fields, draws (or types) their signature, confirms with
their password and signs. When the last one has signed, the signed PDF is built (empora.esign.pdf) and everyone can
download it.

Rules:
- HR (and admins) create, send, remind and void requests in their active company; nobody else sees a request unless
  they are one of its signers, and a signer sees nothing before it is sent.
- With `sequential`, signers sign in their order; otherwise in any order.
- Signing needs the person's password again (counted by the reauth limiter in the API layer), an explicit consent
  sentence and a signature image. What they signed (the original's SHA-256, their name, the time, their address, the
  values they typed) is recorded and signed with Empora's approval key (empora.core.signing), so the record cannot be
  forged by someone who can only write to the database.
- Every step adds a signature_event row (append-only) and an audit_log entry.
- One decline ends the request (status 'declined'); HR can send a corrected copy as a new request.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import WRONG_PASSWORD, AuthUser, WrongPassword, company_id_of, has_role
from empora.core.clock import now as clock_now
from empora.core.crypto import field_cipher, verify_password
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.images import strip_metadata
from empora.core.signing import approval_status, sign_approval
from empora.core.validation import parse_uuid, validate
from empora.db.models import (AppUser, Company, Employee, SavedSignature, SignatureEvent, SignatureRequest,
                              SignatureSigner)
from empora.files.store import ParsedFile, attach_file, file_meta, parse_upload, read_file, save_file
from empora.notifications.service import notify, user_id_for_employee

from . import pdf
from .serializers import MAX_SIGNERS, DeclineIn, RequestIn, SavedSignatureIn, SignIn, VoidIn

APPROVAL_KIND = 'esign_signature'
CONSENT = ('I have read this document and agree to sign it electronically. My electronic signature is as binding as '
           'my handwritten signature.')
SIGNATURE_IMAGE_MAX = 512 * 1024
OPEN = ('draft', 'sent')
IMAGE_KINDS = ('signature', 'initials')
#: Filled in for the signer (they may change them); always required.
AUTO_KINDS = ('name', 'email', 'date')
#: Names used in messages for fields without a label.
KIND_NAMES = {'name': 'Name', 'email': 'Email', 'date': 'Date', 'text': 'A text field', 'number': 'A number field',
              'checkbox': 'A checkbox', 'select': 'A dropdown'}


# ---------------------------------------------------------------- helpers

def _require_hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('Only HR can manage documents for signing.')


def _requests(company_id: str):
    return SignatureRequest.objects.for_company(company_id)


def _signer_rows(company_id: str):
    return SignatureSigner.objects.for_company(company_id)


def _load(company_id: str, request_id: str, *, lock: bool = False) -> SignatureRequest:
    qs = _requests(company_id)
    if lock:
        qs = qs.select_for_update()
    r = qs.filter(pk=parse_uuid(request_id)).first()
    if r is None:
        raise NotFoundError('document not found')
    return r


def _signers(r: SignatureRequest) -> list[SignatureSigner]:
    return list(_signer_rows(str(r.company_id)).filter(request=r).order_by('sort_order', 'name'))


def _event(r: SignatureRequest, kind: str, *, actor: str | None, signer: SignatureSigner | None = None,
           ip: str | None = None, **detail: Any) -> None:
    SignatureEvent.objects.create(request=r, signer=signer, actor_id=actor, kind=kind, ip=ip, detail=detail)


def _iso(ts) -> str | None:
    return ts.isoformat() if ts else None


def _turn(r: SignatureRequest, signers: list[SignatureSigner]) -> set[str]:
    """Ids of the signers who may sign now."""
    if r.status != 'sent':
        return set()
    pending = [s for s in signers if s.status == 'pending' and s.role == 'sign']   # copies never act
    if not r.sequential:
        return {str(s.id) for s in pending}
    return {str(pending[0].id)} if pending else set()


def _signer_out(s: SignatureSigner, turn: set[str], *, full: bool) -> dict:
    out = {'id': str(s.id), 'employeeId': str(s.employee_id), 'name': s.name, 'order': s.sort_order, 'role': s.role,
           'status': s.status, 'myTurn': str(s.id) in turn, 'viewedAt': _iso(s.viewed_at), 'signedAt': _iso(s.signed_at),
           'declinedAt': _iso(s.declined_at), 'declineReason': s.decline_reason, 'placements': s.placements,
           'fieldValues': s.field_values}
    if full:
        out.update({'email': s.email, 'ip': s.ip})
    return out


def _out(r: SignatureRequest, signers: list[SignatureSigner] | None = None, *, full: bool = True,
         me: str | None = None) -> dict:
    signers = _signers(r) if signers is None else signers
    turn = _turn(r, signers)
    mine = next((s for s in signers if str(s.user_id) == str(me)), None) if me else None
    return {
        'id': str(r.id), 'title': r.title, 'message': r.message, 'status': r.status, 'sequential': r.sequential,
        'dueOn': r.due_on.isoformat() if r.due_on else None, 'pageCount': r.page_count,
        'originalSha256': r.original_sha256, 'signedSha256': r.signed_sha256,
        'createdAt': _iso(r.created_at), 'sentAt': _iso(r.sent_at), 'completedAt': _iso(r.completed_at),
        'voidedAt': _iso(r.voided_at), 'voidReason': r.void_reason,
        'signed': sum(1 for s in signers if s.status == 'signed'),
        'total': sum(1 for s in signers if s.role == 'sign'),
        'prefilled': r.prefilled,
        'signers': [_signer_out(s, turn, full=full) for s in signers],
        'me': _signer_out(mine, turn, full=True) if mine else None,
    }


def _hr_or_signer(user: AuthUser, r: SignatureRequest) -> SignatureSigner | None:
    """The user's signer row; HR may look at any request of the company. Others (and signers of a draft) get 404."""
    mine = _signer_rows(str(r.company_id)).filter(request=r, user_id=user.id).first()
    if has_role(user, 'hr'):
        return mine
    if mine is None or r.status == 'draft':
        raise NotFoundError('document not found')
    return mine


def _account_name(company_id: str, user_id) -> str | None:
    return AppUser.objects.for_company(company_id).filter(pk=user_id).values_list('name', flat=True).first()


def _account_email(company_id: str, user_id: str) -> str | None:
    return AppUser.objects.for_company(company_id).filter(pk=user_id).values_list('email', flat=True).first()


def _resolve_signers(company_id: str, items: list[dict]) -> list[dict]:
    ids = [parse_uuid(i['employeeId']) for i in items]
    if len(set(ids)) != len(ids):
        raise BadRequestError('Each employee can sign a document only once.')
    if len(ids) > MAX_SIGNERS:
        raise BadRequestError(f'A document can have at most {MAX_SIGNERS} signers.')
    rows = {str(e['id']): e for e in Employee.objects.for_company(company_id).filter(pk__in=ids)
            .values('id', 'name_en', 'status')}
    out = []
    for order, item in enumerate(items):
        emp = rows.get(str(parse_uuid(item['employeeId'])))
        if emp is None:
            raise BadRequestError('One of the signers is not an employee of this company.')
        if emp['status'] != Employee.Status.ACTIVE:
            raise BadRequestError(f"{emp['name_en']} has left the company and cannot sign.")
        user_id = user_id_for_employee(str(emp['id']))
        if user_id is None:
            raise BadRequestError(f"{emp['name_en']} has no Empora sign-in yet, so they cannot sign. Create their "
                                  'account first.')
        role = item.get('role') or 'sign'
        if role == 'view' and item.get('placements'):
            raise BadRequestError(f"{emp['name_en']} gets a copy, so they cannot have fields. Make them a signer "
                                  'or remove their fields.')
        out.append({'employee_id': emp['id'], 'user_id': user_id, 'name': emp['name_en'], 'role': role,
                    'email': _account_email(company_id, user_id) or '', 'sort_order': order,
                    'placements': [] if role == 'view' else (item.get('placements') or [])})
    return out


def _upload_for_signing(user: AuthUser, company_id: str, file_id: str) -> dict:
    """An upload of this user for signing, not yet attached: anything else is 'not found' (no reading other files)."""
    meta = file_meta(company_id, str(parse_uuid(file_id)))
    if (not meta or meta['purpose'] != 'signature_document' or meta['uploaded_by'] != str(user.id)
            or meta['attached_to']):
        raise BadRequestError('The PDF was not found. Upload it again.')
    if meta['mime'] != 'application/pdf':
        raise BadRequestError('Only PDFs can be sent for signing.')
    return read_file(company_id, meta['id'])


def _check_placements(signers: list[dict], page_count: int) -> None:
    for s in signers:
        for p in s['placements']:
            if not (p['page'] == -1 or 0 <= p['page'] < page_count):
                raise BadRequestError(f"A field for {s['name']} is on a page the document does not have.")


def _check_prefilled(items: list[dict], page_count: int) -> None:
    if any(i['page'] >= page_count for i in items):
        raise BadRequestError('One of your fields is on a page the document does not have.')
    if sum(1 for i in items if i['kind'] == 'image') > 10:
        raise BadRequestError('Add at most 10 pictures.')


# ---------------------------------------------------------------- HR

def summary(user: AuthUser) -> dict:
    _require_hr(user)
    return _requests(company_id_of(user)).aggregate(
        draft=Count('id', filter=Q(status='draft')), sent=Count('id', filter=Q(status='sent')),
        completed=Count('id', filter=Q(status='completed')), declined=Count('id', filter=Q(status='declined')))


def list_requests(user: AuthUser, query: dict | None = None) -> list[dict]:
    _require_hr(user)
    q = query or {}
    company_id = company_id_of(user)
    qs = _requests(company_id).order_by('-created_at')
    if q.get('status') in SignatureRequest.Status.values:
        qs = qs.filter(status=q['status'])
    if q.get('search'):
        qs = qs.filter(title__icontains=q['search'][:100])
    rows = list(qs[:1000])
    by_req: dict[str, list[SignatureSigner]] = {}
    for s in _signer_rows(company_id).filter(request__in=rows).order_by('sort_order', 'name'):
        by_req.setdefault(str(s.request_id), []).append(s)
    return [_out(r, by_req.get(str(r.id), []), full=False) for r in rows]


@transaction.atomic
def create_request(user: AuthUser, body: dict) -> dict:
    """A draft from an uploaded PDF (purpose 'signature_document'). `send: true` sends it straight away."""
    _require_hr(user)
    b = validate(RequestIn, body)
    company_id = company_id_of(user)
    if not b.get('fileId'):
        raise BadRequestError('Upload the PDF to be signed.')
    meta = _upload_for_signing(user, company_id, b['fileId'])
    try:
        pages = pdf.check_signable(meta['data'])
    except ValueError as e:
        raise BadRequestError(str(e)) from e
    signers = _resolve_signers(company_id, b['signers'])
    _check_placements(signers, pages)
    _check_prefilled(b.get('prefilled') or [], pages)
    r = SignatureRequest.objects.create(
        company_id=company_id, title=b['title'], message=b.get('message') or None, original_file_id=meta['id'],
        original_sha256=hashlib.sha256(meta['data']).hexdigest(), page_count=pages, sequential=b['sequential'],
        due_on=b.get('dueOn'), created_by_id=user.id, prefilled=b.get('prefilled') or [])
    SignatureSigner.objects.bulk_create([SignatureSigner(request=r, **s) for s in signers])
    r.refresh_from_db()
    _event(r, 'created', actor=user.id, signers=len(signers))
    audit('esign_create', 'signature_request', actor_id=user.id, row_id=r.id,
          after={'title': r.title, 'signers': [s['name'] for s in signers], 'sha256': r.original_sha256})
    attach_file(company_id=company_id, file_id=meta['id'], user_id=user.id, purpose='signature_document',
                attached_to=f'signature_request:{r.id}')
    if b.get('send'):
        _send(user, r)
    return _out(r)


@transaction.atomic
def update_request(user: AuthUser, request_id: str, body: dict) -> dict:
    """A draft's title, message, order, due date, HR's own fields and signers (with their boxes). The PDF stays."""
    _require_hr(user)
    company_id = company_id_of(user)
    r = _load(company_id, request_id, lock=True)
    if r.status != 'draft':
        raise ConflictError('Only a draft can be changed. Void it and send a new one instead.')
    b = validate(RequestIn, body)
    signers = _resolve_signers(company_id, b['signers'])
    _check_placements(signers, r.page_count)
    _check_prefilled(b.get('prefilled') or [], r.page_count)
    _requests(company_id).filter(pk=r.pk).update(title=b['title'], message=b.get('message') or None,
                                                 sequential=b['sequential'], due_on=b.get('dueOn'), updated_at=Now(),
                                                 prefilled=b.get('prefilled') or [])
    _signer_rows(company_id).filter(request=r).delete()
    SignatureSigner.objects.bulk_create([SignatureSigner(request=r, **s) for s in signers])
    r.refresh_from_db()
    _event(r, 'updated', actor=user.id)
    if b.get('send'):
        _send(user, r)
    return _out(r)


def _notify_turn(r: SignatureRequest, signers: list[SignatureSigner], *, reminder: bool = False) -> int:
    turn = _turn(r, signers)
    sent = 0
    for s in signers:
        if str(s.id) not in turn:
            continue
        notify(company_id=str(r.company_id), user_id=str(s.user_id), employee_id=str(s.employee_id),
               template='esign.reminder' if reminder else 'esign.request',
               title=f"{'Reminder: please' if reminder else 'Please'} sign {r.title}",
               body=f'{r.title} is waiting for your signature under Documents, Signing.'
                    + (f' Due {r.due_on.isoformat()}.' if r.due_on else ''),
               payload={'signatureRequestId': str(r.id)}, channels=('push', 'email'), to_email=s.email or None)
        sent += 1
    return sent


def _print_prefilled(r: SignatureRequest) -> None:
    """Print HR's own fields (text, dates, ticks, pictures) into the document before anyone sees it: what is sent,
    and hashed, already carries them."""
    company_id = str(r.company_id)
    original = read_file(company_id, str(r.original_file_id))
    data = pdf.print_fields(original['data'], r.prefilled)
    stored = save_file(company_id=company_id, purpose='signature_document',
                       filename=original.get('filename') or f'{r.title}.pdf', file=ParsedFile('application/pdf', data),
                       uploaded_by=None, attached_to=f'signature_request:{r.id}')
    _requests(company_id).filter(pk=r.pk).update(original_file_id=stored['id'], original_sha256=stored['sha256'])
    r.refresh_from_db()


def _send(user: AuthUser, r: SignatureRequest) -> None:
    signers = _signers(r)
    if not any(s.role == 'sign' for s in signers):
        raise BadRequestError('Add at least one person to sign.')
    missing = [s.name for s in signers
               if s.role == 'sign' and not any(p.get('kind', 'signature') == 'signature' for p in s.placements)]
    if missing:
        raise BadRequestError(f'Place a signature box for {", ".join(missing)} before sending.')
    if r.prefilled:
        _print_prefilled(r)
    _requests(str(r.company_id)).filter(pk=r.pk).update(status='sent', sent_at=Now(), updated_at=Now())
    r.refresh_from_db()
    _event(r, 'sent', actor=user.id)
    audit('esign_send', 'signature_request', actor_id=user.id, row_id=r.id)
    _notify_turn(r, signers)
    sender = _account_name(str(r.company_id), user.id) or 'HR'
    for s in signers:
        if s.role == 'view':
            notify(company_id=str(r.company_id), user_id=str(s.user_id), employee_id=str(s.employee_id),
                   template='esign.copy', title=f'{sender} shared {r.title} with you',
                   body=f"You'll get the signed copy when everyone has signed. Follow it under Documents, Signing.",
                   payload={'signatureRequestId': str(r.id)}, channels=('push',))


@transaction.atomic
def send_request(user: AuthUser, request_id: str) -> dict:
    _require_hr(user)
    r = _load(company_id_of(user), request_id, lock=True)
    if r.status != 'draft':
        raise ConflictError('This document has already been sent.')
    _send(user, r)
    return _out(r)


@transaction.atomic
def remind(user: AuthUser, request_id: str) -> dict:
    _require_hr(user)
    r = _load(company_id_of(user), request_id)
    if r.status != 'sent':
        raise ConflictError('Only a document out for signing can be reminded.')
    n = _notify_turn(r, _signers(r), reminder=True)
    _event(r, 'reminded', actor=user.id, count=n)
    return {'reminded': n}


@transaction.atomic
def void_request(user: AuthUser, request_id: str, body: dict) -> dict:
    _require_hr(user)
    b = validate(VoidIn, body)
    r = _load(company_id_of(user), request_id, lock=True)
    if r.status not in OPEN:
        raise ConflictError('Only a draft or a document out for signing can be voided.')
    _requests(str(r.company_id)).filter(pk=r.pk).update(status='voided', voided_at=Now(), voided_by_id=user.id,
                                                        void_reason=b['reason'], updated_at=Now())
    r.refresh_from_db()
    _event(r, 'voided', actor=user.id, reason=b['reason'])
    audit('esign_void', 'signature_request', actor_id=user.id, row_id=r.id, after={'reason': b['reason']})
    for s in _signers(r):
        if s.status == 'pending' and r.sent_at:
            notify(company_id=str(r.company_id), user_id=str(s.user_id), employee_id=str(s.employee_id),
                   template='esign.voided', title=f'{r.title} no longer needs your signature',
                   body=f'HR withdrew {r.title}: {b["reason"]}', payload={'signatureRequestId': str(r.id)})
    return _out(r)


def events(user: AuthUser, request_id: str) -> list[dict]:
    _require_hr(user)
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    names = {str(s.id): s.name for s in _signers(r)}
    rows = list(SignatureEvent.objects.for_company(company_id).filter(request=r).order_by('at', 'id'))
    actor_ids = {e.actor_id for e in rows if e.actor_id}
    actors = {str(k): v for k, v in AppUser.objects.for_company(company_id).filter(pk__in=actor_ids)
              .values_list('id', 'name')}
    return [{'kind': e.kind, 'at': _iso(e.at), 'signer': names.get(str(e.signer_id)) if e.signer_id else None,
             'actor': actors.get(str(e.actor_id)) if e.actor_id else None, 'ip': e.ip, 'detail': e.detail}
            for e in rows]


def placement_info(user: AuthUser, file_id: str) -> dict:
    """Page sizes of an uploaded PDF, for the placement editor (HR, before the request exists)."""
    _require_hr(user)
    f = _upload_for_signing(user, company_id_of(user), file_id)
    try:
        pdf.check_signable(f['data'])
    except ValueError as e:
        raise BadRequestError(str(e)) from e
    return {'pages': [{'width': w, 'height': h} for w, h in pdf.page_sizes(f['data'])]}


# ---------------------------------------------------------------- signers and HR

def _data_url(company_id: str, file_id) -> str:
    png = read_file(company_id, str(file_id))['data']
    return 'data:image/png;base64,' + base64.b64encode(png).decode()


def get_request(user: AuthUser, request_id: str) -> dict:
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    mine = _hr_or_signer(user, r)
    out = _out(r, full=has_role(user, 'hr'), me=user.id if mine else None)
    if mine is not None and mine.status == 'signed' and mine.signature_file_id and out['me']:
        # The signature this person signed with (not whatever they have saved now), to show on their own boxes.
        out['me']['signatureImage'] = _data_url(company_id, mine.signature_file_id)
        if mine.initials_file_id:
            out['me']['initialsImage'] = _data_url(company_id, mine.initials_file_id)
    return out


def original_pdf(user: AuthUser, request_id: str) -> dict:
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    _hr_or_signer(user, r)
    f = read_file(company_id, str(r.original_file_id))
    return {**f, 'filename': f'{r.title}.pdf'}


def signed_pdf(user: AuthUser, request_id: str) -> dict:
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    _hr_or_signer(user, r)
    if r.status != 'completed' or not r.signed_file_id:
        raise ConflictError('The signed copy is ready once everyone has signed.')
    f = read_file(company_id, str(r.signed_file_id))
    return {**f, 'filename': f'{r.title} (signed).pdf'}


def my_requests(user: AuthUser) -> list[dict]:
    """Documents sent to me, the ones waiting for me first."""
    company_id = company_id_of(user)
    ids = _signer_rows(company_id).filter(user_id=user.id).exclude(request__status='draft') \
        .values_list('request_id', flat=True)
    rows = list(_requests(company_id).filter(pk__in=ids).order_by('-sent_at')[:200])
    by_req: dict[str, list[SignatureSigner]] = {}
    for s in _signer_rows(company_id).filter(request__in=rows).order_by('sort_order', 'name'):
        by_req.setdefault(str(s.request_id), []).append(s)
    out = [_out(r, by_req.get(str(r.id), []), full=False, me=user.id) for r in rows]
    out.sort(key=lambda d: (not (d['me'] and d['me']['myTurn']), d['status'] != 'sent'))
    return out


@transaction.atomic
def mark_viewed(user: AuthUser, request_id: str, ip: str | None) -> dict:
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    mine = _signer_rows(company_id).select_for_update().filter(request=r, user_id=user.id).first()
    if mine is None or r.status == 'draft':
        raise NotFoundError('document not found')
    if mine.viewed_at is None:
        _signer_rows(company_id).filter(pk=mine.pk).update(viewed_at=Now())
        _event(r, 'viewed', actor=user.id, signer=mine, ip=ip)
    return {'ok': True}


def _approval_payload(r: SignatureRequest, s: SignatureSigner, signed_at_iso: str, ip: str | None,
                      image_sha256: str, values: list) -> str:
    return json.dumps({'request': str(r.id), 'signer': str(s.id), 'employee': str(s.employee_id), 'user': str(s.user_id),
                       'document_sha256': r.original_sha256, 'signature_sha256': image_sha256, 'signed_at': signed_at_iso,
                       'ip': ip, 'consent': CONSENT, 'values': values}, sort_keys=True, separators=(',', ':'))


def _field_values(signer: SignatureSigner, given: list[dict]) -> list:
    """One entry per placement: None for signature and initials boxes, the value for the others ('true' for a ticked
    checkbox). Name, email and date are always required; the others when HR marked them so. Numbers must be numbers
    and a dropdown one of its options; values for image boxes or unknown indexes are refused."""
    typed = {}
    for v in given:
        if v['index'] in typed:
            raise BadRequestError('A field was filled in twice.')
        typed[v['index']] = ' '.join(v['value'].split())
    out = []
    for i, p in enumerate(signer.placements):
        kind = p.get('kind', 'signature')
        if kind in IMAGE_KINDS:
            if i in typed:
                raise BadRequestError('A signature or initials box cannot take text.')
            out.append(None)
            continue
        value = typed.pop(i, '')
        label = p.get('label') or KIND_NAMES.get(kind, 'A field')
        if kind == 'checkbox':
            if value not in ('', 'true', 'false'):
                raise BadRequestError(f'"{label}" can only be ticked or not.')
            value = 'true' if value == 'true' else ''
        if not value and (kind in AUTO_KINDS or p.get('required', True)):
            raise BadRequestError(f'Tick "{label}" before signing.' if kind == 'checkbox'
                                  else f'Fill in "{label}" before signing.')
        if value and kind == 'number' and not re.fullmatch(r'-?[\d,]*\.?\d+', value):
            raise BadRequestError(f'"{label}" must be a number.')
        if value and kind == 'email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value):
            raise BadRequestError(f'"{label}" must be an email address.')
        if value and kind == 'select' and value not in (p.get('options') or []):
            raise BadRequestError(f'Choose one of the options for "{label}".')
        out.append(value or None)
    if typed:
        raise BadRequestError('A value was sent for a field you do not have.')
    return out


def check_password(user: AuthUser, password: str) -> None:
    """Raises auth.WrongPassword; the API runs it under the reauth limiter."""
    stored = AppUser.objects.for_company(company_id_of(user)).filter(pk=user.id) \
        .values_list('password_hash', flat=True).first()
    if not stored or not verify_password(password, stored, settings.PASSWORD_PEPPER):
        raise WrongPassword(WRONG_PASSWORD)


def _png(company_id: str, data_url: str, *, name: str, signer: SignatureSigner, user: AuthUser) -> dict:
    image = parse_upload(data_url, allowed=('image/png',), max_bytes=SIGNATURE_IMAGE_MAX)
    return save_file(company_id=company_id, purpose='signature_image', filename=f'{name}-{signer.name}.png',
                     file=ParsedFile(image.mime, image.data), uploaded_by=user.id,
                     attached_to=f'signature_signer:{signer.id}')


@transaction.atomic
def sign(user: AuthUser, request_id: str, body: dict, *, ip: str | None, user_agent: str | None) -> dict:
    """The signer's signature (the password was checked by the caller). Completes the request when it is the last."""
    b = validate(SignIn, body)
    company_id = company_id_of(user)
    r = _load(company_id, request_id, lock=True)
    signers = _signers(r)
    mine = next((s for s in signers if str(s.user_id) == str(user.id)), None)
    if mine is None or r.status == 'draft':
        raise NotFoundError('document not found')
    if r.status != 'sent':
        raise ConflictError(f'This document is {r.get_status_display().lower()}; it can no longer be signed.')
    if mine.role == 'view':
        raise ConflictError('You get a copy of this document; there is nothing for you to sign.')
    if mine.status != 'pending':
        raise ConflictError('You have already responded to this document.')
    if str(mine.id) not in _turn(r, signers):
        raise ConflictError('It is not your turn yet: this document is signed in order.')
    if not b['consent']:
        raise BadRequestError('Tick the box to agree to sign electronically.')

    values = _field_values(mine, b.get('values') or [])
    stored = _png(company_id, b['signature'], name='signature', signer=mine, user=user)
    initials_id = None
    if any(p.get('kind') == 'initials' for p in mine.placements):
        if not b.get('initials'):
            raise BadRequestError('Add your initials before signing.')
        initials_id = _png(company_id, b['initials'], name='initials', signer=mine, user=user)['id']
    at = clock_now()
    payload = _approval_payload(r, mine, at.isoformat(), ip, stored['sha256'], values)
    _signer_rows(company_id).filter(pk=mine.pk).update(
        status='signed', signed_at=at, signature_file_id=stored['id'], ip=ip, user_agent=(user_agent or '')[:400],
        consent=CONSENT, approval_payload=payload, approval_signature=sign_approval(APPROVAL_KIND, payload),
        viewed_at=mine.viewed_at or at, field_values=values, initials_file_id=initials_id)
    _event(r, 'signed', actor=user.id, signer=mine, ip=ip)
    audit('esign_sign', 'signature_signer', actor_id=user.id, row_id=mine.id,
          after={'request': str(r.id), 'document_sha256': r.original_sha256})

    signers = _signers(r)
    if all(s.status == 'signed' for s in signers if s.role == 'sign'):
        _complete(r, signers)
    elif r.sequential:
        _notify_turn(r, signers)
    r.refresh_from_db()
    return _out(r, signers, full=False, me=user.id)


@transaction.atomic
def decline(user: AuthUser, request_id: str, body: dict, *, ip: str | None) -> dict:
    b = validate(DeclineIn, body)
    company_id = company_id_of(user)
    r = _load(company_id, request_id, lock=True)
    mine = _signer_rows(company_id).filter(request=r, user_id=user.id).first()
    if mine is None or r.status == 'draft':
        raise NotFoundError('document not found')
    if r.status != 'sent' or mine.status != 'pending' or mine.role == 'view':
        raise ConflictError('This document can no longer be declined.')
    _signer_rows(company_id).filter(pk=mine.pk).update(status='declined', declined_at=Now(),
                                                       decline_reason=b['reason'], ip=ip)
    _requests(company_id).filter(pk=r.pk).update(status='declined', updated_at=Now())
    r.refresh_from_db()
    _event(r, 'declined', actor=user.id, signer=mine, ip=ip, reason=b['reason'])
    audit('esign_decline', 'signature_signer', actor_id=user.id, row_id=mine.id, after={'reason': b['reason']})
    if r.created_by_id:
        notify(company_id=company_id, user_id=str(r.created_by_id), template='esign.declined',
               title=f'{mine.name} declined to sign {r.title}', body=f'Reason: {b["reason"]}',
               payload={'signatureRequestId': str(r.id)}, channels=('push',))
    return _out(r, full=False, me=user.id)


# ---------------------------------------------------------------- completion

def _complete(r: SignatureRequest, signers: list[SignatureSigner]) -> None:
    """Build the signed PDF and finish the request (inside sign()'s transaction: a failure leaves the last signature
    unrecorded, so the signer can try again)."""
    company_id = str(r.company_id)
    original = read_file(company_id, str(r.original_file_id))['data']
    if hashlib.sha256(original).hexdigest() != r.original_sha256:
        raise ConflictError('The stored document does not match what was sent. Ask HR to send it again.')
    everyone = signers                                  # copies get the signed copy too
    signers = [s for s in signers if s.role == 'sign']
    creator = (_account_email(company_id, str(r.created_by_id)) if r.created_by_id else None) or 'HR'
    org = Company.objects.for_company(company_id).values_list('name_en', flat=True).first()
    now = clock_now()
    fmt = lambda ts: ts.astimezone(pdf.NPT).strftime('%Y-%m-%d %H:%M NPT') if ts else None  # noqa: E731
    trail = {
        'org': org, 'title': r.title, 'id': str(r.id), 'sent_by': creator, 'sent_at': fmt(r.sent_at),
        'completed_at': fmt(now), 'original_sha256': r.original_sha256,
        'signers': [{'name': s.name, 'email': s.email, 'signed_at': fmt(s.signed_at), 'viewed_at': fmt(s.viewed_at),
                     'ip': s.ip, 'consent': 'I agree to sign electronically', 'approval_signature': s.approval_signature}
                    for s in signers],
    }
    marks = []
    for n, s in enumerate(signers, 1):
        marks.append(pdf.SignerMark(
            field_name=f'Signature{n}', name=s.name, signed_at=s.signed_at,
            image_png=read_file(company_id, str(s.signature_file_id))['data'], reason=f'Signed by {s.name}',
            placements=tuple(pdf.Placement(p['page'], p['x'], p['y'], p['w'], p['h'], p.get('kind', 'signature'))
                             for p in s.placements),
            values=tuple(s.field_values or ()), email=s.email,
            initials_png=read_file(company_id, str(s.initials_file_id))['data'] if s.initials_file_id else None))
    data = pdf.build_signed_pdf(original, trail, marks)
    stored = save_file(company_id=company_id, purpose='signed_document', filename=f'{r.title} (signed).pdf',
                       file=ParsedFile('application/pdf', data), uploaded_by=None,
                       attached_to=f'signature_request:{r.id}')
    _requests(company_id).filter(pk=r.pk).update(status='completed', completed_at=now, signed_file_id=stored['id'],
                                                 signed_sha256=stored['sha256'], updated_at=Now())
    _event(r, 'completed', actor=None, sha256=stored['sha256'])
    audit('esign_complete', 'signature_request', row_id=r.id, after={'signed_sha256': stored['sha256']})
    recipients = {str(s.user_id): s for s in everyone}
    for uid, s in recipients.items():
        notify(company_id=company_id, user_id=uid, employee_id=str(s.employee_id), template='esign.completed',
               title=f'{r.title} is signed', body='Everyone has signed. Download your copy under Documents, Signing.',
               payload={'signatureRequestId': str(r.id)}, channels=('push',))
    if r.created_by_id and str(r.created_by_id) not in recipients:
        notify(company_id=company_id, user_id=str(r.created_by_id), template='esign.completed',
               title=f'{r.title} is signed', body='Everyone has signed. The signed PDF is ready.',
               payload={'signatureRequestId': str(r.id)}, channels=('push',))


def verify(user: AuthUser, request_id: str) -> dict:
    """The signed PDF's embedded signatures and each signer's approval signature, checked now."""
    company_id = company_id_of(user)
    r = _load(company_id, request_id)
    _hr_or_signer(user, r)
    out = {'status': r.status, 'originalSha256': r.original_sha256,
           'signers': [{'name': s.name, 'approval': approval_status(APPROVAL_KIND, s.approval_payload or '',
                                                                     s.approval_signature)
                        if s.status == 'signed' else 'copy' if s.role == 'view' else s.status} for s in _signers(r)]}
    if r.signed_file_id:
        data = read_file(company_id, str(r.signed_file_id))['data']
        original = read_file(company_id, str(r.original_file_id))['data']
        identity = pdf.signing_identity()
        out['signedSha256Matches'] = hashlib.sha256(data).hexdigest() == r.signed_sha256
        out['originalPreserved'] = hashlib.sha256(data[:len(original)]).hexdigest() == r.original_sha256
        out['pdfSignatures'] = pdf.signature_report(data)
        out['certificate'] = {'subject': identity.cert.subject.rfc4514_string(), 'sha256': identity.fingerprint,
                              'source': identity.source}
    return out


def overdue_reminders(today: date | None = None) -> int:
    """Daily: remind signers of documents due within two days or overdue (once a day at most, by the job's cadence).
    Runs for every company, one company at a time."""
    today = today or clock_now().date()
    limit = date.fromordinal(today.toordinal() + 2)
    n = 0
    for company_id in Company.objects.values_list('id', flat=True):
        for r in _requests(str(company_id)).filter(status='sent', due_on__isnull=False, due_on__lte=limit):
            with transaction.atomic():
                n += _notify_turn(r, _signers(r), reminder=True)
    return n


# ---------------------------------------------------------------- saved signature (per person)

def _saved_aad(user_id) -> str:
    return f'saved_signature:{user_id}'


def my_signature(user: AuthUser) -> dict:
    """The person's saved signature as a PNG data URL, or null."""
    row = SavedSignature.objects.filter(user_id=user.id).first()
    if row is None:
        return {'signature': None, 'updatedAt': None}
    b64 = field_cipher().decrypt(bytes(row.image_enc), _saved_aad(user.id))
    return {'signature': f'data:image/png;base64,{b64}', 'updatedAt': _iso(row.updated_at)}


@transaction.atomic
def save_my_signature(user: AuthUser, body: dict) -> dict:
    """Keep this PNG as the person's signature (replacing any earlier one). The image is drawn again without metadata."""
    b = validate(SavedSignatureIn, body)
    image = parse_upload(b['signature'], allowed=('image/png',), max_bytes=SIGNATURE_IMAGE_MAX)
    data = strip_metadata(image.data, 'image/png')
    sha = hashlib.sha256(data).hexdigest()
    blob = field_cipher().encrypt(base64.b64encode(data).decode(), _saved_aad(user.id))
    SavedSignature.objects.update_or_create(user_id=user.id, defaults={'image_enc': blob, 'sha256': sha,
                                                                        'updated_at': clock_now()})
    audit('esign_signature_saved', 'saved_signature', actor_id=user.id, row_id=user.id, after={'sha256': sha})
    return my_signature(user)


@transaction.atomic
def delete_my_signature(user: AuthUser) -> dict:
    n, _ = SavedSignature.objects.filter(user_id=user.id).delete()
    if n:
        audit('esign_signature_removed', 'saved_signature', actor_id=user.id, row_id=user.id)
    return {'signature': None, 'updatedAt': None}
