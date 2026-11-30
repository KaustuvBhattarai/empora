"""
Education, training and other background records as Rigo keeps them (docs/rigo-parity 01 CH-11; Rigo's Education &
Training, ten forms).

* employee_education gains faculty, country, passed month (of the passed year, end_year), grade type (percent or GPA,
  the value stays in result), major subjects and a file.
* employee_experience gains place and country.
* employee_background holds the other records, one row each: skill (name, level, note), language (speaking and
  writing fluency, mother tongue), reference, seminar, publication, extra activity and award, with the fields of each
  kind in `details` and an optional file. employee.skills and employee.languages stay as the names (directory search,
  cards), written with the rows; today's names become rows.
* A past external training is a completed enrolment (source 'record') with its start, days, funded by, country and
  bond months.

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee_education
    ADD COLUMN faculty text CHECK (length(faculty) <= 120),
    ADD COLUMN country text CHECK (length(country) <= 80),
    ADD COLUMN passed_month smallint CHECK (passed_month BETWEEN 1 AND 12),
    ADD COLUMN grade_type text CHECK (grade_type IN ('percent', 'gpa')),
    ADD COLUMN major_subjects text CHECK (length(major_subjects) <= 500),
    ADD COLUMN file_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL;
ALTER TABLE public.employee_experience
    ADD COLUMN place text CHECK (length(place) <= 120),
    ADD COLUMN country text CHECK (length(country) <= 80);

CREATE TABLE public.employee_background (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    kind text NOT NULL CHECK (kind IN ('skill', 'language', 'reference', 'seminar', 'publication', 'activity', 'award')),
    details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object'),
    file_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL,
    sort smallint NOT NULL DEFAULT 0
);
CREATE INDEX employee_background_employee_idx ON public.employee_background (employee_id, kind, sort);

INSERT INTO public.employee_background (employee_id, kind, details, sort)
SELECT e.id, 'skill', jsonb_build_object('name', s.name), (s.n - 1)::smallint
  FROM public.employee e, unnest(e.skills) WITH ORDINALITY AS s(name, n)
 WHERE btrim(s.name) <> '';
INSERT INTO public.employee_background (employee_id, kind, details, sort)
SELECT e.id, 'language', jsonb_build_object('language', l.name), (l.n - 1)::smallint
  FROM public.employee e, unnest(e.languages) WITH ORDINALITY AS l(name, n)
 WHERE btrim(l.name) <> '';

ALTER TABLE public.lrn_enrollment DROP CONSTRAINT lrn_enrollment_source_check;
ALTER TABLE public.lrn_enrollment ADD CONSTRAINT lrn_enrollment_source_check
    CHECK (source IN ('self', 'assigned', 'review', 'mandatory', 'record'));
ALTER TABLE public.lrn_enrollment
    ADD COLUMN started_on date,
    ADD COLUMN days smallint CHECK (days BETWEEN 1 AND 3650),
    ADD COLUMN funded_by text CHECK (funded_by IN ('self', 'company', 'other')),
    ADD COLUMN country text CHECK (length(country) <= 80),
    ADD COLUMN bond_months smallint CHECK (bond_months BETWEEN 1 AND 240);

ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text,
    'level'::text, 'address'::text,
    'education'::text, 'trainings'::text, 'references'::text])));
"""

REVERSE = r"""
DELETE FROM public.import_row r USING public.import_job j
 WHERE r.job_id = j.id AND j.kind IN ('education', 'trainings', 'references');
DELETE FROM public.import_job WHERE kind IN ('education', 'trainings', 'references');
ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text,
    'level'::text, 'address'::text])));
ALTER TABLE public.lrn_enrollment DROP COLUMN started_on, DROP COLUMN days, DROP COLUMN funded_by, DROP COLUMN country,
    DROP COLUMN bond_months;
DELETE FROM public.lrn_enrollment WHERE source = 'record';
ALTER TABLE public.lrn_enrollment DROP CONSTRAINT lrn_enrollment_source_check;
ALTER TABLE public.lrn_enrollment ADD CONSTRAINT lrn_enrollment_source_check
    CHECK (source IN ('self', 'assigned', 'review', 'mandatory'));
DROP TABLE public.employee_background;
ALTER TABLE public.employee_experience DROP COLUMN place, DROP COLUMN country;
ALTER TABLE public.employee_education DROP COLUMN faculty, DROP COLUMN country, DROP COLUMN passed_month,
    DROP COLUMN grade_type, DROP COLUMN major_subjects, DROP COLUMN file_id;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0087_head_assignments'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('employeeeducation', 'faculty', models.TextField(blank=True, null=True)),
                migrations.AddField('employeeeducation', 'country', models.TextField(blank=True, null=True)),
                migrations.AddField('employeeeducation', 'passed_month', models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField('employeeeducation', 'grade_type', models.TextField(blank=True, null=True)),
                migrations.AddField('employeeeducation', 'major_subjects', models.TextField(blank=True, null=True)),
                migrations.AddField('employeeeducation', 'file', models.ForeignKey(
                    blank=True, null=True, on_delete=models.SET_NULL, related_name='employee_educations',
                    to='empora.storedfile')),
                migrations.AddField('employeeexperience', 'place', models.TextField(blank=True, null=True)),
                migrations.AddField('employeeexperience', 'country', models.TextField(blank=True, null=True)),
                migrations.CreateModel(
                    name='EmployeeBackground',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('kind', models.TextField(choices=[
                            ('skill', 'Skill'), ('language', 'Language'), ('reference', 'Reference'), ('seminar', 'Seminar'),
                            ('publication', 'Publication'), ('activity', 'Extra activity'), ('award', 'Award')])),
                        ('details', models.JSONField(db_default={})),
                        ('sort', models.SmallIntegerField(db_default=0)),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='employee_backgrounds',
                                                       to='empora.employee')),
                        ('file', models.ForeignKey(blank=True, null=True, on_delete=models.SET_NULL,
                                                   related_name='employee_backgrounds', to='empora.storedfile')),
                    ],
                    options={'db_table': 'employee_background'},
                ),
                migrations.AlterField('lrnenrollment', 'source', models.TextField(choices=[
                    ('self', 'Self'), ('assigned', 'Assigned'), ('review', 'Review'), ('mandatory', 'Mandatory'),
                    ('record', 'Recorded')])),
                migrations.AddField('lrnenrollment', 'started_on', models.DateField(blank=True, null=True)),
                migrations.AddField('lrnenrollment', 'days', models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField('lrnenrollment', 'funded_by', models.TextField(blank=True, null=True)),
                migrations.AddField('lrnenrollment', 'country', models.TextField(blank=True, null=True)),
                migrations.AddField('lrnenrollment', 'bond_months', models.SmallIntegerField(blank=True, null=True)),
            ],
        ),
    ]
