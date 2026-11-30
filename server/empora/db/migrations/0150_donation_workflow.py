"""
Donations an employee sends (PP-20) go through the approvals engine (object type 'donation_entry'): the entry keeps
its approval's id. HR's own entries stay approved at once and have none. A new nullable column only.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.donation_entry ADD COLUMN workflow_instance_id uuid;
"""

REVERSE = r"""
ALTER TABLE public.donation_entry DROP COLUMN workflow_instance_id;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0100_certificate_group'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='donationentry', name='workflow_instance_id',
                                    field=models.UUIDField(blank=True, null=True)),
            ],
        ),
    ]
