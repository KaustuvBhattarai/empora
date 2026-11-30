"""
Sign-in accounts made from employee records (AD-7, Rigo's RigoHR Users: an employee gets a Pending user, and
"Activate & Invite" sends the invitation, one at a time or in bulk).

- `candidates`: active employees of the company with no account yet (for the "Create accounts" sheet).
- `create_accounts`: a Pending account with the employee role for each chosen employee. Its login is the employee's
  work e-mail when it is free and can receive mail, else a placeholder in a domain that never receives mail
  (empora.core.mail): such workers sign in with their employee code or mobile number (core/identity) and a PIN.
  Creating accounts never invites anyone and never makes a secret: nobody can sign in to a Pending account
  (every sign-in and session accepts 'active' only), and its password hash matches no password.
- `invite`: only when HR presses Invite. 'email': a single-use link, valid a day, to choose a password, e-mailed to
  the login address (only where outgoing mail is configured; the link is never stored, shown or logged: only a keyed
  hash of its token is kept, as for reset links). 'phone': a sign-in PIN for the employee code or mobile number,
  returned once for a printable sheet and stored only as a password hash (as HR's sign-in PINs in
  workforce/shopfloor). Either way the account becomes Active. Who may invite whom follows the password reset rules
  (core/recovery): never oneself, a group-role holder only by a group administrator, an account with administrative or
  specialist rights only by an administrator.

Every account made and every invitation is audited without any secret.
"""
from __future__ import annotations

import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Lower, Now
from rest_framework import serializers

from .audit import audit
from .auth import AuthUser, has_role
from .clock import npt_today
from .crypto import dummy_password_hash
from .errors import BadRequestError, ForbiddenError
from .mail import deliverable, outgoing_mail_configured, send_in_background
from .validation import plain, validate

INVITE_LINK_TTL = timedelta(hours=24)
MAX_ACCOUNTS = 2000
MAX_INVITES = 200
PLACEHOLDER_DOMAIN = 'staff.invalid'
METHODS = ('email', 'phone')


def _m():
    from empora.db import models as m
    return m


class CreateAccountsIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=MAX_ACCOUNTS)


class InviteIn(serializers.Serializer):
    userIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=MAX_INVITES)
    method = serializers.ChoiceField(METHODS)


class CandidatesIn(serializers.Serializer):
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)


def _require_hr(user: AuthUser) -> str:
    if user.must_change_password:
        raise ForbiddenError('password change required')
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    if not user.company_id:
        raise ForbiddenError('user is not attached to a company')
    return user.company_id


def _without_account(company_id: str):
    """Active employees of the company that no account acts as (home record or membership)."""
    m = _m()
    home = m.AppUser.objects.filter(employee_id=OuterRef('pk'))
    member = m.CompanyMembership.objects.filter(employee_id=OuterRef('pk'))
    return (m.Employee.objects.for_company(company_id).filter(status=m.Employee.Status.ACTIVE)
            .exclude(Exists(home)).exclude(Exists(member)))


def _placed(qs, today):
    m = _m()
    here = m.EmployeeAssignment.objects.filter(employee_id=OuterRef('pk'), valid__contains=today)
    return qs.annotate(branch_id_now=Subquery(here.values('branch_id')[:1]), unit_id_now=Subquery(here.values('org_unit_id')[:1]),
                       branch_name=Subquery(here.values('branch__name_en')[:1]),
                       unit_name=Subquery(here.values('org_unit__name_en')[:1]))


def candidates(actor: AuthUser, query: dict | None = None) -> dict:
    """GET /auth/users/candidates?branchId&orgUnitId&q: employees without an account, with the login they would get."""
    company_id = _require_hr(actor)
    q = plain(validate(CandidatesIn, {k: v for k, v in (query or {}).items() if v not in (None, '')}))
    qs = _placed(_without_account(company_id), npt_today())
    if q.get('branchId'):
        qs = qs.filter(branch_id_now=q['branchId'])
    if q.get('orgUnitId'):
        qs = qs.filter(unit_id_now=q['orgUnitId'])
    if q.get('q'):
        qs = qs.filter(Q(emp_code__icontains=q['q']) | Q(name_en__icontains=q['q']))
    rows = list(qs.order_by('emp_code').values('id', 'emp_code', 'name_en', 'email', 'phone', 'work_mobile', 'branch_name',
                                               'unit_name')[:MAX_ACCOUNTS])
    taken = _taken_logins(company_id)
    code = _company_code(company_id)
    out = []
    for r in rows:
        login = _login_for(r, code, taken)
        out.append({'employeeId': str(r['id']), 'empCode': r['emp_code'], 'name': r['name_en'], 'branch': r['branch_name'],
                    'department': r['unit_name'], 'phone': r['work_mobile'] or r['phone'], 'login': login,
                    'canReceiveMail': deliverable(login)})
    return {'employees': out, 'mailConfigured': outgoing_mail_configured()}


