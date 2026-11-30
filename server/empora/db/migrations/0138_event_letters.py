"""
The event letter queue (EV-17), RigoHR's Employee Event Letters and Letter Generation History.

- issued_letter.career_event_id: the career event a letter was issued for (an event letter); kept when the event is
  removed (SET NULL), so the letter log stays whole.
- career_event.letter_processed_at / letter_processed_by: when HR generated the event's letter or marked the event
  processed (RigoHR: Not processed, then Processed). Events applied before this change start as not processed.
Reversible.
"""
import django.db.models.deletion
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.issued_letter
    ADD COLUMN career_event_id uuid REFERENCES public.career_event(id) ON DELETE SET NULL;
CREATE INDEX issued_letter_career_event_idx ON public.issued_letter USING btree (career_event_id)
    WHERE (career_event_id IS NOT NULL);
ALTER TABLE public.career_event
    ADD COLUMN letter_processed_at timestamp with time zone,
    ADD COLUMN letter_processed_by uuid REFERENCES public.app_user(id);
"""

REVERSE = """
ALTER TABLE public.career_event
    DROP COLUMN letter_processed_by,
    DROP COLUMN letter_processed_at;
DROP INDEX public.issued_letter_career_event_idx;
ALTER TABLE public.issued_letter DROP COLUMN career_event_id;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0137_letter_template_layout'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('issuedletter', 'career_event', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='issued_letters',
                    to='empora.careerevent')),
                migrations.AddField('careerevent', 'letter_processed_at', models.DateTimeField(blank=True, null=True)),
                migrations.AddField('careerevent', 'letter_processed_by', models.ForeignKey(
                    blank=True, db_column='letter_processed_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='career_events_as_letter_processed_by', to='empora.appuser')),
            ],
        ),
    ]
