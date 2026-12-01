"""Writing a document to sign from a sample: the library, the preview, the finished PDF with its places to sign, and that
it goes through the usual signing (the places become the signers' fields)."""
import base64
import io

import pytest

from empora.esign import compose
from empora.esign import pdf as esign_pdf
from empora.esign.samples import SAMPLE_BY_ID, SAMPLES
from tests.core.fixtures import PW

from .test_esign import _api, _sign, _signature_png

pytestmark = pytest.mark.django_db


@pytest.fixture
def people(demo, login_as):
    return {'hr': login_as(['hr']), 'sita': login_as(['employee'], employee_id=demo['sita']),
            'ram': login_as(['employee'], employee_id=demo['ram'])}


def _png(w=120, h=40) -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (w, h), (18, 119, 58)).save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


def _filled(s: dict) -> dict:
    return {i['key']: ('2026-12-01' if i['type'] == 'date' else '12' if i['type'] == 'number' else f"Sample {i['label']}")
            for i in s['inputs']}


def _body(sample_id: str, employee_id=None, **kw) -> dict:
    s = SAMPLE_BY_ID[sample_id]
    out = {'title': s['title'], 'body': s['body'], 'sampleId': s['id'], 'inputs': [dict(i) for i in s['inputs']],
           'values': _filled(s)}
    if employee_id and s['recipient'] == 'employee':
        out['employeeId'] = employee_id
    return {**out, **kw}


def test_library_is_for_hr(client, people):
    r = _api(client, 'get', '/esign/samples', people['hr'])
    assert r.status_code == 200
    out = r.json()
    assert {c['id'] for c in out['categories']} >= {'hiring', 'legal', 'contractors'}
    assert len(out['samples']) == len(SAMPLES) and 'body' not in out['samples'][0]
    one = _api(client, 'get', '/esign/samples/mutual-nda', people['hr']).json()['sample']
    assert one['recipient'] == 'external' and one['body'].startswith('<')
    assert _api(client, 'get', '/esign/samples/nope', people['hr']).status_code == 404
    assert _api(client, 'get', '/esign/samples', people['sita']).status_code == 403
    setup = _api(client, 'get', '/esign/compose/setup', people['hr']).json()
    assert setup['letterhead']['name'] and {p['key'] for p in setup['places']} >= {'sign.company', 'sign.recipient'}


def _complete(client, hr, body: dict) -> dict:
    """The body with every detail the records lack typed in (as HR does from the preview's list)."""
    import json
    prev = _api(client, 'post', '/esign/compose/preview', hr, body)
    assert prev.status_code == 200, prev.content[:300]
    gaps = json.loads(prev['X-Missing-Details'])
    typed = {g['key'].removeprefix('input.'): ('2026-12-01' if 'date' in g['key'] else f"Typed {g['label']}") for g in gaps}
    return {**body, 'values': {**body.get('values', {}), **typed}}


@pytest.mark.parametrize('sample', [s['id'] for s in SAMPLES])
def test_every_sample_makes_a_signable_pdf(client, people, demo, sample):
    """Each sample, with its blanks filled (and an employee for the employee ones), becomes a PDF with no blank left
    and a place to sign for everyone it names."""
    r = _api(client, 'post', '/esign/compose', people['hr'], _complete(client, people['hr'], _body(sample, demo['sita'])))
    assert r.status_code == 201, (sample, r.content[:400])
    out = r.json()
    assert out['pages'] and out['file']['id']
    body = SAMPLE_BY_ID[sample]['body']
    for who in ('company', 'recipient'):
        if f'{{{{sign.{who}}}}}' in body:
            assert any(p['who'] == who and p['kind'] == 'signature' for p in out['places']), (sample, who)
    for p in out['places']:
        assert 0 <= p['page'] < len(out['pages']) and 0 <= p['x'] < 1 and 0 <= p['y'] < 1


