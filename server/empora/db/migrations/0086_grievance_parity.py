"""
Grievances as Rigo has them (docs/rigo-parity 02 EV-13).

* grievance.anonymous: the reporter is not disclosed. The employee link is empty; the filing account stays, for the
  reporter's own view and notifications only.
* grievance.incident_date and repeated ("Incident repeated?").
* grievance_category: each company's list of grievance types (code, English and Nepali labels, active, order). The
  migration seeds no company: the list starts with Rigo's 11 the first time a company needs it
  (relations.services.grievance_categories, audited), and a code its cases already use ('policy') is added inactive.
  'management' becomes 'management_behaviour'. grievance.category is a code of that list (checked by the application),
  no longer a fixed list.
* grievance_note.action_date (the action log's date) and edited_at.
* grievance_committee_member.active and archived_at: an archived member keeps the history and gets no new cases.

Add-only and reversible (the reverse maps the new codes back to 'other').
"""
from django.db import migrations, models

FORWARD = rf"""
CREATE TABLE public.grievance_category (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    code text NOT NULL CHECK (code ~ '^[a-z][a-z0-9_]{{1,39}}$'),
    name_en text NOT NULL CHECK (length(name_en) BETWEEN 1 AND 80),
    name_ne text CHECK (length(name_ne) <= 80),
    active boolean NOT NULL DEFAULT true,
    sort_order smallint NOT NULL DEFAULT 0,
    created_at timestamp with time zone NOT NULL DEFAULT now(),
    UNIQUE (company_id, code)
);
ALTER TABLE public.grievance DROP CONSTRAINT grievance_category_check;
ALTER TABLE public.grievance ADD CONSTRAINT grievance_category_check CHECK (category ~ '^[a-z][a-z0-9_]{{1,39}}$');
UPDATE public.grievance SET category = 'management_behaviour' WHERE category = 'management';
ALTER TABLE public.grievance
    ALTER COLUMN employee_id DROP NOT NULL,
    ADD COLUMN anonymous boolean NOT NULL DEFAULT false,
    ADD COLUMN incident_date date,
    ADD COLUMN repeated boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT grievance_anonymous_check CHECK (anonymous OR employee_id IS NOT NULL);

ALTER TABLE public.grievance_note
    ADD COLUMN action_date date,
    ADD COLUMN edited_at timestamp with time zone;

ALTER TABLE public.grievance_committee_member
    ADD COLUMN active boolean NOT NULL DEFAULT true,
    ADD COLUMN archived_at timestamp with time zone;
"""

REVERSE = r"""
ALTER TABLE public.grievance_committee_member DROP COLUMN archived_at, DROP COLUMN active;
ALTER TABLE public.grievance_note DROP COLUMN edited_at, DROP COLUMN action_date;
DELETE FROM public.grievance_note WHERE grievance_id IN (SELECT id FROM public.grievance WHERE anonymous);
DELETE FROM public.grievance_file WHERE grievance_id IN (SELECT id FROM public.grievance WHERE anonymous);
DELETE FROM public.grievance WHERE anonymous;
ALTER TABLE public.grievance
    DROP CONSTRAINT grievance_anonymous_check,
    DROP COLUMN repeated,
    DROP COLUMN incident_date,
    DROP COLUMN anonymous,
    ALTER COLUMN employee_id SET NOT NULL;
UPDATE public.grievance SET category = 'management' WHERE category = 'management_behaviour';
UPDATE public.grievance SET category = 'other'
 WHERE category NOT IN ('harassment', 'discrimination', 'safety', 'pay_benefits', 'management', 'policy', 'other');
ALTER TABLE public.grievance DROP CONSTRAINT grievance_category_check;
ALTER TABLE public.grievance ADD CONSTRAINT grievance_category_check CHECK (category IN ('harassment', 'discrimination',
    'safety', 'pay_benefits', 'management', 'policy', 'other'));
DROP TABLE public.grievance_category;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0085_notices'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='GrievanceCategory',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name_en', models.TextField()),
                        ('name_ne', models.TextField(blank=True, null=True)),
                        ('active', models.BooleanField(db_default=True)),
                        ('sort_order', models.SmallIntegerField(db_default=0)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='grievance_categories',
                                                      to='empora.company')),
                    ],
                    options={'db_table': 'grievance_category', 'unique_together': {('company', 'code')}},
                ),
                migrations.AlterField('grievance', 'category', models.TextField()),
                migrations.AlterField('grievance', 'employee', models.ForeignKey(
                    'empora.employee', models.DO_NOTHING, related_name='grievances', blank=True, null=True)),
                migrations.AddField('grievance', 'anonymous', models.BooleanField(db_default=False)),
                migrations.AddField('grievance', 'incident_date', models.DateField(blank=True, null=True)),
                migrations.AddField('grievance', 'repeated', models.BooleanField(db_default=False)),
                migrations.AddField('grievancenote', 'action_date', models.DateField(blank=True, null=True)),
                migrations.AddField('grievancenote', 'edited_at', models.DateTimeField(blank=True, null=True)),
                migrations.AddField('grievancecommitteemember', 'active', models.BooleanField(db_default=True)),
                migrations.AddField('grievancecommitteemember', 'archived_at', models.DateTimeField(blank=True, null=True)),
            ],
        ),
    ]
