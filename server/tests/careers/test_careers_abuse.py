"""
Phase 2 WP4 regression tests for the public careers form (SEC-B-10): the shared limiter keyed per client network and
checked after the job, daily caps, a confirmation mail without applicant text, the PDF active-content check, and
retention for applications to open jobs. Each test fails on the Phase 1 code.
"""
import base64
import uuid
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from django.test import Client

from hajiri.careers import services as careers
from hajiri.db.models import HiringApplication, HiringCandidate
from hajiri.hiring import services as hiring
from tests.support.sql import execute, one, rows
from tests.web.factories import make_company, make_user

pytestmark = pytest.mark.django_db

PDF = b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n%%EOF'


def _url(data: bytes) -> str:
    return 'data:application/pdf;base64,' + base64.b64encode(data).decode()


@pytest.fixture(autouse=True)
def _reset_limiter():
    careers.apply_limiter.reset()
    yield


@pytest.fixture
def job():
    co = make_company('solo', 'Solo Traders')
    hr = make_user(co, roles=['hr'])
    jid = hiring.create_job(hr, {'title': 'Accountant', 'description': 'Keep the books of a busy trading house in order.'})
    hiring.publish_job(hr, jid)
    return {'company': co, 'hr': hr, 'id': jid}


def apply(job_id, n=0, ip='198.51.100.10', **body):
    b = {'name': f'Gita Rai {n}', 'email': f'gita{n}@example.com', 'phone': '9800000001', 'cvFilename': 'cv.pdf',
         'cvDataUrl': _url(PDF), 'consent': True, **body}
    return Client().post(f'/api/v1/public/careers/jobs/{job_id}/apply', b, content_type='application/json', REMOTE_ADDR=ip)


def test_the_sixth_application_from_one_ipv6_64_gets_429(job):
    for i in range(5):
        assert apply(job['id'], i, ip=f'2001:db8:77:1::{i + 1}').status_code == 201
    r = apply(job['id'], 5, ip='2001:db8:77:1:ffff:ffff:ffff:fffe')
    assert r.status_code == 429 and r.json() == {'error': careers.TOO_MANY}
    assert apply(job['id'], 6, ip='2001:db8:77:2::1').status_code == 201      # another subscriber
    assert HiringApplication.objects.count() == 6


def test_posts_to_jobs_that_do_not_exist_do_not_use_up_the_budget(job):
    for _ in range(10):
        assert apply(str(uuid.uuid4())).status_code == 404
    for i in range(5):
        assert apply(job['id'], i).status_code == 201
    assert apply(job['id'], 9).status_code == 429


def test_the_confirmation_mail_carries_no_applicant_text(job):
    spam = 'Dear friend, claim your prize at https://evil.example/win'
    assert apply(job['id'], name=spam).status_code == 201
    mail = one("SELECT title, body, to_email FROM notification_outbox WHERE template = 'hiring.received'")
    assert mail['to_email'] == 'gita0@example.com'
    assert 'evil.example' not in mail['body'] + mail['title'] and 'friend' not in mail['body']
    assert mail['body'].startswith('Thank you for applying for the Accountant role at Solo Traders.')


@pytest.mark.parametrize('pdf', [
    b'%PDF-1.4\n1 0 obj<</Type/Catalog/OpenAction<</S/JavaScript/JS(app.alert(1))>>>>endobj\n%%EOF',
    b'%PDF-1.4\n1 0 obj<</Type/Catalog/OpenAction<</S/J#61vaScript/J#53(x)>>>>endobj\n%%EOF',
    b'%PDF-1.4\n1 0 obj<</Type/Catalog/Names<</EmbeddedFiles 2 0 R>>>>endobj\n%%EOF',
    b'%PDF-1.4\n1 0 obj<</Type/Action/S/Launch/F(cmd.exe)>>endobj\n%%EOF',
    b'%PDF-1.5\n7 0 obj<</Type/ObjStm/N 1/First 4/Filter/FlateDecode>>stream\n'
    + zlib.compress(b'1 0 <</Type/Catalog/AA<</O 3 0 R>>>>') + b'\nendstream\nendobj\n%%EOF',
])
def test_a_cv_with_active_content_is_refused_and_nothing_is_stored(job, pdf):
    r = apply(job['id'], cvDataUrl=_url(pdf))
    assert r.status_code == 400 and 'active content' in r.json()['error']
    assert not HiringApplication.objects.exists() and not rows("SELECT 1 FROM stored_file WHERE purpose = 'hiring_cv'")


def test_an_encrypted_or_unscannable_cv_is_refused(job):
    enc = b'%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R/Encrypt 9 0 R>>\n%%EOF'
    assert 'password' in apply(job['id'], cvDataUrl=_url(enc)).json()['error']
    lzw = b'%PDF-1.5\n7 0 obj<</Type/ObjStm/Filter/LZWDecode>>stream\nxx\nendstream\nendobj\n%%EOF'
    assert apply(job['id'], 1, cvDataUrl=_url(lzw)).status_code == 400


