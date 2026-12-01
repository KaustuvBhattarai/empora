"""The Events and History table of the employee record (docs/rigo-parity CH-6): Rigo's categories as tabs, and each
event's Before and After."""
from .test_api_people import TODAY, promote_and_transfer, setup


def test_categories_filter_the_history_and_a_transfer_shows_branch_department_and_manager(world):
    a, s = setup(world)
    w = world
    promote_and_transfer(a, s)
    rev = a['hr'].post(f'/people/{w.sita_id}/career', {'kind': 'salary_revision', 'effectiveDate': TODAY(),
                                                       'details': {'revisionPercent': 10}})
    assert rev.status_code == 201, rev.json()

    every = a['hr'].get(f'/people/{w.sita_id}/career').json()['events']
    by_kind = {e['kind']: e for e in every}
    assert {k: by_kind[k]['categoryLabel'] for k in ('promotion', 'transfer', 'salary_revision')} == {
        'promotion': 'Position change', 'transfer': 'Transfer', 'salary_revision': 'Pay change'}

    tr = by_kind['transfer']
    pairs = {c['label']: (c['before'], c['after']) for c in tr['changes']}
    assert list(pairs) == ['Branch', 'Department', 'Manager']
    assert pairs['Branch'][1] == 'Pokhara' and pairs['Branch'][0] not in (None, 'Pokhara')
    assert pairs['Department'][1] == 'Web'
    assert pairs['Manager'][0] == pairs['Manager'][1]          # unchanged, still shown for a transfer

    promo = {c['label']: (c['before'], c['after']) for c in by_kind['promotion']['changes']}
    assert promo['Designation'][1] == 'Software Engineer II'
    assert {c['label']: c['after'] for c in by_kind['salary_revision']['changes']} == {'Pay revision': '+10%'}

    for cat, kinds in (('transfer', {'transfer'}), ('position', {'promotion'}), ('pay', {'salary_revision'})):
        got = a['hr'].get(f'/people/{w.sita_id}/career', category=cat).json()['events']
        assert {e['kind'] for e in got} == kinds
    bad = a['hr'].get(f'/people/{w.sita_id}/career', category='gossip')
    assert bad.status_code == 400 and bad.json()['issues'][0]['path'] == 'category'

    # The manager never sees pay changes, even in their own tab.
    assert a['ram'].get(f'/people/{w.sita_id}/career', category='pay').json()['events'] == []


def test_a_temporary_event_has_its_end_date(world):
    a, s = setup(world)
    w = world
    r = a['hr'].post(f'/people/{w.sita_id}/career', {'kind': 'acting', 'effectiveDate': TODAY(),
                                                     'details': {'designationId': s['designation'], 'endDate': '2099-01-01'}})
    assert r.status_code == 201, r.json()
    ev = next(e for e in a['hr'].get(f'/people/{w.sita_id}/career').json()['events'] if e['kind'] == 'acting')
    assert ev['endDate'] == '2099-01-01' and ev['category'] is None and ev['categoryLabel'] == 'Other'


def test_the_history_row_carries_the_document_for_hr_only(world):
    from tests.people.conftest import PDF, upload
    a, s = setup(world)
    w = world
    file_id = upload(w.hr, 'career_event', PDF, 'order.pdf')
    r = a['hr'].post(f'/people/{w.sita_id}/career', {'kind': 'promotion', 'effectiveDate': TODAY(), 'fileId': file_id,
                                                     'details': {'designationId': s['designation']}})
    assert r.status_code == 201, r.json()
    ev = next(e for e in a['hr'].get(f'/people/{w.sita_id}/career').json()['events'] if e['kind'] == 'promotion')
    assert ev['file']['filename'] == 'order.pdf'
    # The person sees the event, not the HR document.
    mine = next(e for e in a['sita'].get(f'/people/{w.sita_id}/career').json()['events'] if e['kind'] == 'promotion')
    assert mine['file'] is None
