"""
The IRD e-TDS type codes (docs/rigo-parity/09-payroll-reports.md PR-1): the Tax Deposit Report's TDS Type column reads
the statutory rule tax.etds_codes ({tds: '20', sst: '33'}, the codes HKU files with today). On an install that already
has rule versions this adds it PENDING; a migration never approves a rule version. Until a platform administrator
approves it (Payroll setup > Tax & SSF rules, or `manage.py statutory_rules approve`), the report uses the same codes
and says they are the built-in ones.

A fresh install has no rule versions when this runs; its seeds (empora/payroll/seeds.py) ship the same value approved.
The value is copied here on purpose, so that later edits of the seeds do not change what this migration did.

Reversible: going back deletes the proposal while it is still pending.
"""
from datetime import date

from django.db import migrations

PROPOSED = 'Proposed by the upgrade (migration 0121; docs/rigo-parity/09-payroll-reports.md PR-1), pending a platform administrator\'s approval. '
KEY = 'tax.etds_codes'
FROM = date(2017, 9, 4)
VALUE = {'tds': '20', 'sst': '33'}
SOURCE = 'IRD e-TDS: the TDS Type codes for salary (20, income tax; 33, social security tax), as HKU files them today'
NOTE = 'The TDS Type column of the e-TDS upload. Check the codes against the IRD taxpayer portal before approving.'


def forward(apps, schema_editor):
    # The audit row goes through the audit helper (hj_audit_append, with the keyed MAC; docs/security/AUDIT_CHAIN.md),
    # never a direct insert, which the chain verifier would report as unsigned.
    from empora.core.audit import audit
    RuleVersion = apps.get_model('empora', 'RuleVersion')
    versions = RuleVersion.objects.filter(jurisdiction='NP')
    if not versions.exists() or versions.filter(rule_key=KEY).exists():
        return  # a fresh install (the seeds ship it approved), or already there
    r = RuleVersion.objects.create(rule_key=KEY, jurisdiction='NP', valid_from_ad=FROM, valid_from_bs='2074-05-19', value=VALUE,
                                   source_url=SOURCE, note=PROPOSED + NOTE)
    audit('create', 'rule_version', actor_id=None, row_id=str(r.pk),
          after={'source': 'migration 0121', 'ruleKey': KEY, 'validFromAd': FROM.isoformat(), 'status': 'pending',
                 'why': 'e-TDS type codes for the Tax Deposit Report (PR-1)'},
          using=schema_editor.connection.alias)


def backward(apps, schema_editor):
    RuleVersion = apps.get_model('empora', 'RuleVersion')
    RuleVersion.objects.filter(rule_key=KEY, valid_from_ad=FROM, approved_at__isnull=True, created_by__isnull=True,
                               note__startswith=PROPOSED).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0120_bank_file_encrypted'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