def _company_code(company_id: str) -> str:
    return _m().Company.objects.filter(pk=company_id).values_list('code', flat=True).first() or 'company'


def _taken_logins(company_id: str) -> set[str]:
    """Logins already used by some account (every company: an e-mail address signs in to one account only). Only the
    company's own employees' work addresses and placeholders are checked against it."""
    m = _m()
    emails = {e.strip().lower() for e in m.Employee.objects.for_company(company_id).exclude(email__isnull=True)
              .values_list('email', flat=True) if e}
    return set(m.AppUser.objects.annotate(e=Lower('email')).filter(Q(e__in=emails) | Q(e__endswith=f'@{PLACEHOLDER_DOMAIN}'))
               .values_list('e', flat=True))


_SLUG = re.compile(r'[^a-z0-9]+')


def _slug(text: str) -> str:
    return _SLUG.sub('-', (text or '').strip().lower()).strip('-') or 'x'


def _login_for(e: dict, company_code: str, taken: set[str]) -> str:
    """The work e-mail when it is a real, free address; else <code>.<company>@staff.invalid (never receives mail)."""
    work = (e.get('email') or '').strip().lower()
    if work and deliverable(work) and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', work) and work not in taken:
        return work
    base = f"{_slug(e['emp_code'])}.{_slug(company_code)}"
    login, n = f'{base}@{PLACEHOLDER_DOMAIN}', 1
    while login in taken:
        n += 1
        login = f'{base}-{n}@{PLACEHOLDER_DOMAIN}'
    return login


def create_accounts(actor: AuthUser, body: dict) -> dict:
    """
    POST /auth/users/bulk {employeeIds}: a Pending account with the employee role for each employee of the active
    company who has none -> {'created': [...], 'skipped': [{employeeId, empCode?, reason}]}. Nobody is invited and
    no secret is made. Employees of another company are skipped as not found.
    """
    company_id = _require_hr(actor)
    b = plain(validate(CreateAccountsIn, body or {}))
    ids = list(dict.fromkeys(str(i) for i in b['employeeIds']))
    m = _m()
    free = {str(r['id']): r for r in _without_account(company_id).filter(pk__in=ids)
            .values('id', 'emp_code', 'name_en', 'email')}
    known = {str(i): c for i, c in m.Employee.objects.for_company(company_id).filter(pk__in=ids).values_list('id', 'emp_code')}
    skipped = []
    for i in ids:
        if i not in known:
            skipped.append({'employeeId': i, 'reason': 'employee not found'})
        elif i not in free:
            skipped.append({'employeeId': i, 'empCode': known[i], 'reason': 'already has an account, or has left'})
    created = []
    code = _company_code(company_id)
    unusable = dummy_password_hash()
    from empora.people.onboarding import start_for_new_account
    with transaction.atomic():
        taken = _taken_logins(company_id)
        for i in ids:
            e = free.get(i)
            if e is None:
                continue
            login = _login_for(e, code, taken)
            taken.add(login)
            u = m.AppUser.objects.create(company_id=company_id, employee_id=i, email=login, name=e['name_en'],
                                         password_hash=unusable, roles=['employee'], status=m.AppUser.Status.PENDING)
            audit('create', 'app_user', actor_id=actor.id, row_id=str(u.pk),
                  after={'email': login, 'roles': ['employee'], 'status': 'pending', 'employeeId': i, 'from': 'employee_record'})
            start_for_new_account(company_id, i, actor.id)
            created.append({'userId': str(u.pk), 'employeeId': i, 'empCode': e['emp_code'], 'name': e['name_en'],
                            'login': login, 'canReceiveMail': deliverable(login)})
    return {'created': created, 'skipped': skipped}


# ---------------------------------------------------------------- invitations

