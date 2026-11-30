"""
Personal information as Rigo keeps it (docs/rigo-parity 01 CH-10).

* employee.civil_status: the person's marital status in Rigo's five words (single, married, divorced, widow, widower).
  marital_status stays the tax status (single or couple) that payroll reads; a married person usually files as a
  couple, a divorced or widowed person as single unless HR sets couple. Filled from the tax status (couple → married,
  single → single); re-running the Basic information import brings Rigo's own word.
* Address and contact: same_address (current address is the permanent one), address_type (own, family, rent),
  geo_location ("lat,long"), correspondence_address (permanent or current). The addresses themselves stay JSON and
  gain a country and a second locality line.
* Health, kept for HR only: height (feet-inch, "5-10"), weight_kg, birthmark, health_status (normal, health_issue,
  critical), health_condition, ongoing_treatment, disability_note (disability already exists).
* ethnicity: optional, HR only. Religion is not stored.
* employee_family: nationality, citizenship and national ID numbers (encrypted like the employee's own), insurance
  eligibility, a note, and the nominee's address (JSON, as the employee's addresses).
* import_job takes the 'address' kind (Employee address: Rigo's Address Report columns).

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee
    ADD COLUMN civil_status text,
    ADD COLUMN same_address boolean DEFAULT false NOT NULL,
    ADD COLUMN address_type text,
    ADD COLUMN geo_location text,
    ADD COLUMN correspondence_address text,
    ADD COLUMN height text,
    ADD COLUMN weight_kg numeric(5,1),
    ADD COLUMN birthmark text,
    ADD COLUMN health_status text,
    ADD COLUMN health_condition text,
    ADD COLUMN ongoing_treatment text,
    ADD COLUMN disability_note text,
    ADD COLUMN ethnicity text,
    ADD CONSTRAINT employee_civil_status_check
        CHECK (civil_status = ANY (ARRAY['single'::text, 'married'::text, 'divorced'::text, 'widow'::text, 'widower'::text])),
    ADD CONSTRAINT employee_address_type_check CHECK (address_type = ANY (ARRAY['own'::text, 'family'::text, 'rent'::text])),
    ADD CONSTRAINT employee_geo_location_check CHECK (length(geo_location) <= 60),
    ADD CONSTRAINT employee_correspondence_address_check
        CHECK (correspondence_address = ANY (ARRAY['permanent'::text, 'current'::text])),
    ADD CONSTRAINT employee_height_check CHECK (length(height) <= 10),
    ADD CONSTRAINT employee_weight_kg_check CHECK (weight_kg > 0 AND weight_kg < 400),
    ADD CONSTRAINT employee_birthmark_check CHECK (length(birthmark) <= 120),
    ADD CONSTRAINT employee_health_status_check
        CHECK (health_status = ANY (ARRAY['normal'::text, 'health_issue'::text, 'critical'::text])),
    ADD CONSTRAINT employee_health_condition_check CHECK (length(health_condition) <= 240),
    ADD CONSTRAINT employee_ongoing_treatment_check CHECK (length(ongoing_treatment) <= 240),
    ADD CONSTRAINT employee_disability_note_check CHECK (length(disability_note) <= 240),
    ADD CONSTRAINT employee_ethnicity_check CHECK (length(ethnicity) <= 60);

UPDATE public.employee SET civil_status = CASE marital_status WHEN 'couple' THEN 'married' ELSE 'single' END
 WHERE marital_status IS NOT NULL;

-- nationality, insurance_eligible and nominee_address may already be there (migration 0075 adds the same columns), so
-- these adds and the nationality check apply in either order.
ALTER TABLE public.employee_family
    ADD COLUMN IF NOT EXISTS nationality text,
    ADD COLUMN citizenship_no_enc bytea,
    ADD COLUMN national_id_enc bytea,
    ADD COLUMN IF NOT EXISTS insurance_eligible boolean DEFAULT false NOT NULL,
    ADD COLUMN note text,
    ADD COLUMN IF NOT EXISTS nominee_address jsonb,
    ADD CONSTRAINT employee_family_note_check CHECK (length(note) <= 240);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'employee_family_nationality_check' AND conrelid = 'public.employee_family'::regclass) THEN
    ALTER TABLE public.employee_family
        ADD CONSTRAINT employee_family_nationality_check CHECK (length(nationality) <= 60);
  END IF;
END $$;

ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text,
    'level'::text, 'address'::text])));
"""

