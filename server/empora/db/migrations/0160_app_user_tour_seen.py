"""
The first-run tour of the web app: when the person finished or skipped it (app_user.tour_seen_at). Accounts that exist
when this runs are marked as having seen it, so only people who get an account from now on are shown the tour.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.app_user ADD COLUMN tour_seen_at timestamptz;
UPDATE public.app_user SET tour_seen_at = now();
"""

REVERSE = r"""
ALTER TABLE public.app_user DROP COLUMN tour_seen_at;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0048_employee_tax_mode'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='appuser', name='tour_seen_at',
                                    field=models.DateTimeField(blank=True, null=True)),
            ],
        ),
    ]
