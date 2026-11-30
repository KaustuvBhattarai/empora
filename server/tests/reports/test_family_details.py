"""RP-12: family and nominee details as RigoHR's Family and Nominee forms and reports keep them."""
from empora.people import service as ppl
from empora.reports import service
from empora.reports.csv import table_response
from empora.reports.people import people_report
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import one

D = '2026-11-30'
HOME = {'province': 'Gandaki', 'district': 'Kaski', 'municipality': 'Pokhara Metropolitan City', 'ward': 8, 'street': 'Lakeside'}


def family(p):
    return [
        {'name': 'Hari Sharma', 'relation': 'father', 'dob': '1960-02-01', 'nationality': 'Nepali'},
        {'name': 'Gita Sharma', 'relation': 'mother', 'isNominee': True, 'nomineeShare': 100, 'insuranceEligible': True,
         'nomineeAddress': HOME},
        {'name': 'Ram Sharma', 'relation': 'spouse', 'occupation': 'Teacher'},
        {'name': 'Asha', 'relation': 'daughter', 'dob': '2014-12-01', 'isDependent': True},
        {'name': 'Bikash', 'relation': 'son', 'dob': '2017-06-15', 'isDependent': True},
        {'name': 'Grandpa', 'relation': 'grandfather'},
    ]


def test_the_profile_keeps_nationality_insurance_and_the_nominee_address(p):
    assert ppl.save_section(p['hr'], p['sita'], 'family', {'members': family(p)})['pending'] is False
    members = ppl.profile(p['hr'], p['sita'])['profile']['family']['members']
    gita = next(m for m in members if m['name'] == 'Gita Sharma')
    assert (gita['insuranceEligible'], gita['nomineeAddress']) == (True, HOME)
    assert next(m for m in members if m['name'] == 'Hari Sharma')['nationality'] == 'Nepali'
    # Saving the same list again changes nothing, and an empty address is no address.
    assert ppl.save_section(p['hr'], p['sita'], 'family', {'members': family(p)})['changes'] == []
    blank = [{**m, 'nomineeAddress': {'province': None, 'ward': None}} if m['name'] == 'Gita Sharma' else m for m in family(p)]
    assert ppl.save_section(p['hr'], p['sita'], 'family', {'members': blank})['changes'] != []
    assert one("SELECT nominee_address FROM employee_family WHERE name = 'Gita Sharma'")['nominee_address'] is None
    # Only a nominee keeps an address.
    other = [{**m, 'nomineeAddress': HOME} if m['name'] == 'Hari Sharma' else m for m in family(p)]
    ppl.save_section(p['hr'], p['sita'], 'family', {'members': other})
    assert one("SELECT nominee_address FROM employee_family WHERE name = 'Hari Sharma'")['nominee_address'] is None


def test_nominees_added_not_added_and_their_addresses(p):
    ppl.save_section(p['hr'], p['sita'], 'family', {'members': family(p)})
    added = people_report(p['hr'], 'nominees', {})
    assert [c.header for c in added.columns][-5:] == ['Province', 'District', 'Local body', 'Ward', 'House and locality']
    gita = next(r for r in added.rows if r['nominee'] == 'Gita Sharma')
    assert (gita['province'], gita['district'], gita['local_body'], gita['ward'], gita['locality']) == (
        'Gandaki', 'Kaski', 'Pokhara Metropolitan City', '8', 'Lakeside')
    assert 'Gandaki,Kaski,Pokhara Metropolitan City,8,Lakeside' in table_response(added).content.decode()
    # Not added: every person in scope without a nominee, one row each, with the nominee columns empty.
    missing = people_report(p['hr'], 'nominees', {'nominee': 'missing'})
    codes = [r['emp_code'] for r in missing.rows]
    assert 'E001' not in codes and 'E002' in codes and len(codes) == len(set(codes))
    ram = next(r for r in missing.rows if r['emp_code'] == 'E002')
    assert ram['nominee'] is None and ram.get('province') is None
    everyone = people_report(p['hr'], 'nominees', {'nominee': 'all'})
    assert {r['emp_code'] for r in everyone.rows} >= {'E001', 'E002'}


def test_family_columns_in_the_builder(p):
    ppl.save_section(p['hr'], p['sita'], 'family', {'members': family(p)})
    r = service.run_adhoc(p['hr'], {'dataset': 'employees', 'scope': 'everyone', 'asOf': D, 'columns': [
        'emp_code', 'father', 'mother', 'grandfather', 'spouse', 'children', 'children_ages', 'dependants', 'nominee_on_file']})
    rows = {x['emp_code']: x for x in r['rows']}
    sita, ram = rows['E001'], rows['E002']
    assert (sita['father'], sita['mother'], sita['grandfather'], sita['spouse']) == ('Hari Sharma', 'Gita Sharma', 'Grandpa', 'Ram Sharma')
    # Children: sons and daughters; their ages on the report date, oldest first.
    assert (sita['children'], sita['children_ages'], sita['dependants'], sita['nominee_on_file']) == (2, '11, 9', 2, True)
    assert (ram['children'], ram['children_ages'], ram['dependants'], ram['nominee_on_file']) == (0, None, 0, False)
    fam = service.run_adhoc(p['hr'], {'dataset': 'family', 'scope': 'everyone', 'asOf': D, 'columns': [
        'emp_code', 'member', 'member_age', 'member_nationality', 'insurance_eligible', 'member_phone', 'member_province',
        'member_district', 'member_local_body', 'member_ward', 'member_locality']})
    by = {x['member']: x for x in fam['rows']}
    # Age: whole years from the member's date of birth to the report date.
    assert by['Hari Sharma']['member_age'] == 66 and by['Asha']['member_age'] == 11 and by['Grandpa']['member_age'] is None
    assert by['Hari Sharma']['member_nationality'] == 'Nepali' and by['Gita Sharma']['insurance_eligible'] is True
    assert (by['Gita Sharma']['member_province'], by['Gita Sharma']['member_ward'], by['Gita Sharma']['member_locality']) == (
        'Gandaki', '8', 'Lakeside')
    # On her twelfth birthday Asha is 12.
    then = service.run_adhoc(p['hr'], {'dataset': 'family', 'scope': 'everyone', 'asOf': '2026-12-01',
                                       'columns': ['member', 'member_age'],
                                       'filters': [{'column': 'member', 'op': 'eq', 'value': 'Asha'}]})
    assert then['rows'][0]['member_age'] == 12