REVERSE = r"""
ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text,
    'level'::text])));
ALTER TABLE public.employee_family
    DROP COLUMN nationality, DROP COLUMN citizenship_no_enc, DROP COLUMN national_id_enc, DROP COLUMN insurance_eligible,
    DROP COLUMN note, DROP COLUMN nominee_address;
ALTER TABLE public.employee
    DROP COLUMN civil_status, DROP COLUMN same_address, DROP COLUMN address_type, DROP COLUMN geo_location,
    DROP COLUMN correspondence_address, DROP COLUMN height, DROP COLUMN weight_kg, DROP COLUMN birthmark,
    DROP COLUMN health_status, DROP COLUMN health_condition, DROP COLUMN ongoing_treatment, DROP COLUMN disability_note,
    DROP COLUMN ethnicity;
"""

CIVIL = [('single', 'Single'), ('married', 'Married'), ('divorced', 'Divorced'), ('widow', 'Widow'), ('widower', 'Widower')]
ADDRESS_TYPE = [('own', 'I own the house'), ('family', 'My family owns the house'), ('rent', 'The house is on rent')]
CORRESPONDENCE = [('permanent', 'Permanent address'), ('current', 'Current address')]
HEALTH = [('normal', 'Normal'), ('health_issue', 'Health issue'), ('critical', 'Critical')]
KIND_CHOICES = [('basic', 'Employee basic info'), ('accounts', 'Employee account & codes'), ('selective', 'Selective data import'),
                ('pay', 'Pay information'), ('transfer_history', 'Transfer history'), ('status_history', 'Status change history'),
                ('level_history', 'Level change history'), ('grade_history', 'Employee grade change'),
                ('pay_history', 'Pay change history'), ('family', 'Employee family'), ('branch', 'Branch'),
                ('department', 'Department'), ('job_title', 'Job title'), ('level', 'Level'), ('address', 'Employee address')]


def text(**kw):
    return models.TextField(blank=True, null=True, **kw)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0082_level_unit_location_lists'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('employee', 'civil_status', text(choices=CIVIL)),
                migrations.AddField('employee', 'same_address', models.BooleanField(db_default=False)),
                migrations.AddField('employee', 'address_type', text(choices=ADDRESS_TYPE)),
                migrations.AddField('employee', 'geo_location', text()),
                migrations.AddField('employee', 'correspondence_address', text(choices=CORRESPONDENCE)),
                migrations.AddField('employee', 'height', text()),
                migrations.AddField('employee', 'weight_kg', models.DecimalField(max_digits=5, decimal_places=1, blank=True, null=True)),
                migrations.AddField('employee', 'birthmark', text()),
                migrations.AddField('employee', 'health_status', text(choices=HEALTH)),
                migrations.AddField('employee', 'health_condition', text()),
                migrations.AddField('employee', 'ongoing_treatment', text()),
                migrations.AddField('employee', 'disability_note', text()),
                migrations.AddField('employee', 'ethnicity', text()),
                migrations.AddField('employeefamily', 'nationality', text()),
                migrations.AddField('employeefamily', 'citizenship_no_enc', models.BinaryField(blank=True, null=True)),
                migrations.AddField('employeefamily', 'national_id_enc', models.BinaryField(blank=True, null=True)),
                migrations.AddField('employeefamily', 'insurance_eligible', models.BooleanField(db_default=False)),
                migrations.AddField('employeefamily', 'note', text()),
                migrations.AddField('employeefamily', 'nominee_address', models.JSONField(blank=True, null=True)),
                migrations.AlterField(model_name='importjob', name='kind', field=models.TextField(choices=KIND_CHOICES)),
            ],
        ),
    ]
