"""
Identity documents with their scans and a professional licence register (docs/rigo-parity 01 CH-12; Rigo's Documents:
Citizenship, National ID, Driving licence, Passport, Other files and Professional licences).

* employee: each ID links to the employee document that holds its scan (citizenship, national ID, driving licence,
  passport), so number, dates and scan sit together; the driving licence's issue date and Rigo's eight vehicle
  categories; the passport's issue date and district.
* Document categories Rigo has: national ID, professional licence and the "Other file" types (SSF, Aadhar card, Indian
  PAN card, increment letter), for every company. The existing codes (citizenship, pan_card, photo, passport,
  driving_licence, other) are kept as they are.
* licence_type: the company's list of professional licences (Rigo's licence master). employee_licence: one licence of a
  person, with its number, issue date, validity and expiry; its scan is an employee document whose expiry date is the
  licence's, so the document expiry list and its reminders cover it.

Add-only and reversible.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

VEHICLES = "'scooter', 'motorbike', 'car', 'minibus', 'passenger_bus', 'medium_truck', 'heavy_truck', 'construction'"

FORWARD = rf"""
ALTER TABLE public.employee
    ADD COLUMN citizenship_doc_id uuid REFERENCES public.employee_document(id) ON DELETE SET NULL,
    ADD COLUMN national_id_doc_id uuid REFERENCES public.employee_document(id) ON DELETE SET NULL,
    ADD COLUMN licence_doc_id uuid REFERENCES public.employee_document(id) ON DELETE SET NULL,
    ADD COLUMN passport_doc_id uuid REFERENCES public.employee_document(id) ON DELETE SET NULL,
    ADD COLUMN licence_issued_on date,
    ADD COLUMN licence_categories text[] NOT NULL DEFAULT '{{}}'::text[]
        CHECK (licence_categories <@ ARRAY[{VEHICLES}]::text[]),
    ADD COLUMN passport_issued_on date,
    ADD COLUMN passport_issue_district text CHECK (length(passport_issue_district) <= 80);

INSERT INTO public.document_category (company_id, code, name, employee_can_upload, expiry_required, visible_to_employee,
                                      sort_order)
SELECT c.id, v.code, v.name, true, v.expiry, true, v.sort
  FROM public.company c
 CROSS JOIN (VALUES ('national_id', 'National ID', false, 20), ('professional_licence', 'Professional licence', true, 21),
                    ('ssf', 'SSF', false, 22), ('aadhar_card', 'Aadhar card', false, 23),
                    ('indian_pan_card', 'Indian PAN card', false, 24), ('increment_letter', 'Increment letter', false, 25))
       AS v(code, name, expiry, sort)
ON CONFLICT (company_id, code) DO NOTHING;

CREATE TABLE public.licence_type (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    active boolean NOT NULL DEFAULT true,
    created_at timestamp with time zone NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX licence_type_name_uq ON public.licence_type (company_id, lower(btrim(name)));

CREATE TABLE public.employee_licence (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    licence_type_id uuid NOT NULL REFERENCES public.licence_type(id),
    number text NOT NULL CHECK (length(btrim(number)) BETWEEN 1 AND 60),
    issued_on date NOT NULL,
    valid_for smallint CHECK (valid_for BETWEEN 1 AND 100),
    valid_unit text CHECK (valid_unit IN ('year', 'month')),
    expires_on date,
    document_id uuid REFERENCES public.employee_document(id) ON DELETE SET NULL,
    note text CHECK (length(note) <= 500),
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone NOT NULL DEFAULT now(),
    deleted_at timestamp with time zone,
    CONSTRAINT employee_licence_dates CHECK (expires_on IS NULL OR expires_on >= issued_on)
);
CREATE INDEX employee_licence_company_idx ON public.employee_licence (company_id, expires_on) WHERE deleted_at IS NULL;
CREATE INDEX employee_licence_employee_idx ON public.employee_licence (employee_id) WHERE deleted_at IS NULL;
"""

REVERSE = r"""
DROP TABLE public.employee_licence;
DROP TABLE public.licence_type;
DELETE FROM public.document_category d
 WHERE d.code IN ('national_id', 'professional_licence', 'ssf', 'aadhar_card', 'indian_pan_card', 'increment_letter')
   AND NOT EXISTS (SELECT 1 FROM public.employee_document e WHERE e.category_id = d.id);
ALTER TABLE public.employee DROP COLUMN citizenship_doc_id, DROP COLUMN national_id_doc_id, DROP COLUMN licence_doc_id,
    DROP COLUMN passport_doc_id, DROP COLUMN licence_issued_on, DROP COLUMN licence_categories,
    DROP COLUMN passport_issued_on, DROP COLUMN passport_issue_district;
"""


def _doc_fk(name):
    return migrations.AddField('employee', name, models.ForeignKey(
        blank=True, null=True, on_delete=models.SET_NULL, related_name='+', to='empora.employeedocument'))


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0088_background_records'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                _doc_fk('citizenship_doc'), _doc_fk('national_id_doc'), _doc_fk('licence_doc'), _doc_fk('passport_doc'),
                migrations.AddField('employee', 'licence_issued_on', models.DateField(blank=True, null=True)),
                migrations.AddField('employee', 'licence_categories', ArrayField(models.TextField(), db_default=[])),
                migrations.AddField('employee', 'passport_issued_on', models.DateField(blank=True, null=True)),
                migrations.AddField('employee', 'passport_issue_district', models.TextField(blank=True, null=True)),
                migrations.CreateModel(
                    name='LicenceType',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('name', models.TextField()),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='licence_types',
                                                      to='empora.company')),
                    ],
                    options={'db_table': 'licence_type'},
                ),
                migrations.CreateModel(
                    name='EmployeeLicence',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('number', models.TextField()),
                        ('issued_on', models.DateField()),
                        ('valid_for', models.SmallIntegerField(blank=True, null=True)),
                        ('valid_unit', models.TextField(blank=True, null=True)),
                        ('expires_on', models.DateField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('deleted_at', models.DateTimeField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='employee_licences',
                                                      to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='employee_licences',
                                                       to='empora.employee')),
                        ('licence_type', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='employee_licences',
                                                           to='empora.licencetype')),
                        ('document', models.ForeignKey(blank=True, null=True, on_delete=models.SET_NULL,
                                                       related_name='employee_licences', to='empora.employeedocument')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=models.DO_NOTHING, related_name='employee_licences_created',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'employee_licence'},
                ),
            ],
        ),
    ]
