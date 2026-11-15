import base64

import pytest

from hajiri.core import crypto


@pytest.fixture(autouse=True)
def _secrets(settings):
    """Fixed test secrets; the field cipher is cached, so it is reset around each test."""
    settings.DATA_ENCRYPTION_KEY = base64.b64encode(bytes(range(32))).decode()
    settings.PASSWORD_PEPPER = 'test-pepper-0123456789'
    # New hashes at the Phase 1 cost (p=1) keep the suite fast; tests/core/test_secrets.py covers the production cost
    # (p=3) and the rehash from one to the other.
    settings.PASSWORD_SCRYPT_P = 1
    crypto.field_cipher.cache_clear()
    yield
    crypto.field_cipher.cache_clear()


@pytest.fixture(autouse=True, scope='session')
def _browser_fetch_metadata():
    """The test client acts like the web app in a current browser: every request carries `Sec-Fetch-Site: same-origin`,
    which browsers set themselves on same-site fetches. Cookie writes need it (or an Origin of this site) since SEC-A-25.
    A test of a foreign or non-browser request overrides it: HTTP_SEC_FETCH_SITE='cross-site', or None to send none."""
    from django.test.client import RequestFactory
    original = RequestFactory._base_environ

    def _base_environ(self, **request):
        environ = original(self, **request)
        environ.setdefault('HTTP_SEC_FETCH_SITE', 'same-origin')
        if environ['HTTP_SEC_FETCH_SITE'] is None:
            del environ['HTTP_SEC_FETCH_SITE']
        return environ

    RequestFactory._base_environ = _base_environ
    yield
    RequestFactory._base_environ = original


@pytest.fixture
def company(db):
    from hajiri.db.models import Company
    return Company.objects.create(code='ACME', name_en='Acme Pvt. Ltd.')
