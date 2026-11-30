"""empora.core.links: every link an e-mail carries comes from PUBLIC_URL, with a safe fallback."""
from django.test import RequestFactory

from empora.core import links


def test_public_url_uses_the_setting_whatever_the_request_says(settings):
    settings.PUBLIC_URL = 'https://hr.example.com'
    settings.ALLOWED_HOSTS = ['*']
    forged = RequestFactory().get('/', HTTP_HOST='evil.test')
    assert links.public_base(forged) == 'https://hr.example.com'
    assert links.public_url('/me/payslips/7', forged) == 'https://hr.example.com/me/payslips/7'
    assert links.public_url('me/payslips/7') == 'https://hr.example.com/me/payslips/7'


def test_without_the_setting_the_link_is_a_bare_path_or_an_exactly_named_host(settings):
    settings.PUBLIC_URL = ''
    settings.ALLOWED_HOSTS = ['*']
    req = RequestFactory().get('/', HTTP_HOST='hr.acme.test')
    assert links.public_base() is None
    assert links.public_base(req) is None
    assert links.public_url('/me/payslips/7') == '/me/payslips/7'
    settings.ALLOWED_HOSTS = ['hr.acme.test']
    assert links.public_base(req) == 'http://hr.acme.test'
    assert links.public_base(req, by_email=False) == 'http://hr.acme.test'
