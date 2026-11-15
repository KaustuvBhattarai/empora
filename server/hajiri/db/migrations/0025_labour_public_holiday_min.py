"""
The Labour Act Sec 41 minimum of paid public holidays as a statutory rule version (audit 07 section 2.2 H1, section 6
items 3 and 6: "labour.public_holiday_min"), read by the Sec 41 check of holiday calendars (shifts/sec41.py).

Data only: one rule_version, NP, from 2017-09-04 (2074-05-19, the Labour Act's commencement, as the other Labour Act
versions), open-ended, approved as shipped with the release (approval_source 'seed'), unless a version of this rule
with that start date already exists. Value: 13 paid public holidays a year including May Day; women 14 including
International Women's Day (Labour Act 2074 Sec 41(1), audit 07 source P9). The value is frozen here; a platform
administrator changes it by adding a new version.

Nothing is computed from it except the warning of the Sec 41 check; no attendance, leave or payroll figure changes.
"""
from django.db import migrations

FORWARD = """
INSERT INTO public.rule_version (rule_key, jurisdiction, valid_from_ad, valid_to_ad, valid_from_bs, valid_to_bs, value,
                                 source_url, note, approved_at, approval_source, approval_note)
SELECT 'labour.public_holiday_min', 'NP', DATE '2017-09-04', NULL, '2074-05-19', NULL,
       '{"total": 13, "female": 14, "required": ["may_day"], "requiredFemale": ["womens_day"]}'::jsonb,
       'https://faolex.fao.org/docs/pdf/NEP225978.pdf',
       'Labour Act 2074 Sec 41(1), Law Commission English translation (audit 07 source P9; the Nepali text prevails): '
       '13 paid public holidays a year including May Day; women 14 including International Women''s Day. Sec 41(2): the '
       'days are set by the sector regulator or else by the employer.',
       now(), 'seed', 'Shipped with the release'
 WHERE NOT EXISTS (SELECT 1 FROM public.rule_version
                    WHERE rule_key = 'labour.public_holiday_min' AND jurisdiction = 'NP' AND valid_from_ad = DATE '2017-09-04')
"""

REVERSE = """
DELETE FROM public.rule_version
 WHERE rule_key = 'labour.public_holiday_min' AND jurisdiction = 'NP' AND valid_from_ad = DATE '2017-09-04'
   AND approval_source = 'seed'
"""


class Migration(migrations.Migration):

    dependencies = [
        ('hajiri', '0024_holiday_calendar_and_scope'),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
