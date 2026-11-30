"""RP-6: report CSVs write each date in BS and in AD (as RigoHR shows them), yes/no as words, and rows about people carry
the employee (hidden) so the table can open the record."""
import csv
import io
import random
from datetime import date, datetime, timezone

from empora.reports import service
from empora.reports.csv import Table, attendance_csv, cols, table_response
from empora.reports.people import people_report
from engines.bs_calendar import all_supported_days, bs_to_ad, format_bs, parse_bs
from tests.reports.test_reports import p  # noqa: F401 - the fixture


def read(resp) -> list[dict]:
    return list(csv.DictReader(io.StringIO(resp.content.decode('utf-8-sig'))))


def test_every_date_column_is_written_in_bs_and_in_ad_for_the_same_day():
    days = random.Random(2083).sample(list(all_supported_days()), 100)
    table = Table(cols(('emp_code', 'Emp code'), ('day', 'Day', 'date'), ('ok', 'Confirmed', 'bool')),
                  [{'emp_code': f'E{i}', 'day': date.fromisoformat(ad) if i % 2 else ad, 'ok': i % 3 == 0,
                    'employee_id': 'hidden'} for i, (_, ad) in enumerate(days)], 'days')
    rows = read(table_response(table))
    assert list(rows[0]) == ['Emp code', 'Day (BS)', 'Day (AD)', 'Confirmed']
    for i, (bs, ad) in enumerate(days):
        assert (rows[i]['Day (BS)'], rows[i]['Day (AD)']) == (format_bs(bs), ad)
        assert bs_to_ad(parse_bs(rows[i]['Day (BS)'])) == ad
        assert rows[i]['Confirmed'] == ('Yes' if i % 3 == 0 else 'No')
    # An instant is written as its day in Nepal; an empty date leaves both cells empty.
    late = Table(cols(('at', 'At', 'date')), [{'at': datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)}, {'at': None}])
    assert [(r['At (BS)'], r['At (AD)']) for r in read(table_response(late))] == [('2083-08-14', '2026-11-30'), ('', '')]


def test_the_daily_attendance_csv_has_the_bs_day_next_to_the_ad_day(p):
    rows = read(attendance_csv(service.attendance_report(p['hr'], 'daily', {'date': '2026-08-17'})))
    assert list(rows[0])[:3] == ['Date (BS)', 'Date (AD)', 'Emp code']
    assert {(r['Date (BS)'], r['Date (AD)']) for r in rows} == {('2083-05-01', '2026-08-17')}
    # The JSON on screen is unchanged: no date column on a one-day report.
    assert 'local_date' not in [c['key'] for c in service.attendance_report(p['hr'], 'daily', {'date': '2026-08-17'}).to_dict()['columns']]


def test_rows_about_people_carry_the_employee_to_open_the_record(p):
    sita = str(p['sita'])
    for name, q in (('education', {}), ('nominees', {}), ('emergency-contacts', {}), ('addresses', {}),
                    ('joiners-leavers', {'from': '2024-04-01', 'to': '2024-04-30'}), ('record-completeness', {}),
                    ('birthdays-anniversaries', {'from': '2026-10-15', 'days': '10'})):
        rows = people_report(p['hr'], name, q).rows
        assert rows and all(r['employee_id'] for r in rows), name
        assert sita in {r['employee_id'] for r in rows}, name
    built = service.run_adhoc(p['hr'], {'dataset': 'education', 'columns': ['emp_code', 'institution']})
    assert built['rows'][0]['employee_id'] == sita