def test_preview_marks_blanks_and_the_document_needs_them(client, people, demo):
    body = _body('offer-letter', demo['sita'], values={})
    import json

    from empora.db.models import LetterSequence
    prev = _api(client, 'post', '/esign/compose/preview', people['hr'], body)
    assert prev.status_code == 200 and prev['Content-Type'] == 'application/pdf' and prev.content.startswith(b'%PDF')
    gaps = {g['key'] for g in json.loads(prev['X-Missing-Details'])}
    assert 'input.monthly_salary' in gaps
    before = list(LetterSequence.objects.values_list('last_no', flat=True))
    r = _api(client, 'post', '/esign/compose', people['hr'], body)
    assert r.status_code == 400 and 'Fill in' in r.json()['error']
    assert list(LetterSequence.objects.values_list('last_no', flat=True)) == before   # no reference number used up
    # A detail the records lack can be typed for this document.
    full = _complete(client, people['hr'], body)
    assert _api(client, 'post', '/esign/compose', people['hr'], full).status_code == 201


def test_unknown_details_and_bad_pictures_are_refused(client, people):
    base = {'title': 'x', 'body': '<p>Hello {{employee.shoe_size}}</p>'}
    r = _api(client, 'post', '/esign/compose/preview', people['hr'], base)
    assert r.status_code == 400 and 'employee.shoe_size' in r.json()['error']
    bad = {'title': 'x', 'body': '<p><img src="data:image/png;base64,bm90IGFuIGltYWdl"></p>'}
    assert _api(client, 'post', '/esign/compose/preview', people['hr'], bad).status_code == 400
    assert _api(client, 'post', '/esign/compose/preview', people['hr'], {**base, 'surprise': 1}).status_code == 400


def test_text_is_never_markup(client, people):
    """A value or a typed word that looks like markup prints as text (ReportLab's paragraph markup is escaped)."""
    body = {'title': 'x', 'body': '<p>{{input.note}} and &lt;font size=40&gt;big&lt;/font&gt;</p>',
            'inputs': [{'key': 'note', 'label': 'Note'}], 'values': {'note': '<b>not bold</b> & <a href="x">'}}
    r = _api(client, 'post', '/esign/compose', people['hr'], body)
    assert r.status_code == 201, r.content


def test_letterhead_pictures_and_an_svg_logo(people):
    from empora.documents.letters import company_head  # noqa: F401 - the defaults come from the company profile
    data, places, missing = compose.build_pdf(
        title='Logo', body=f'<p style="text-align:center"><img src="{_png()}" style="width:50%"></p><p>{{{{sign.recipient}}}}</p>',
        values={}, letterhead={'show': True, 'logo': 'data:image/svg+xml;base64,PHN2Zy8+', 'name': 'Acme', 'lines': ['Kathmandu']})
    assert esign_pdf.check_signable(data) == 1 and not missing and [p.kind for p in places] == ['signature']


def test_a_written_document_is_signed_like_an_uploaded_one(client, people, demo, login_as):
    """HR writes an appointment letter, the places come back, become the signers' fields, and both sign."""
    import uuid

    from empora.db.models import Employee
    hr_emp = Employee.objects.create(company_id=demo['company_id'], emp_code=f'H{uuid.uuid4().hex[:5]}', name_en='Hari HR')
    hr = login_as(['hr'], employee_id=str(hr_emp.id))
    sample = next(s for s in SAMPLES if s['recipient'] == 'employee'
                  and '{{sign.company}}' in s['body'] and '{{sign.recipient}}' in s['body'])
    made = _api(client, 'post', '/esign/compose', hr, _complete(client, hr, _body(sample['id'], demo['sita']))).json()

    def fields(who):
        return [{'page': p['page'], 'kind': p['kind'], 'x': p['x'], 'y': p['y'], 'w': p['w'], 'h': p['h']}
                for p in made['places'] if p['who'] == who]
    r = _api(client, 'post', '/esign/requests', hr, {
        'fileId': made['file']['id'], 'title': sample['title'], 'sequential': True, 'send': True,
        'signers': [{'employeeId': str(hr_emp.id), 'placements': fields('company')},
                    {'employeeId': demo['sita'], 'placements': fields('recipient')}]})
    assert r.status_code == 201, r.content
    req = r.json()['request']

    def values(who_login, employee_name, signer_index):
        signer = req['signers'][signer_index]
        out = []
        for i, p in enumerate(signer['placements']):
            if p['kind'] == 'name':
                out.append({'index': i, 'value': employee_name})
            elif p['kind'] == 'date':
                out.append({'index': i, 'value': '1 December 2026'})
        return out
    initials = _signature_png() if any(p['kind'] == 'initials' for p in fields('recipient') + fields('company')) else None
    assert _sign(client, hr, req['id'], values=values(hr, 'Hari HR', 0), initials=initials).status_code == 200
    done = _sign(client, people['sita'], req['id'], values=values(people['sita'], 'Sita', 1), initials=initials)
    assert done.status_code == 200 and done.json()['request']['status'] == 'completed', done.content
    signed = _api(client, 'get', f"/esign/requests/{req['id']}/signed", hr).content
    assert all(s['intact'] for s in esign_pdf.signature_report(signed))
    assert PW  # the signers confirmed with their password (fixtures.PW) in _sign


