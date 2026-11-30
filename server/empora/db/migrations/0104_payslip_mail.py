"""
Payslips e-mailed with a sent state (docs/rigo-parity/07-payroll-processing.md PP-16; Rigo: Mail Payslips, Sent / Not
sent): payslip.emailed_at (when HR's Send queued the e-mail) and email_error (why it was not sent, such as no address).

A locked run's payslips stay frozen (payslip_locked_guard): besides publishing, the only change allowed after lock is
to these two columns, with every other column identical.
"""
from django.db import migrations, models

GUARD = """
CREATE OR REPLACE FUNCTION public.payslip_locked_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE run_locked timestamptz; target uuid;
BEGIN
  IF TG_TABLE_NAME = 'payslip' THEN
    IF TG_OP = 'DELETE' THEN target := OLD.run_id; ELSE target := NEW.run_id; END IF;
    SELECT r.locked_at INTO run_locked FROM payroll_run r WHERE r.id = target;
    IF run_locked IS NOT NULL THEN
      -- Publishing (published_at) is allowed after lock with every amount identical; so is recording the payslip's
      -- e-mail (emailed_at, email_error) with every other column identical.
      IF TG_OP = 'UPDATE' AND OLD.published_at IS DISTINCT FROM NEW.published_at AND OLD.net = NEW.net AND OLD.gross = NEW.gross
         AND OLD.tds = NEW.tds AND OLD.total_deductions = NEW.total_deductions AND OLD.taxable = NEW.taxable THEN
        RETURN NEW;
      END IF;
      %(MAIL)s
      RAISE EXCEPTION 'payroll run is locked; %% on payslip is not allowed (create a supplementary run)', TG_OP;
    END IF;
  ELSE
    IF TG_OP = 'DELETE' THEN target := OLD.payslip_id; ELSE target := NEW.payslip_id; END IF;
    SELECT r.locked_at INTO run_locked FROM payslip p JOIN payroll_run r ON r.id = p.run_id WHERE p.id = target;
    IF run_locked IS NOT NULL THEN
      RAISE EXCEPTION 'payroll run is locked; %% on payslip_line is not allowed (create a supplementary run)', TG_OP;
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;
"""

MAIL_RULE = """IF TG_OP = 'UPDATE' AND (to_jsonb(NEW) - 'emailed_at' - 'email_error') = (to_jsonb(OLD) - 'emailed_at' - 'email_error') THEN
        RETURN NEW;
      END IF;"""

FORWARD = ("ALTER TABLE public.payslip ADD COLUMN emailed_at timestamp with time zone, ADD COLUMN email_error text;\n"
           + GUARD % {'MAIL': MAIL_RULE})

REVERSE = (GUARD % {'MAIL': ''}) + "\nALTER TABLE public.payslip DROP COLUMN emailed_at, DROP COLUMN email_error;\n"


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0103_pay_profile_tax_mode'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='payslip', name='emailed_at', field=models.DateTimeField(blank=True, null=True)),
                migrations.AddField(model_name='payslip', name='email_error', field=models.TextField(blank=True, null=True)),
            ],
        ),
    ]
