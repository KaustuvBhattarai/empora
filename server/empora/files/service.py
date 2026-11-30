"""Uploads by signed-in users (port of apps/api/src/modules/files/routes.ts). Each module attaches an upload to its own
record with store.attach_file and from then on serves it with its own access rules."""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce

from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import now as _now
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError, TooManyRequestsError
from empora.core.validation import validate
from empora.db.models import StoredFile

from .serializers import UPLOAD_PURPOSES, UploadIn
from .store import DOCUMENT_MIMES, IMAGE_MIMES, file_meta, parse_upload, parse_uploaded_file, read_file, save_file

__all__ = ['UPLOAD_PURPOSES', 'UPLOADS_PER_HOUR', 'UNATTACHED_BYTES_MAX', 'upload', 'upload_file', 'open_unattached']

UPLOADS_PER_HOUR = 300
UNATTACHED_BYTES_MAX = 40 * 1024 * 1024


def _check_quota(user: AuthUser) -> None:
    # Unattached uploads are only purged after a day, so cap what one person can park in the meantime (in every
    # company they work in: the cap is per person).
    q = StoredFile.objects.filter(uploaded_by_id=user.id).aggregate(
        recent=Count('id', filter=Q(created_at__gt=_now() - timedelta(hours=1))),
        parked=Coalesce(Sum('bytes', filter=Q(attached_to__isnull=True, deleted_at__isnull=True)), 0))
    if q['recent'] >= UPLOADS_PER_HOUR or q['parked'] >= UNATTACHED_BYTES_MAX:
        raise TooManyRequestsError('Too many uploads. Finish the forms you have open or try again later.')


def _public(row: dict) -> dict:
    return {'id': row['id'], 'filename': row['filename'], 'mime': row['mime'], 'bytes': row['bytes'], 'purpose': row['purpose']}


# A sign-in pop-up's image is a PNG or JPG, as in Rigo (EV-19).
POPUP_IMAGE_MIMES = ('image/jpeg', 'image/png')


def allowed_mimes(purpose: str) -> tuple[str, ...]:
    return IMAGE_MIMES if purpose == 'avatar' else POPUP_IMAGE_MIMES if purpose == 'notice_image' else DOCUMENT_MIMES


#: Purposes whose files may be larger than the usual 4 MB: Rigo takes 5 MB on a leave request (LV-9).
LARGER_PURPOSES = {'leave_certificate': 5 * 1024 * 1024}


def max_bytes_for(purpose: str) -> int | None:
    return LARGER_PURPOSES.get(purpose)


def upload(user: AuthUser, body: dict) -> dict:
    """JSON upload ({purpose, filename, dataUrl}); returns {id, filename, mime, bytes, purpose}."""
    b = validate(UploadIn, body)
    _check_quota(user)
    f = parse_upload(b['dataUrl'], allowed=allowed_mimes(b['purpose']), max_bytes=max_bytes_for(b['purpose']))
    row = save_file(company_id=company_id_of(user), purpose=b['purpose'], filename=b['filename'], file=f, uploaded_by=user.id)
    return _public(row)


def upload_file(user: AuthUser, purpose: str, uploaded, filename: str | None = None) -> dict:
    """Multipart upload from a form (request.FILES['file'])."""
    if purpose not in UPLOAD_PURPOSES:
        raise BadRequestError('unknown upload purpose')
    if uploaded is None:
        raise BadRequestError('Choose a file to upload.')
    name = (filename or getattr(uploaded, 'name', '') or 'file')[:200]
    _check_quota(user)
    f = parse_uploaded_file(uploaded, allowed=allowed_mimes(purpose), max_bytes=max_bytes_for(purpose))
    row = save_file(company_id=company_id_of(user), purpose=purpose, filename=name, file=f, uploaded_by=user.id)
    return _public(row)


def open_unattached(user: AuthUser, file_id: str) -> dict:
    """An upload not yet attached, for its uploader (or HR) in the active company; attached files are served by their
    module."""
    company_id = company_id_of(user)
    meta = file_meta(company_id, file_id)
    if not meta:
        raise NotFoundError('file not found')
    if meta['attached_to']:
        raise ForbiddenError('open this file from the page it belongs to')
    if meta['uploaded_by'] != user.id and not has_role(user, 'hr'):
        raise NotFoundError('file not found')
    return read_file(company_id, file_id)
