"""
Company profile fields and employee-code numbering (AD-26): the profile keeps the new fields, a new employee is offered
the next code, the next number moves on when a code of that form is used, and the printed address uses the parts.
"""
from empora.company_settings.address import full_address
from empora.company_settings.numbering import next_code, note_code_used
from empora.core.settings_store import get_setting

from .conftest import Api


def _profile(world, **extra):
    r = Api(world.hr).put('/settings/company.profile', {'nameEn': 'Demo Pvt. Ltd.', **extra})
    assert r.status_code == 200, r.json()


def test_the_profile_keeps_the_new_fields(world):
    _profile(world, shortName='Demo', registrationNo='123/078', city='Kathmandu', district='Kathmandu', province='Bagmati',
             phone='01-4000000', email='hr@demo.test', website='https://demo.test', taxOffice='Large Taxpayers Office')
    p = get_setting(str(world.company.id), 'company.profile')
    assert p['registrationNo'] == '123/078' and p['taxOffice'] == 'Large Taxpayers Office' and p['province'] == 'Bagmati'


def test_no_numbering_means_no_suggestion(world):
    assert Api(world.hr).get('/employees/next-code').json() == {'code': None}


def test_the_next_code_is_offered_and_moves_on(world):
    cid = str(world.company.id)
    _profile(world, empCodePrefix='D-', empCodeNext=3, empCodePad=4)
    assert next_code(cid) == {'code': 'D-0003'}
    assert Api(world.hr).get('/employees/next-code').json() == {'code': 'D-0003'}
    assert Api(world.sita).get('/employees/next-code').status_code == 403
    # A code of that form moves the number past it; another form leaves it.
    note_code_used(cid, 'D-0007')
    assert next_code(cid) == {'code': 'D-0008'}
    note_code_used(cid, 'E999')
    note_code_used(cid, 'D-0002')
    assert next_code(cid) == {'code': 'D-0008'}


def test_a_taken_number_is_skipped(world):
    cid = str(world.company.id)
    _profile(world, empCodePrefix='E', empCodeNext=1)
    # E001 and E002 exist (the world's people use E001, E002 with a zero pad of 3, which is a different spelling).
    assert next_code(cid)['code'] == 'E1'
    _profile(world, empCodePrefix='E00', empCodeNext=1)
    assert next_code(cid)['code'] == 'E003'


def test_the_address_is_joined_from_its_parts():
    assert full_address({'address': 'Thamel', 'city': 'Kathmandu', 'province': 'Bagmati'}) == 'Thamel, Kathmandu, Bagmati'
    assert full_address({'address': 'Thamel'}) == 'Thamel'
    assert full_address({}) is None
    assert full_address(None) is None
