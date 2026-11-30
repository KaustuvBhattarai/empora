"""
Letter template editor parity (EV-18), RigoHR's HR Letter Templates: formatted text, the page and the event a template
is the letter of, and the inputs asked for when it is issued.

letter_template gains:
- body_format: 'text' (the plain format: paragraphs, "- " lists, **bold**) or 'html' (formatted, kept to an allowlist);
- page_size (A4, A5, Letter, Legal), orientation (portrait, landscape) and margins ({top, right, bottom, left} in mm);
- career_kind: the career event it is the letter of (RigoHR's Event Letters, one template per event; at most one
  active template per kind in a company);
- inputs: the custom inputs asked for when a letter is issued ([{key, label, type, required}], type one of letter_number,
  number, short_text, long_text, date, bs_date).
Existing templates keep the plain format on A4 portrait with the margins they printed with. Reversible.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.letter_template
    ADD COLUMN body_format text DEFAULT 'text'::text NOT NULL,
    ADD COLUMN page_size text DEFAULT 'A4'::text NOT NULL,
    ADD COLUMN orientation text DEFAULT 'portrait'::text NOT NULL,
    ADD COLUMN margins jsonb DEFAULT '{"top": 18, "right": 20, "bottom": 18, "left": 20}'::jsonb NOT NULL,
    ADD COLUMN career_kind text,
    ADD COLUMN inputs jsonb DEFAULT '[]'::jsonb NOT NULL,
    ADD CONSTRAINT letter_template_body_format_check CHECK ((body_format = ANY (ARRAY['text'::text, 'html'::text]))),
    ADD CONSTRAINT letter_template_page_size_check CHECK ((page_size = ANY (ARRAY['A4'::text, 'A5'::text, 'Letter'::text, 'Legal'::text]))),
    ADD CONSTRAINT letter_template_orientation_check CHECK ((orientation = ANY (ARRAY['portrait'::text, 'landscape'::text])));
CREATE UNIQUE INDEX letter_template_career_kind_once ON public.letter_template USING btree (company_id, career_kind)
    WHERE ((career_kind IS NOT NULL) AND active);
"""

REVERSE = """
DROP INDEX public.letter_template_career_kind_once;
ALTER TABLE public.letter_template
    DROP CONSTRAINT letter_template_orientation_check,
    DROP CONSTRAINT letter_template_page_size_check,
    DROP CONSTRAINT letter_template_body_format_check,
    DROP COLUMN inputs,
    DROP COLUMN career_kind,
    DROP COLUMN margins,
    DROP COLUMN orientation,
    DROP COLUMN page_size,
    DROP COLUMN body_format;
"""

MARGINS = {'top': 18, 'right': 20, 'bottom': 18, 'left': 20}


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0136_career_batch'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('lettertemplate', 'body_format', models.TextField(
                    choices=[('text', 'Plain text'), ('html', 'Formatted')], db_default='text')),
                migrations.AddField('lettertemplate', 'page_size', models.TextField(
                    choices=[('A4', 'A4'), ('A5', 'A5'), ('Letter', 'Letter'), ('Legal', 'Legal')], db_default='A4')),
                migrations.AddField('lettertemplate', 'orientation', models.TextField(
                    choices=[('portrait', 'Portrait'), ('landscape', 'Landscape')], db_default='portrait')),
                migrations.AddField('lettertemplate', 'margins', models.JSONField(db_default=MARGINS)),
                migrations.AddField('lettertemplate', 'career_kind', models.TextField(blank=True, null=True)),
                migrations.AddField('lettertemplate', 'inputs', models.JSONField(db_default=[])),
            ],
        ),
    ]
