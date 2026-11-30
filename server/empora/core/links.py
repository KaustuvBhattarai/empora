"""
Addresses that go into e-mails. Every link an e-mail carries is built here, from the PUBLIC_URL setting (the address
people open Empora at). A link is never built from a request's Host header on its own: unset, `public_base` yields the
request's address only where the caller has a request and ALLOWED_HOSTS names every host exactly, otherwise nothing,
and `public_url` then gives the bare path.
"""
from django.conf import settings


def exact_hosts() -> bool:
    return all(h and h != '*' and not h.startswith('.') for h in settings.ALLOWED_HOSTS)


def public_base(request=None, *, by_email: bool = True) -> str | None:
    """PUBLIC_URL; else the address this request came to (for e-mail only when ALLOWED_HOSTS is exact); else None."""
    base = (getattr(settings, 'PUBLIC_URL', '') or '').strip().rstrip('/')
    if base:
        return base
    if request is None or (by_email and not exact_hosts()):
        return None
    return request.build_absolute_uri('/').rstrip('/')


def public_url(path: str, request=None) -> str:
    """The full address of an app path ('/me/payslips/1') for an e-mail; the bare path when no public address is known."""
    path = '/' + path.lstrip('/')
    base = public_base(request)
    return f'{base}{path}' if base else path
