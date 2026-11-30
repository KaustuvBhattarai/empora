"""
Remote and hybrid work, and flexi shifts with a period settlement (AT-22), as RigoHR's Remote employees, Remote requests,
Remote work settings, the Flexi office shift type and Flexi settlement have them:

* remote_category: an arrangement (remote: every working day; hybrid: the default days of the week), the weekly and
  monthly limits of requested remote days, whether remote days still need a clock-in, the channels a remote clock-in may
  use (mobile, web) and whether its location is recorded.
* remote_assignment: who is in which category, dated (no overlaps per person).
* regularisation_request.remote_category_id and over_limit: a work-from-home request records the category it was filed
  under and whether it went over a limit (it is flagged for the approver, not refused).
* shift.target_min and shift_version.target_min: a flexi shift's target hours a day, dated with the shift's hours
  (AT-12). NULL is the shift's length less its break.
* flexi_settlement: one person's flexi hours for a BS month against the target, with what was done with the balance:
  carried to the next month, a shortfall deducted as half days of leave (leave_ledger_id) or a surplus raised as overtime
  (ot_slip_id). Posted once per person and month (a partial unique index); a reversal keeps the row with the reason.

Add-only. Reversible: going back drops the tables and columns.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.contrib.postgres.fields import ArrayField, DateRangeField
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.remote_category (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    name text NOT NULL,
    arrangement text NOT NULL,
    default_days smallint[] DEFAULT '{}'::smallint[] NOT NULL,
    weekly_limit smallint,
    monthly_limit smallint,
    attendance_required boolean DEFAULT true NOT NULL,
    channels text[] DEFAULT '{mobile,web}'::text[] NOT NULL,
    record_location boolean DEFAULT true NOT NULL,
    active boolean DEFAULT true NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT remote_category_pkey PRIMARY KEY (id),
    CONSTRAINT remote_category_name_key UNIQUE (company_id, name),
    CONSTRAINT remote_category_name_check CHECK (length(btrim(name)) >= 1),
    CONSTRAINT remote_category_arrangement_check CHECK (arrangement = ANY (ARRAY['remote'::text, 'hybrid'::text])),
    CONSTRAINT remote_category_days_check CHECK (default_days <@ ARRAY[0, 1, 2, 3, 4, 5, 6]::smallint[]),
    CONSTRAINT remote_category_limits_check CHECK ((weekly_limit IS NULL OR weekly_limit BETWEEN 0 AND 7)
        AND (monthly_limit IS NULL OR monthly_limit BETWEEN 0 AND 32)),
    CONSTRAINT remote_category_channels_check CHECK (channels <@ ARRAY['mobile'::text, 'web'::text] AND cardinality(channels) > 0),
    CONSTRAINT remote_category_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT remote_category_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);

CREATE TABLE public.remote_assignment (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    category_id uuid NOT NULL,
    valid daterange NOT NULL,
    note text,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT remote_assignment_pkey PRIMARY KEY (id),
    CONSTRAINT remote_assignment_not_empty CHECK (NOT isempty(valid)),
    CONSTRAINT remote_assignment_no_overlap EXCLUDE USING gist (employee_id WITH =, valid WITH &&),
    CONSTRAINT remote_assignment_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT remote_assignment_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.remote_category(id),
    CONSTRAINT remote_assignment_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX remote_assignment_category_idx ON public.remote_assignment USING btree (category_id);

ALTER TABLE public.regularisation_request ADD COLUMN remote_category_id uuid
    CONSTRAINT regularisation_request_remote_category_id_fkey REFERENCES public.remote_category(id);
ALTER TABLE public.regularisation_request ADD COLUMN over_limit boolean DEFAULT false NOT NULL;

ALTER TABLE public.shift ADD COLUMN target_min smallint
    CONSTRAINT shift_target_min_check CHECK (target_min IS NULL OR target_min BETWEEN 30 AND 1440);
ALTER TABLE public.shift_version ADD COLUMN target_min smallint
    CONSTRAINT shift_version_target_min_check CHECK (target_min IS NULL OR target_min BETWEEN 30 AND 1440);

CREATE TABLE public.flexi_settlement (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    bs_year smallint NOT NULL,
    bs_month smallint NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    target_min integer NOT NULL,
    worked_min integer NOT NULL,
    carried_in_min integer DEFAULT 0 NOT NULL,
    balance_min integer NOT NULL,
    action text NOT NULL,
    leave_type_id uuid,
    leave_days numeric(5,1) DEFAULT 0 NOT NULL,
    leave_ledger_id uuid,
    ot_min integer DEFAULT 0 NOT NULL,
    ot_slip_id uuid,
    carried_out_min integer DEFAULT 0 NOT NULL,
    status text DEFAULT 'posted'::text NOT NULL,
    posted_by uuid,
    posted_at timestamp with time zone DEFAULT now() NOT NULL,
    reversed_by uuid,
    reversed_at timestamp with time zone,
    reverse_reason text,
    CONSTRAINT flexi_settlement_pkey PRIMARY KEY (id),
    CONSTRAINT flexi_settlement_month_check CHECK (bs_month BETWEEN 1 AND 12),
    CONSTRAINT flexi_settlement_action_check CHECK (action = ANY (ARRAY['carry'::text, 'leave'::text, 'ot'::text, 'none'::text])),
    CONSTRAINT flexi_settlement_status_check CHECK (status = ANY (ARRAY['posted'::text, 'reversed'::text])),
    CONSTRAINT flexi_settlement_reversal_check CHECK ((status = 'reversed') = (reversed_at IS NOT NULL)
        AND (status <> 'reversed' OR length(btrim(coalesce(reverse_reason, ''))) >= 3)),
    CONSTRAINT flexi_settlement_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT flexi_settlement_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT flexi_settlement_leave_type_id_fkey FOREIGN KEY (leave_type_id) REFERENCES public.leave_type(id),
    CONSTRAINT flexi_settlement_leave_ledger_id_fkey FOREIGN KEY (leave_ledger_id) REFERENCES public.leave_ledger(id),
    CONSTRAINT flexi_settlement_ot_slip_id_fkey FOREIGN KEY (ot_slip_id) REFERENCES public.ot_slip(id),
    CONSTRAINT flexi_settlement_posted_by_fkey FOREIGN KEY (posted_by) REFERENCES public.app_user(id),
    CONSTRAINT flexi_settlement_reversed_by_fkey FOREIGN KEY (reversed_by) REFERENCES public.app_user(id)
);
CREATE UNIQUE INDEX flexi_settlement_once ON public.flexi_settlement USING btree (employee_id, bs_year, bs_month)
    WHERE status = 'posted';
CREATE INDEX flexi_settlement_period_idx ON public.flexi_settlement USING btree (company_id, bs_year, bs_month);
"""

