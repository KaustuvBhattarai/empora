"""
SEC-C-07 (WP6 part 1): how each biometric consent was given. A consent the employee confirms in Empora, with the
current notice shown, is 'self'; one HR records from a signed paper form is 'paper' and carries the scan (form_file).
Records from before this release keep what they hold and are marked 'legacy': HR recorded them with the notice version
the page sent and no form. Nothing else is changed, so no audit entry is written.
"""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0036_survey_participation'),
    ]

    operations = [
        migrations.AddField(
            model_name='consentrecord',
            name='method',
            field=models.TextField(choices=[('self', 'Confirmed by the employee'), ('paper', 'Signed paper form'),
                                            ('legacy', 'Recorded by HR before forms were required')],
                                   db_default='legacy'),
        ),
        migrations.AddField(
            model_name='consentrecord',
            name='form_file',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                    related_name='consent_records', to='empora.storedfile'),
        ),
    ]
