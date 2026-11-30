"""
Letter template editor parity (EV-18), as RigoHR's HR Letter Templates: formatted text kept to an allowlist, the page
(size, orientation, margins), event letters that read the event's new values, custom inputs asked for when a letter is
issued (a Date in BS among them), the company's custom placeholders, and a letterhead that can be left off with room
for a pre-printed header. Unknown placeholders are still refused.
"""
from __future__ import annotations

import pytest
from django.db import transaction

from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.documents.html_clean import clean_html
from empora.people.career import record_career_event
from tests.support.sql import execute, one

from .test_api_contract import Apps, a  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db

HTML = ('<p style="text-align:center;background-image:url(x.png)" onclick="steal()">Dear {{employee.name}},</p>'
        '<script>alert(1)</script><img src="https://x.test/a.png" onerror="y()">'
        '<table><tr><td colspan="2" style="border:1px solid #999">{{employee.he_she_cap}} joined on {{join_date}}.</td></tr></table>'
        '<a href="javascript:x()">link</a><ul><li><b>Grade</b> {{grade}}</li></ul>')


def test_the_allowlist_keeps_letter_markup_only():
    out = clean_html(HTML)
    assert '<script' not in out and 'alert' not in out and 'onclick' not in out and 'onerror' not in out
    assert '<img' not in out and '<a ' not in out and 'link' in out and 'url(' not in out
    assert '<p style="text-align:center">' in out and '<td colspan="2" style="border:1px solid #999">' in out
    assert clean_html('<p>a<b>b</p>c') == '<p>a<b>b</b></p>c'
    assert clean_html('<style>p{}</style><p>&lt;x&gt;</p>') == '<p>&lt;x&gt;</p>'
    assert clean_html('<span style="color:expression(alert(1));font-weight:bold">x</span>') == '<span style="font-weight:bold">x</span>'


def test_formatted_template_on_its_page(a: Apps):
    execute("UPDATE employee SET name_en = 'Sita <i>Sharma</i>' WHERE id = %s", [a.w.sita_id])
    r = a.hr.post('/documents/templates', {
        'code': 'joining', 'name': 'Joining note', 'subject': 'Joining of {{employee.first_name}}', 'body': HTML,
        'bodyFormat': 'html', 'pageSize': 'A5', 'orientation': 'landscape',
        'margins': {'top': 10, 'right': 12, 'bottom': 10, 'left': 12}})
    assert r.status_code == 201, r.json()
    tid = r.json()['id']
    t = next(x for x in a.hr.get('/documents/templates').json()['templates'] if x['id'] == tid)
    assert (t['body_format'], t['page_size'], t['orientation'], t['margins']) == (
        'html', 'A5', 'landscape', {'top': 10, 'right': 12, 'bottom': 10, 'left': 12})
    assert '<script' not in t['body'] and 'onclick' not in t['body']
    p = a.hr.post('/documents/templates/preview', {'employeeId': a.w.sita_id, 'templateId': tid}).json()
    assert '@page{size:A5 landscape;margin:10mm 12mm 10mm 12mm}' in p['html']
    assert 'Dear Sita &lt;i&gt;Sharma&lt;/i&gt;,' in p['html'] and 'She joined on' in p['html']
    # Unknown placeholders are still refused, in formatted text too.
    bad = a.hr.patch(f'/documents/templates/{tid}', {'body': '<p>{{employee.nam}}</p>', 'bodyFormat': 'html'})
    assert bad.status_code == 400 and 'employee.nam' in bad.json()['error']
    # A plain template is unchanged: A4 portrait, no page rules of its own.
    plain = a.hr.post('/documents/templates/preview', {'employeeId': a.w.sita_id, 'templateId': a.template('experience')}).json()
    assert 'size:A5' not in plain['html'] and '<div class="head">' in plain['html']


