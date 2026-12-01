"""
Events and reasons catalogue (AD-13): the catalogue is created on first use, reasons load from a CSV, an event offers only
its own reasons, a disabled reason stays on past events, and an event set to not shown leaves the employee's timeline.
"""
from datetime import date

from empora.db.models import CareerEventReason, CareerEventType
from tests.support.sql import execute

from .conftest import Api

CSV = 'Event,Event Reason\nPromotion,Annual promotion\nPromotion,Merit\nTransfer,Branch request\nNo such event,Whatever\n'


def test_the_catalogue_is_created_on_first_use_and_a_migration_writes_nothing(world):
    assert not CareerEventType.objects.filter(company_id=world.company.id).exists()
    body = Api(world.hr).get('/people/event-types').json()
    kinds = {t['kind']: t for t in body['types']}
    assert kinds['promotion']['category'] == 'position' and kinds['promotion']['showInHistory'] is True
    assert kinds['hire']['categoryLabel'] == 'Hire'
    # Calling it again adds nothing.
    n = CareerEventType.objects.filter(company_id=world.company.id).count()
    Api(world.hr).get('/people/event-types')
    assert CareerEventType.objects.filter(company_id=world.company.id).count() == n
    assert Api(world.sita).get('/people/event-types').status_code == 403


def test_reasons_load_from_a_csv_and_a_dry_run_changes_nothing(world):
    hr = Api(world.hr)
    r = hr.post('/people/event-reasons/import', {'csv': CSV, 'dryRun': True}).json()
    assert r['added'] == 3 and len(r['errors']) == 1 and r['applied'] is False
    assert CareerEventReason.objects.count() == 0
    # With an unknown event in the file nothing is saved.
    assert hr.post('/people/event-reasons/import', {'csv': CSV}).json()['applied'] is False
    ok = hr.post('/people/event-reasons/import', {'csv': CSV.rsplit('No such', 1)[0]}).json()
    assert ok['added'] == 3 and ok['applied'] is True
    again = hr.post('/people/event-reasons/import', {'csv': CSV.rsplit('No such', 1)[0]}).json()
    assert again['added'] == 0 and again['skipped'] == 3


def test_a_promotion_offers_only_promotion_reasons_and_the_timeline_shows_the_reason(world):
    hr = Api(world.hr)
    hr.post('/people/event-reasons/import', {'csv': CSV.rsplit('No such', 1)[0]})
    promo = hr.get('/people/event-reasons', kind='promotion').json()['reasons']
    assert sorted(r['text'] for r in promo) == ['Annual promotion', 'Merit']
    merit = next(r for r in promo if r['text'] == 'Merit')
    transfer = hr.get('/people/event-reasons', kind='transfer').json()['reasons'][0]
    # A reason of another event is refused.
    bad = hr.post(f'/people/{world.sita_id}/career', {'kind': 'promotion', 'effectiveDate': date.today().isoformat(),
                                                      'details': {'grade': 'B', 'reasonId': transfer['id']}})
    assert bad.status_code == 400
    ok = hr.post(f'/people/{world.sita_id}/career', {'kind': 'promotion', 'effectiveDate': date.today().isoformat(),
                                                     'details': {'grade': 'B', 'reasonId': merit['id']}})
    assert ok.status_code in (200, 201), ok.json()
    # Disabling the reason leaves the past event as it was, and it is no longer offered.
    assert hr.patch(f"/people/event-reasons/{merit['id']}", {'active': False}).status_code == 200
    assert [r['text'] for r in hr.get('/people/event-reasons', kind='promotion').json()['reasons']] == ['Annual promotion']
    assert hr.post(f'/people/{world.sita_id}/career', {'kind': 'promotion', 'effectiveDate': date.today().isoformat(),
                                                       'details': {'grade': 'C', 'reasonId': merit['id']}}).status_code == 400
    events = hr.get(f'/people/{world.sita_id}/career').json()
    assert any((e.get('reason') or e.get('details', {}).get('reason')) == 'Merit' for e in events['events'] if 'events' in events) \
        or 'Merit' in str(events)


def test_an_event_set_to_not_shown_leaves_the_employees_timeline_but_not_hr(world):
    hr = Api(world.hr)
    hr.get('/people/event-types')
    execute("UPDATE career_event_type SET show_in_history = false WHERE company_id = %s AND kind = 'confirmation'", [world.company.id])
    r = hr.post(f'/people/{world.sita_id}/career', {'kind': 'confirmation', 'effectiveDate': '2024-06-01', 'details': {}})
    assert r.status_code in (200, 201), r.json()
    mine = str(Api(world.sita).get(f'/people/{world.sita_id}/career').json())
    theirs = str(hr.get(f'/people/{world.sita_id}/career').json())
    assert 'confirmation' not in mine.lower().replace('confirmed', '') and 'Confirmed' not in mine
    assert 'Confirmed' in theirs or 'confirmation' in theirs


def test_the_event_type_can_be_renamed_and_switched(world):
    hr = Api(world.hr)
    r = hr.put('/people/event-types/promotion', {'label': 'Promoted', 'showInHistory': False})
    assert r.status_code == 200, r.json()
    t = next(x for x in hr.get('/people/event-types').json()['types'] if x['kind'] == 'promotion')
    assert t['label'] == 'Promoted' and t['showInHistory'] is False
    assert hr.put('/people/event-types/nonsense', {'label': 'x'}).status_code == 404
