"""Configuration summary (AD-9): nine sections, read-only, for HR; a CSV download; defaults shown for a setting never saved."""
from .conftest import Api


def test_the_summary_has_its_sections_and_shows_the_channels(world):
    hr = Api(world.hr)
    hr.put('/settings/attendance.policy', {'webClockIn': False, 'mobileClockIn': True})
    r = hr.get('/settings/summary')
    assert r.status_code == 200, r.json()
    sections = {s['key']: s for s in r.json()['sections']}
    assert list(sections) == ['dateSystem', 'leave', 'attendance', 'pay', 'retirement', 'overtime', 'portal', 'directory', 'controls']
    att = {row['label']: row['value'] for row in sections['attendance']['rows']}
    assert att['Web check-in'] == 'Off' and att['Mobile check-in'] == 'On'
    pay = {row['label']: row['value'] for row in sections['pay']['rows']}
    assert pay['Rounding'] == 'Whole rupees'     # never saved: the app's default
    directory = {row['label']: row['value'] for row in sections['directory']['rows']}
    assert directory['Visibility'] == 'Everyone'


def test_the_summary_is_for_hr_and_downloads_as_csv(world):
    assert Api(world.sita).get('/settings/summary').status_code == 403
    r = Api(world.hr).get('/settings/summary', format='csv')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    text = r.content.decode('utf-8-sig')
    assert text.splitlines()[0] == 'Section,Setting,Value' and 'Web check-in' in text