def test_event_letter_with_inputs_and_custom_placeholders(a: Apps):
    cid = str(a.w.co.id)
    sup = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'SUP', 'Supervisor') RETURNING id", [cid])['id'])
    with transaction.atomic():
        ev = record_career_event(company_id=cid, employee_id=a.w.sita_id, kind='promotion', effective_date=npt_today(),
                                 details={'designationId': sup, 'reason': 'Annual review'})
    assert ev['status'] == 'applied'
    assert a.hr.put('/documents/custom-placeholders', {'items': [{'key': 'ceo', 'label': 'CEO', 'value': 'Hari Prasad'}]}
                    ).json() == {'items': [{'key': 'ceo', 'label': 'CEO', 'value': 'Hari Prasad'}]}
    body = ('Promoted to {{event.designation}} from {{event.previous_designation}} on {{event.date}} ({{event.reason}}).\n\n'
            'Board meeting: {{input.board_date}}. {{input.remarks}}\n\n{{custom.ceo}}')
    inputs = [{'key': 'board_date', 'label': 'Board meeting date', 'type': 'bs_date', 'required': True},
              {'key': 'remarks', 'label': 'Remarks', 'type': 'long_text', 'required': False}]
    r = a.hr.post('/documents/templates', {'code': 'promo_event', 'name': 'Promotion (event)', 'subject': 'Promotion',
                                           'body': body, 'careerKind': 'promotion', 'inputs': inputs})
    assert r.status_code == 201, r.json()
    tid = r.json()['id']
    # One template per event; an input the template does not declare is unknown.
    again = a.hr.post('/documents/templates', {'code': 'promo2', 'name': 'Other', 'subject': 'x', 'body': 'x', 'careerKind': 'promotion'})
    assert again.status_code == 409
    assert a.hr.post('/documents/templates', {'code': 'x1', 'name': 'X', 'subject': 'x', 'body': '{{input.nope}}'}).status_code == 400
    # The preview reads the employee's latest promotion; the Date in BS input prints in BS.
    p = a.hr.post('/documents/templates/preview', {'employeeId': a.w.sita_id, 'templateId': tid,
                                                    'inputValues': {'board_date': '2026-11-20'}}).json()
    assert 'Promoted to Supervisor from Software Engineer' in p['html'] and 'Annual review' in p['html']
    assert bs_label('2026-11-20') in p['html'] and 'Hari Prasad' in p['html'] and p['missing'] == []
    # Issuing asks for the required input; the optional one may stay empty.
    no = a.hr.post('/documents/letters', {'templateId': tid, 'employeeId': a.w.sita_id, 'eventId': ev['id']})
    assert no.status_code == 400 and no.json()['error'] == 'Fill in: Board meeting date'
    ok = a.hr.post('/documents/letters', {'templateId': tid, 'employeeId': a.w.sita_id, 'eventId': ev['id'],
                                          'inputs': {'board_date': '2026-11-20', 'remarks': ''}})
    assert ok.status_code == 201, ok.json()
    html = a.hr.get(f"/documents/letters/{ok.json()['id']}/html").content.decode()
    assert 'Promoted to Supervisor' in html and bs_label('2026-11-20') in html
    # A custom placeholder a template uses cannot be removed.
    assert a.hr.put('/documents/custom-placeholders', {'items': []}).status_code == 409
    groups = {g['group']: g for g in a.hr.get('/documents/placeholders').json()['groups']}
    assert {'key': 'event.designation', 'label': 'New designation'} in groups['event']['placeholders']
    assert groups['custom']['placeholders'] == [{'key': 'custom.ceo', 'label': 'CEO'}]


def test_letterhead_off_leaves_room_for_a_preprinted_header(a: Apps):
    s = {'signatoryName': 'Gita HR', 'signatoryTitle': 'HR Manager', 'refPrefix': 'HR', 'printLetterhead': False,
         'topMargin': 120, 'companyEmail': 'hr@demo.test', 'companyPhone': None, 'companyWebsite': 'demo.test'}
    assert a.hr.put('/documents/letter-settings', s).json() == {'settings': s}
    p = a.hr.post('/documents/templates/preview', {'employeeId': a.w.sita_id, 'subject': 'Hello',
                                                    'body': 'Write to {{company.email}} or see {{company.website}}.'}).json()
    assert '<div class="head">' not in p['html'] and '.top{height:120px}' in p['html'] and '<div class="top"></div>' in p['html']
    assert 'Write to hr@demo.test or see demo.test.' in p['html']
