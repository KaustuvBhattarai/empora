"""
The official BS 2083 holiday list (B10): every date and scope as audit 07 section 5 records it from the Nepal Rajpatra
(Part 5, Vol 75 No 67) and the later MoHA notices. No database: these pin the data itself.
"""
from __future__ import annotations

from datetime import date

import pytest

from engines.bs_calendar import BsDate, ad_to_bs, bs_to_ad
from hajiri.shifts.holiday_catalog import (
    CATALOG, HOLIDAYS_2083, KATHMANDU_VALLEY, NOTICE_KARTIK_30, RAJPATRA_2083, awaiting_notice, catalog_for, dated,
)

BY_KEY = {e.key: e for e in HOLIDAYS_2083}


def test_every_fixed_date_is_the_engines_conversion_of_its_bs_date():
    for e in dated(HOLIDAYS_2083):
        assert bs_to_ad(BsDate(2083, *e.bs)) == e.ad, e.key
        assert ad_to_bs(date.fromisoformat(e.ad)).year == 2083, e.key


def test_keys_and_date_name_pairs_are_unique():
    assert len(BY_KEY) == len(HOLIDAYS_2083)
    pairs = [(e.ad, e.name_en) for e in dated(HOLIDAYS_2083)]
    assert len(set(pairs)) == len(pairs)


def test_days_on_the_day_wait_for_a_notice_and_are_never_given_a_date():
    waiting = {e.key for e in awaiting_notice(HOLIDAYS_2083)}
    assert waiting == {'eid_ul_fitr', 'guru_nanak_jayanti', 'siruwa_pawani', 'bhoto_jatra'}
    assert all(BY_KEY[k].ad is None for k in waiting)
    assert len(dated(HOLIDAYS_2083)) == 48


def test_the_07_corrections():
    # Missing national days (07 section 5 rows 22, 31, 38).
    kartik_30 = BY_KEY['day_after_chhath']
    assert (kartik_30.bs, kartik_30.ad, kartik_30.optional, kartik_30.notice) == ((7, 30), '2026-11-16', False, NOTICE_KARTIK_30)
    assert (BY_KEY['martyrs_day'].ad, BY_KEY['martyrs_day'].optional) == ('2027-01-30', False)
    assert BY_KEY['eid_ul_fitr'].tentative and not BY_KEY['eid_ul_fitr'].optional
    # National days that earlier lists imported as optional (rows 3, 25, 27, 32, 37).
    for key in ('bakar_eid', 'udhauli', 'tamu_lhosar', 'sonam_lhosar', 'gyalpo_lhosar'):
        assert BY_KEY[key].optional is False and BY_KEY[key].gender == 'all', key


def test_days_for_some_employees_are_never_for_everyone():
    # One community or faith: optional, so only employees who elect them get the day; religion is never stored.
    for key in ('mohammad_jayanti', 'falgunanda_jayanti', 'guru_nanak_jayanti', 'gai_jatra_community', 'gaura_parva',
                'dura_mhaipru_nakuma', 'basanta_panchami', 'jitiya'):
        assert BY_KEY[key].optional, key
    assert BY_KEY['jitiya'].gender == 'female' and BY_KEY['teej'].gender == 'female'
    assert BY_KEY['womens_day'].gender == 'female' and BY_KEY['womens_day'].observances == ('womens_day',)
    assert BY_KEY['disability_day'].disability_only
    for key in ('indra_jatra', 'ghode_jatra', 'gai_jatra_valley', 'bhoto_jatra'):
        assert BY_KEY[key].districts == KATHMANDU_VALLEY, key
    assert 'may_day' in BY_KEY['buddha_jayanti_may_day'].observances


def test_every_entry_cites_the_rajpatra_or_a_moha_notice():
    for e in HOLIDAYS_2083:
        ref = e.source_ref()
        assert RAJPATRA_2083 in ref, e.key
        assert e.source_url().startswith('https://www.moha.gov.np/'), e.key
        assert e.source() == ('moha_notice' if e.notice else 'rajpatra')
    assert BY_KEY['day_after_chhath'].source_date_ad() == '2026-11-13'      # notice 2083/07/27
    assert BY_KEY['new_year'].source_date_ad() == '2026-03-02'              # Rajpatra 2082-11-18


@pytest.mark.parametrize('year', [2082, 2084, 2085])
def test_only_years_read_from_a_government_publication_have_a_list(year):
    assert catalog_for(year) is None
    assert sorted(CATALOG) == [2083]