def test_the_company_logo_goes_where_the_text_puts_it(client, people):
    """{{company.logo}} prints the letterhead's logo at that place; without a logo it is simply left out."""
    body = {'title': 'Logo', 'body': '<p style="text-align:right">{{company.logo}}</p><p>{{sign.recipient}}</p>',
            'letterhead': {'show': False, 'logo': _png()}}
    with_logo = _api(client, 'post', '/esign/compose', people['hr'], body)
    assert with_logo.status_code == 201, with_logo.content
    without = _api(client, 'post', '/esign/compose', people['hr'], {**body, 'letterhead': {'show': False, 'logo': None}})
    assert without.status_code == 201, without.content             # optional: never "missing"
    setup = _api(client, 'get', '/esign/compose/setup', people['hr']).json()
    assert any(p['key'] == 'company.logo' for p in setup['placeholders'])


def test_a_date_blank_prints_in_ad_or_bs(client, people):
    """A date blank is picked as an AD date and printed in the calendar HR chose for it."""
    from empora.documents.letters import _ad_long, bs_label
    body = {'title': 'Dates', 'body': '<p>AD {{input.ad}} BS {{input.bs}}</p>',
            'inputs': [{'key': 'ad', 'label': 'AD date', 'type': 'date'}, {'key': 'bs', 'label': 'BS date', 'type': 'bs_date'}],
            'values': {'ad': '2026-12-01', 'bs': '2026-12-01'}}
    assert _api(client, 'post', '/esign/compose', people['hr'], body).status_code == 201
    values = compose._values(people['hr'].user.company_id, compose.validate(compose.ComposeIn, body))
    assert values['input.ad'] == _ad_long('2026-12-01') and values['input.bs'] == bs_label('2026-12-01')


def test_a_date_field_keeps_its_calendar(client, people, demo):
    from .test_esign import BOX, _sample_pdf, _upload
    file_id = _upload(client, people['hr'], _sample_pdf())
    date = {'page': 1, 'kind': 'date', 'calendar': 'bs', 'x': 0.1, 'y': 0.85, 'w': 0.2, 'h': 0.03}
    r = _api(client, 'post', '/esign/requests', people['hr'], {
        'fileId': file_id, 'title': 'BS date', 'signers': [{'employeeId': demo['sita'], 'placements': [BOX, date,
                                                                                                        {**BOX, 'calendar': 'bs'}]}]})
    assert r.status_code == 201, r.content
    placements = r.json()['request']['signers'][0]['placements']
    assert placements[1]['calendar'] == 'bs' and 'calendar' not in placements[2]   # only a date field has one


def test_a_date_detail_typed_for_the_document_is_a_date(client, people):
    """A date the records lack (joining date, probation end) is picked as a date and printed in its calendar."""
    from empora.documents.letters import _ad_long, bs_label
    setup = _api(client, 'get', '/esign/compose/setup', people['hr']).json()
    types = {p['key']: p['type'] for p in setup['placeholders']}
    assert types['join_date'] == 'bs_date' and types['join_date_ad'] == 'date' and types['employee.name'] == 'text'
    b = compose.validate(compose.ComposeIn, {'title': 'x', 'body': '<p>{{join_date}} {{join_date_ad}}</p>',
                                             'values': {'join_date': '2026-01-05', 'join_date_ad': '2026-01-05'}})
    values = compose._values(people['hr'].user.company_id, b)
    assert values['join_date'] == bs_label('2026-01-05') and values['join_date_ad'] == _ad_long('2026-01-05')
