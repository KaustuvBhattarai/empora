"""
Payslips after the lock (docs/rigo-parity/07-payroll-processing.md PP-16; Rigo: Pay slips and Publishing, Mail
Payslips): unpublish with a reason, e-mail with a sent state, and every payslip of a filter in one printable file.

- Unpublishing hides the run's payslips from employees at once (they see published payslips only); publishing again
  notifies them once more.
- E-mail goes out only when HR presses Send (POST .../payslips/email): one message per employee with an address, queued
  for the notification worker, with a sign-in link to the payslip. It needs a locked run whose payslips are published
  (the link opens the payslip). Each payslip records when it was sent, or why not (no address); a message the worker
  could not deliver shows as Failed.
- The bulk file is the printed payslip of each employee in the filter, one per page (the browser saves it as PDF).
"""
from __future__ import annotations

from html import escape

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError
from empora.core.mail import deliverable
from empora.db.models import AppUser, NotificationOutbox, Payslip
from empora.notifications.service import notify, user_id_for_employee

from . import report_scope
from . import runs as svc
from .numbers import iso_ms

TEMPLATE = 'payslip.emailed'
STATES = ('sent', 'not_sent', 'failed')


def unpublish(company_id: str, run_id: str, actor_id: str, reason: str) -> int:
    """POST /payroll/runs/:id/unpublish {reason}."""
    if len((reason or '').strip()) < 5:
        raise BadRequestError('give a reason (at least 5 characters)')
    run = svc.get_run(company_id, run_id)
    if not run['locked_at']:
        raise ConflictError('only a locked run has published payslips')
    with transaction.atomic():
        n = Payslip.objects.for_company(company_id).filter(run_id=run['id'], published_at__isnull=False).update(published_at=None)
        if not n:
            raise ConflictError('the payslips of this run are not published')
        audit('unpublish', 'payroll_run', actor_id=actor_id, row_id=run['id'], after={'payslips': n, 'reason': reason.strip()})
    return n


def _slips(company_id: str, run: dict, qy: dict):
    end = svc.get_period(company_id, run['period_id'])['end_ad']
    return report_scope.scoped(company_id, Payslip.objects.for_company(company_id).filter(run_id=run['id']), qy, to_ad=end)


def _failed(company_id: str, ids: list[str]) -> dict[str, str]:
    """{payslipId: error} for e-mails the worker gave up on (the latest message per payslip)."""
    out: dict[str, str] = {}
    for pid, status, err in (NotificationOutbox.objects.for_company(company_id)
                             .filter(template=TEMPLATE, channel=NotificationOutbox.Channel.EMAIL, payload__payslipId__in=ids)
                             .order_by('created_at').values_list('payload__payslipId', 'status', 'last_error')):
        if status == NotificationOutbox.Status.FAILED:
            out[str(pid)] = err or 'the e-mail could not be delivered'
        else:
            out.pop(str(pid), None)
    return out


def state_of(emailed_at, email_error, failed: str | None) -> str:
    if failed or (email_error and not emailed_at):
        return 'failed' if failed else 'not_sent'
    return 'sent' if emailed_at else 'not_sent'


def mail_list(company_id: str, run: dict, qy: dict) -> dict:
    """GET /payroll/runs/:id/payslips/email?branchId=&orgUnitId=&jobLevel=&state=sent|not_sent|failed."""
    rows = list(_slips(company_id, run, qy).order_by('employee__emp_code')
                .values('id', 'employee_id', 'net', 'published_at', 'emailed_at', 'email_error', empCode=F('employee__emp_code'),
                        name=F('employee__name_en'), designation=F('employee__designation')))
    failed = _failed(company_id, [str(r['id']) for r in rows])
    out = []
    for r in rows:
        st = state_of(r['emailed_at'], r['email_error'], failed.get(str(r['id'])))
        out.append({'payslipId': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r['empCode'], 'name': r['name'],
                    'designation': r['designation'], 'net': f"{r['net']:.2f}", 'published': r['published_at'] is not None,
                    'state': st, 'emailedAt': iso_ms(r['emailed_at']) if r['emailed_at'] else None,
                    'reason': failed.get(str(r['id'])) or r['email_error']})
    counts = {s: sum(1 for r in out if r['state'] == s) for s in STATES}
    if qy.get('state') in STATES:
        out = [r for r in out if r['state'] == qy['state']]
    return {'rows': out, 'counts': counts, 'locked': bool(run['locked_at']), 'published': any(r['published_at'] for r in rows)}


