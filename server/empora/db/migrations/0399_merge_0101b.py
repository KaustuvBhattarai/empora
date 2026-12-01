from django.db import migrations


class Migration(migrations.Migration):
    """Joins the round-3 migration chains (weekly off half days, event kinds on the placement)."""

    dependencies = [
        ('empora', '0300_weekly_off_half_days'),
        ('empora', '0310_event_kinds_on_placement'),
    ]

    operations = []
