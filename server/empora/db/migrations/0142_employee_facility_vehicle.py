"""
Facilities and personal vehicles, as Rigo's Profile › Assets › Facility and Personal vehicle and Core HR › Facilities to
Employees (docs/rigo-parity/01-core-hr-people.md CH-14, 02-core-hr-events.md EV-25). HR only. A facility is current
until its end date has passed, then it is history.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.employee_facility (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    name text NOT NULL,
    description text,
    start_date date,
    end_date date,
    note text,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_facility_name_check CHECK (((length(name) >= 1) AND (length(name) <= 120))),
    CONSTRAINT employee_facility_dates_check CHECK (((start_date IS NULL) OR (end_date IS NULL) OR (end_date >= start_date)))
);
CREATE INDEX employee_facility_employee_idx ON public.employee_facility (employee_id, start_date);
CREATE INDEX employee_facility_company_idx ON public.employee_facility (company_id, end_date);

CREATE TABLE public.employee_vehicle (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    vehicle_type text NOT NULL,
    brand text,
    model text,
    number text,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_vehicle_type_check CHECK ((vehicle_type = ANY (ARRAY['car'::text, 'jeep'::text, 'motorbike'::text,
                                                                           'scooter'::text])))
);
CREATE INDEX employee_vehicle_employee_idx ON public.employee_vehicle (employee_id);
"""

REVERSE = """
DROP TABLE public.employee_vehicle;
DROP TABLE public.employee_facility;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0141_asset_return_treatment'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EmployeeFacility',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('name', models.TextField()),
                        ('description', models.TextField(blank=True, null=True)),
                        ('start_date', models.DateField(blank=True, null=True)),
                        ('end_date', models.DateField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'employee_facility'},
                ),
                migrations.CreateModel(
                    name='EmployeeVehicle',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('vehicle_type', models.TextField(choices=[('car', 'Car'), ('jeep', 'Jeep'), ('motorbike', 'Motorbike'),
                                                                   ('scooter', 'Scooter')])),
                        ('brand', models.TextField(blank=True, null=True)),
                        ('model', models.TextField(blank=True, null=True)),
                        ('number', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'employee_vehicle'},
                ),
            ],
        ),
    ]