def _address(company_id: str, employee_id: str, work_email: str | None) -> tuple[str | None, str | None]:
    """(user id, address): the account's e-mail, else the employee's own; None when neither can receive mail."""
    uid = user_id_for_employee(employee_id)
    account = AppUser.objects.for_company(company_id).filter(pk=uid).values_list('email', flat=True).first() if uid else None
    for a in (account, work_email):
        if deliverable(a):
            return uid, a.strip()
    return uid, None


def send(company_id: str, run: dict, actor_id: str, employee_ids: list[str] | None) -> dict:
    """POST /payroll/runs/:id/payslips/email {employeeIds} or {all: true}: HR's Send. Queues one e-mail per employee
    with an address and marks the payslip sent; those without one stay Not sent with the reason."""
    if not run['locked_at']:
        raise ConflictError('lock the run before e-mailing payslips')
    slips = Payslip.objects.for_company(company_id).filter(run_id=run['id'])
    if employee_ids is not None:
        slips = slips.filter(employee_id__in=employee_ids)
    rows = list(slips.values('id', 'employee_id', 'published_at', work_email=F('employee__email')))
    if not rows:
        raise BadRequestError('no payslips to e-mail')
    if any(r['published_at'] is None for r in rows):
        raise ConflictError('publish the payslips before e-mailing them; the e-mail links to the payslip')
    p = svc.get_period(company_id, run['period_id'])
    month = bs_month_name(p['bs_year'], p['bs_month'])
    base = (getattr(settings, 'PUBLIC_URL', '') or '').rstrip('/')
    sent, missing = [], []
    with transaction.atomic():
        for r in rows:
            eid, pid = str(r['employee_id']), str(r['id'])
            uid, addr = _address(company_id, eid, r['work_email'])
            if not addr:
                missing.append(pid)
                continue
            link = f'{base}/me/payslips/{pid}' if base else f'/me/payslips/{pid}'
            notify(company_id=str(company_id), user_id=uid, employee_id=eid, template=TEMPLATE, title=f'Your payslip for {month}',
                   body=f'Your payslip for {month} is ready. Sign in to view or download it: {link}',
                   payload={'payslipId': pid, 'link': link}, channels=(NotificationOutbox.Channel.EMAIL,), to_email=addr)
            sent.append(pid)
        if sent:
            Payslip.objects.for_company(company_id).filter(pk__in=sent).update(emailed_at=Now(), email_error=None)
        if missing:
            Payslip.objects.for_company(company_id).filter(pk__in=missing).update(email_error='no e-mail address')
        audit('email_payslips', 'payroll_run', actor_id=actor_id, row_id=run['id'],
              after={'sent': len(sent), 'noAddress': len(missing), 'all': employee_ids is None})
    return {'sent': len(sent), 'notSent': len(missing)}


def bulk_html(user, company_id: str, run: dict, qy: dict) -> tuple[str, str]:
    """GET /payroll/runs/:id/payslips.html: the printed payslip of every employee in the filter, one per page."""
    from .services import payslip_html
    ids = [str(i) for i in _slips(company_id, run, qy).order_by('employee__emp_code').values_list('id', flat=True)]
    if not ids:
        raise ConflictError('no payslips match the filter')
    pages, head = [], None
    for pid in ids:
        doc = payslip_html(user, pid)
        top, _, rest = doc.partition('<body>')
        body, _, _ = rest.partition('</body>')
        head = head or top
        pages.append(f'<section class="slip-page">{body}</section>')
    p = svc.get_period(company_id, run['period_id'])
    month = bs_month_name(p['bs_year'], p['bs_month'])
    head = head.replace('</head>', '<style>.slip-page{page-break-after:always;break-after:page}'
                                   '.slip-page:last-child{page-break-after:auto;break-after:auto}</style></head>')
    head = _retitle(head, f'Payslips {month}')
    audit('payslips_download', 'payroll_run', actor_id=user.id, row_id=run['id'], after={'payslips': len(ids)})
    return f'payslips-{p["bs_year"]}-{p["bs_month"]:02d}', f'{head}<body>\n' + '\n'.join(pages) + '\n</body></html>'


def _retitle(head: str, title: str) -> str:
    a, sep, rest = head.partition('<title>')
    if not sep:
        return head
    _, _, b = rest.partition('</title>')
    return f'{a}<title>{escape(title)}</title>{b}'