def _targets(actor: AuthUser, user_ids: list[str]) -> list:
    """The company's own accounts among these ids (accounts of another company are never found)."""
    m = _m()
    return list(m.AppUser.objects.home_of(actor.company_id).filter(pk__in=user_ids).select_related('employee'))


def _invitable_q() -> Q:
    """Pending, or invited and not used since (the link ran out or the PIN was lost): the invitation is sent again."""
    m = _m()
    return Q(status=m.AppUser.Status.PENDING) | (
        Q(status=m.AppUser.Status.ACTIVE, invited_at__isnull=False, last_login_at__isnull=True)
        & (Q(password_changed_at__isnull=True) | Q(password_changed_at__lt=F('invited_at'))))


def _invitable(u) -> bool:
    return _m().AppUser.objects.filter(_invitable_q(), pk=u.pk).exists()


def invitable_ids(actor: AuthUser, user_ids) -> set[str]:
    """Which of these home accounts the actor may invite now (the Users page's Invite action; invite repeats it)."""
    from .recovery import _facts, _powers, _refusal
    if actor.must_change_password or not has_role(actor, 'hr') or not user_ids:
        return set()
    m = _m()
    ids = [str(i) for i in m.AppUser.objects.home_of(actor.company_id).filter(_invitable_q(), pk__in=list(user_ids))
           .exclude(pk=actor.id).values_list('pk', flat=True)]
    powers = _powers(actor)
    return {uid for uid, t in _facts(ids).items() if _refusal(actor, powers, t) is None}


def invite(actor: AuthUser, body: dict, *, base: str | None) -> dict:
    """
    POST /auth/users/invite {userIds, method}: HR sends the invitations it chose. 'email': a set-password link to each
    login address (outgoing mail must be configured, and `base` safe for links). 'phone': a sign-in PIN for each,
    returned once here -> {'invited': [{userId, name, empCode, login}], 'pins': [{userId, name, empCode, pin}] (phone
    only), 'refused': [{userId, name?, reason}]}. Each account is invited in its own transaction.
    """
    from .recovery import _facts, _powers
    company_id = _require_hr(actor)
    b = plain(validate(InviteIn, body or {}))
    method = b['method']
    ids = list(dict.fromkeys(str(i) for i in b['userIds']))
    if method == 'email' and (not outgoing_mail_configured() or not base):
        raise BadRequestError('e-mail is not set up on this server; invite by phone (a sign-in PIN to hand over) instead')
    found = {str(u.pk): u for u in _targets(actor, ids)}
    facts = _facts(list(found))
    powers = _powers(actor)
    invited, pins, refused = [], [], []
    for uid in ids:
        u = found.get(uid)
        if u is None:
            refused.append({'userId': uid, 'reason': 'user not found'})
            continue
        if str(u.pk) == str(actor.id):
            refused.append({'userId': uid, 'name': u.name, 'reason': 'you cannot invite yourself'})
            continue
        rights = _rights_refusal(actor, powers, facts[uid])
        if rights:
            # Someone tried to take over an account with more rights than theirs: kept in the audit log.
            audit('refused', 'app_user', actor_id=actor.id, row_id=uid,
                  after={'attempt': 'invite', 'method': method, 'companyId': company_id})
            refused.append({'userId': uid, 'name': u.name, 'reason': rights})
            continue
        why = _invite_refusal(u, method)
        if why:
            refused.append({'userId': uid, 'name': u.name, 'reason': why})
            continue
        code = u.employee.emp_code if u.employee_id and u.employee else None
        if method == 'email':
            sent = _invite_by_email(actor, u, base)
        else:
            pin = _invite_by_phone(actor, u)
            sent = pin is not None
            if sent:
                pins.append({'userId': uid, 'name': u.name, 'empCode': code, 'pin': pin})
        if not sent:    # invited or changed by someone else meanwhile
            refused.append({'userId': uid, 'name': u.name, 'reason': 'the account changed meanwhile; reload and try again'})
            continue
        invited.append({'userId': uid, 'name': u.name, 'empCode': code, 'login': u.email})
    return {'invited': invited, 'refused': refused, **({'pins': pins} if method == 'phone' else {})}


def _rights_refusal(actor: AuthUser, powers, facts) -> str | None:
    from .recovery import _refusal
    why = _refusal(actor, powers, facts)
    return why.replace('reset their password', 'invite them') if why else None