REVERSE = r"""
DROP TABLE public.flexi_settlement;
ALTER TABLE public.shift_version DROP COLUMN target_min;
ALTER TABLE public.shift DROP COLUMN target_min;
ALTER TABLE public.regularisation_request DROP COLUMN over_limit;
ALTER TABLE public.regularisation_request DROP COLUMN remote_category_id;
DROP TABLE public.remote_assignment;
DROP TABLE public.remote_category;
"""

_ID = ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                              serialize=False))
_NOW = models.DateTimeField(db_default=django.db.models.functions.datetime.Now())


def _fk(to, related_name, **kw):
    return models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name=related_name, to=to, **kw)


def _user(related_name, column):
    return _fk('empora.appuser', related_name, blank=True, db_column=column, null=True)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0055_remote_area_sites'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='RemoteCategory',
                    fields=[
                        _ID,
                        ('name', models.TextField()),
                        ('arrangement', models.TextField(choices=[('remote', 'Remote'), ('hybrid', 'Hybrid')])),
                        ('default_days', ArrayField(base_field=models.SmallIntegerField(), db_default=[])),
                        ('weekly_limit', models.SmallIntegerField(blank=True, null=True)),
                        ('monthly_limit', models.SmallIntegerField(blank=True, null=True)),
                        ('attendance_required', models.BooleanField(db_default=True)),
                        ('channels', ArrayField(base_field=models.TextField(), db_default=['mobile', 'web'])),
                        ('record_location', models.BooleanField(db_default=True)),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', _NOW),
                        ('company', _fk('empora.company', 'remote_categories')),
                        ('created_by', _user('remote_categories_as_created_by', 'created_by')),
                    ],
                    options={'db_table': 'remote_category'},
                ),
                migrations.CreateModel(
                    name='RemoteAssignment',
                    fields=[
                        _ID,
                        ('valid', DateRangeField()),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', _NOW),
                        ('employee', _fk('empora.employee', 'remote_assignments')),
                        ('category', _fk('empora.remotecategory', 'assignments')),
                        ('created_by', _user('remote_assignments_as_created_by', 'created_by')),
                    ],
                    options={'db_table': 'remote_assignment'},
                ),
                migrations.AddField(model_name='regularisationrequest', name='remote_category',
                                    field=_fk('empora.remotecategory', 'requests', blank=True, null=True)),
                migrations.AddField(model_name='regularisationrequest', name='over_limit',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='shift', name='target_min',
                                    field=models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField(model_name='shiftversion', name='target_min',
                                    field=models.SmallIntegerField(blank=True, null=True)),
                migrations.CreateModel(
                    name='FlexiSettlement',
                    fields=[
                        _ID,
                        ('bs_year', models.SmallIntegerField()),
                        ('bs_month', models.SmallIntegerField()),
                        ('period_start', models.DateField()),
                        ('period_end', models.DateField()),
                        ('target_min', models.IntegerField()),
                        ('worked_min', models.IntegerField()),
                        ('carried_in_min', models.IntegerField(db_default=0)),
                        ('balance_min', models.IntegerField()),
                        ('action', models.TextField(choices=[('carry', 'Carry'), ('leave', 'Leave'), ('ot', 'Overtime'),
                                                             ('none', 'None')])),
                        ('leave_days', models.DecimalField(db_default=0, decimal_places=1, max_digits=5)),
                        ('ot_min', models.IntegerField(db_default=0)),
                        ('carried_out_min', models.IntegerField(db_default=0)),
                        ('status', models.TextField(choices=[('posted', 'Posted'), ('reversed', 'Reversed')],
                                                    db_default='posted')),
                        ('posted_at', _NOW),
                        ('reversed_at', models.DateTimeField(blank=True, null=True)),
                        ('reverse_reason', models.TextField(blank=True, null=True)),
                        ('company', _fk('empora.company', 'flexi_settlements')),
                        ('employee', _fk('empora.employee', 'flexi_settlements')),
                        ('leave_type', _fk('empora.leavetype', 'flexi_settlements', blank=True, null=True)),
                        ('leave_ledger', _fk('empora.leaveledger', 'flexi_settlements', blank=True, null=True)),
                        ('ot_slip', _fk('empora.otslip', 'flexi_settlements', blank=True, null=True)),
                        ('posted_by', _user('flexi_settlements_as_posted_by', 'posted_by')),
                        ('reversed_by', _user('flexi_settlements_as_reversed_by', 'reversed_by')),
                    ],
                    options={'db_table': 'flexi_settlement'},
                ),
            ],
        ),
    ]