def test_a_plain_cv_with_links_and_compressed_pages_is_accepted_as_a_pdf_file(job):
    page = zlib.compress(b'BT /F1 12 Tf (Gita Rai) Tj ET /JS /AA')    # page content is not read as structure
    pdf = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R/OpenAction[3 0 R/Fit]>>endobj\n'
           b'4 0 obj<</Type/Annot/Subtype/Link/A<</S/URI/URI(https://linkedin.example/gita)>>>>endobj\n'
           b'5 0 obj<</Length 9/Filter/FlateDecode>>stream\n' + page + b'\nendstream\nendobj\n%%EOF')
    assert apply(job['id'], cvDataUrl=_url(pdf), cvFilename='my cv.html').status_code == 201
    assert one("SELECT filename FROM stored_file WHERE purpose = 'hiring_cv'")['filename'] == 'my cv.html.pdf'


def test_daily_caps_per_job_and_company(job, settings):
    settings.CAREERS_DAILY_CAP_PER_JOB = 2
    assert apply(job['id'], 1, ip='198.51.100.1').status_code == 201
    assert apply(job['id'], 2, ip='198.51.100.2').status_code == 201
    full = apply(job['id'], 3, ip='198.51.100.3')
    assert full.status_code == 429 and full.json() == {'error': careers.FULL_TODAY}
    settings.CAREERS_DAILY_CAP_PER_JOB = 100
    settings.CAREERS_DAILY_CAP_PER_COMPANY = 2
    assert apply(job['id'], 4, ip='198.51.100.4').status_code == 429


def test_each_client_behind_the_trusted_proxy_has_its_own_budget(job, settings):
    from hajiri.core.net import parse_trusted_proxies
    settings.TRUSTED_PROXIES = parse_trusted_proxies('10.0.0.5')

    def via_proxy(n, client):
        b = {'name': f'P {n}', 'email': f'p{n}@example.com', 'phone': '9800000001', 'cvFilename': 'cv.pdf',
             'cvDataUrl': _url(PDF), 'consent': True}
        return Client().post(f"/api/v1/public/careers/jobs/{job['id']}/apply", b, content_type='application/json',
                             REMOTE_ADDR='10.0.0.5', HTTP_X_FORWARDED_FOR=client)
    for i in range(5):
        assert via_proxy(i, '203.0.113.1').status_code == 201
    assert via_proxy(5, '203.0.113.1').status_code == 429
    assert via_proxy(6, '203.0.113.2').status_code == 201


def test_stale_applications_to_open_jobs_are_purged_after_retention(job):
    assert apply(job['id'], 1).status_code == 201       # untouched: removed after retention
    assert apply(job['id'], 2).status_code == 201       # moved forward by HR: kept
    moved = HiringApplication.objects.get(candidate__email='gita2@example.com')
    HiringApplication.objects.filter(pk=moved.pk).update(furthest_stage=1, stage='Screening')
    later = datetime.now(timezone.utc) + timedelta(days=181)
    assert hiring.purge_rejected_candidates(later) == 0          # the Phase 1 purge never touched open applications
    assert hiring.purge_stale_applications(later, dry_run=True) == 1
    assert HiringCandidate.objects.filter(purged_at__isnull=True).count() == 2
    assert hiring.purge_stale_applications(later) == 1
    gone = HiringApplication.objects.select_related('candidate').get(candidate__name='Removed candidate')
    assert (gone.candidate.email, gone.cv_file_id, gone.status) == (None, None, 'withdrawn')
    assert HiringCandidate.objects.get(email='gita2@example.com').purged_at is None
    assert hiring.purge_stale_applications(datetime.now(timezone.utc) + timedelta(days=30)) == 0


def test_the_nightly_job_runs_both_purges_and_the_command_previews(job, settings, capsys):
    from django.core.management import call_command
    from hajiri.hiring.jobs import candidates_purged
    assert apply(job['id'], 1).status_code == 201
    execute("UPDATE hiring_application SET created_at = now() - interval '200 days', stage_changed_at = now() - interval '200 days'")
    call_command('purge_candidates', '--dry-run')
    out = capsys.readouterr().out
    assert 'solo: retention 180 days; 0 with closed applications, 1 with stale applications' in out and 'nothing was removed' in out
    settings.HIRING_PURGE_STALE_APPLICATIONS = False
    assert candidates_purged(datetime.now(timezone.utc)) == 0
    settings.HIRING_PURGE_STALE_APPLICATIONS = True
    assert candidates_purged(datetime.now(timezone.utc)) == 1