def _invite_refusal(u, method: str) -> str | None:
    from empora.workforce.shopfloor import employee_only
    if not _invitable(u):
        return 'already active: reset the password instead' if u.status == 'active' else 'this account is disabled'
    e = u.employee if u.employee_id else None
    if e is not None and (e.status != 'active' or (e.exit_date and e.exit_date < npt_today())):
        return 'this person has left'
    if method == 'email' and not deliverable(u.email):
        return 'the login is not an e-mail address that receives mail; invite by phone or change the login first'
    if method == 'phone':
        if not u.employee_id:
            return 'a phone sign-in needs an employee record (the employee code signs in)'
        if not employee_only(u):
            return 'a sign-in PIN is only for accounts with the employee role alone; invite by e-mail'
    return None


@transaction.atomic
def _invite_by_email(actor: AuthUser, u, base: str) -> bool:
    from .recovery import _issue, reset_url
    m = _m()
    row = m.AppUser.objects.select_for_update().filter(_invitable_q(), pk=u.pk).first()
    if row is None:
        return False
    # Only the newest invitation works.
    (m.PasswordResetToken.objects.filter(user_id=u.pk, used_at__isnull=True, revoked_at__isnull=True)
     .update(revoked_at=Now()))
    m.AppUser.objects.filter(pk=u.pk).update(status=m.AppUser.Status.ACTIVE, invited_at=Now(), must_change_password=False,
                                             password_expires_at=None)
    token, expires = _issue(u.pk, m.PasswordResetToken.Purpose.INVITE, INVITE_LINK_TTL, row.password_hash, created_by=actor.id)
    audit('invite', 'app_user', actor_id=actor.id, row_id=str(u.pk),
          after={'method': 'email', 'login': u.email, 'expiresAt': expires.isoformat(), 'companyId': actor.company_id})
    company = m.Company.objects.filter(pk=actor.company_id).values_list('name_en', flat=True).first() or 'Your company'
    url = reset_url(base, token)
    hours = int(INVITE_LINK_TTL.total_seconds() // 3600)
    text = (f'Hello {u.name},\n\n{company} has set up an Empora account for you. Open this link within {hours} hours to '
            f'choose your password:\n\n{url}\n\nThen sign in with {u.email} and your new password.\n\n'
            'The link works once. If you did not expect this, tell your HR team.\n')
    to = u.email
    # After the commit, from a background thread: the link is only in this message, never stored or logged.
    transaction.on_commit(lambda: send_in_background('Your Empora account', text, to))
    return True


def _invite_by_phone(actor: AuthUser, u) -> str | None:
    """A new sign-in PIN, or None when the account is no longer invitable."""
    from empora.workforce.shopfloor import _hash_secret, _new_pin
    m = _m()
    pin = _new_pin()
    hashed = _hash_secret(pin)      # before the transaction: scrypt holds no locks
    with transaction.atomic():
        if not m.AppUser.objects.filter(_invitable_q(), pk=u.pk).update(
                status=m.AppUser.Status.ACTIVE, invited_at=Now(), must_change_password=False):
            return None
        m.SignInPin.objects.update_or_create(
            user_id=u.pk, create_defaults={'pin_hash': hashed, 'issued_by_id': actor.id},
            defaults={'pin_hash': hashed, 'failed_count': 0, 'retired_at': None, 'issued_at': Now(), 'issued_by_id': actor.id})
        audit('invite', 'app_user', actor_id=actor.id, row_id=str(u.pk),
              after={'method': 'phone', 'employeeId': str(u.employee_id), 'companyId': actor.company_id})
    return pin


# ---------------------------------------------------------------- the list's filters and counts

LIST_STATUSES = ('active', 'pending', 'disabled')


def filter_users(rows: list[dict], query: dict | None) -> dict:
    """The Users page list with its chips' counts (taken before the status filter) and the filters applied:
    status, branchId, role, q (name, login, employee code or phone)."""
    q = {k: v for k, v in (query or {}).items() if v not in (None, '')}
    text = (q.get('q') or '').strip().lower()

    def keep(r, with_status: bool) -> bool:
        if with_status and q.get('status') and r['status'] != q['status']:
            return False
        if q.get('branchId') and str(r.get('branch_id') or '') != q['branchId']:
            return False
        if q.get('role') and q['role'] not in (r.get('roles') or []):
            return False
        if text and not any(text in str(r.get(k) or '').lower() for k in ('name', 'email', 'emp_code', 'phone')):
            return False
        return True
    scoped = [r for r in rows if keep(r, False)]
    counts = {s: sum(1 for r in scoped if r['status'] == s) for s in LIST_STATUSES}
    return {'users': [r for r in scoped if keep(r, True)], 'counts': counts}


def employee_details(company_id: str, employee_ids) -> dict[str, dict]:
    """{employee id: code, branch (id and name) today, phone} for the Users page columns."""
    m = _m()
    ids = [e for e in {str(x) for x in employee_ids if x}]
    if not ids:
        return {}
    qs = _placed(m.Employee.objects.for_company(company_id).filter(pk__in=ids), npt_today())
    return {str(r['id']): {'emp_code': r['emp_code'], 'branch_id': str(r['branch_id_now']) if r['branch_id_now'] else None,
                           'branch': r['branch_name'], 'phone': r['work_mobile'] or r['phone']}
            for r in qs.values('id', 'emp_code', 'branch_id_now', 'branch_name', 'work_mobile', 'phone')}


def change_login(actor: AuthUser, uid, email: str, before: str) -> None:
    """A new login e-mail for a home account (the caller checked who may): unique, audited with before and after, and
    every session of the account ends. Call inside the update's transaction."""
    from .auth import revoke_sign_in
    from .errors import ConflictError
    m = _m()
    new = email.strip().lower()
    if new == (before or '').lower():
        return
    if m.AppUser.objects.annotate(e=Lower('email')).filter(e=new).exclude(pk=uid).exists():
        raise ConflictError('another account already signs in with that e-mail')
    m.AppUser.objects.filter(pk=uid).update(email=new)
    revoke_sign_in(uid)
    audit('change_login', 'app_user', actor_id=actor.id, row_id=str(uid), before={'email': before}, after={'email': new})


# ---------------------------------------------------------------- leavers

RELEASED_DOMAIN = 'released.invalid'


def close_leavers(today=None) -> dict:
    """
    The daily job (Rigo: "disabled automatically on separation, login released"). The day after an employee's exit
    date, the account whose home record it is becomes Disabled, every session ends and its login is renamed into a
    domain that never receives mail, so a new account can use it; the old login stays in the audit. An account that
    still works in another company of the group (a membership or a group role) keeps its login and stays as it is
    there; a membership for the leaver's record is disabled instead.
    """
    from .auth import company_access, revoke_sign_in
    m = _m()
    day = today or npt_today()
    closed, memberships = 0, 0
    leavers = (m.AppUser.objects.select_related('employee')
               .filter(status__in=(m.AppUser.Status.ACTIVE, m.AppUser.Status.PENDING), employee__exit_date__lt=day))
    for u in leavers.iterator():
        if company_access(u, day)[0]:
            continue
        released = f'left-{u.pk}@{RELEASED_DOMAIN}'
        with transaction.atomic():
            if not m.AppUser.objects.filter(pk=u.pk, status=u.status).update(status=m.AppUser.Status.DISABLED,
                                                                             email=released):
                continue
            revoke_sign_in(u.pk)
            m.SignInPin.objects.filter(user_id=u.pk, retired_at__isnull=True).update(retired_at=Now())
            audit('close_leaver', 'app_user', actor_id=None, row_id=str(u.pk),
                  before={'email': u.email, 'status': u.status},
                  after={'email': released, 'status': 'disabled', 'exitDate': u.employee.exit_date.isoformat(),
                         'companyId': str(u.company_id) if u.company_id else None})
        closed += 1
    for ms in (m.CompanyMembership.objects.select_related('employee')
               .filter(status=m.CompanyMembership.Status.ACTIVE, employee__exit_date__lt=day)):
        with transaction.atomic():
            if not (m.CompanyMembership.objects.filter(user_id=ms.user_id, company_id=ms.company_id,
                                                       status=m.CompanyMembership.Status.ACTIVE)
                    .update(status=m.CompanyMembership.Status.DISABLED)):
                continue
            m.Session.objects.filter(user_id=ms.user_id, active_company_id=ms.company_id).update(active_company=None)
            audit('close_leaver', 'company_membership', actor_id=None, row_id=str(ms.user_id),
                  before={'status': 'active'},
                  after={'status': 'disabled', 'companyId': str(ms.company_id),
                         'exitDate': ms.employee.exit_date.isoformat()})
        memberships += 1
    return {'accountsClosed': closed, 'membershipsClosed': memberships}
