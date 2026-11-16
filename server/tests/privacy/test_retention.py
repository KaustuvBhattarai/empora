"""
The retention schedule (SEC-B-14): registered as a nightly job, a dry run until HR signs off a category, deletions
audited, the horizons applied with their sources, append-only and loan-linked records kept, and a failed run rolled
back with an alert. Synthetic data only.
"""
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from hajiri.core.clock import npt_today
from hajiri.db.models import (AttendanceDay, AuditLog, BiometricTemplate, Company, CompanySetting, Holiday,
                              HolidayAdjustment, HolidayElection, Loan, LoanInstallment, NotificationOutbox, OtSlip,
                              PayrollPeriod, PayrollRun, Payslip, PayslipLine, PunchQuarantine, RetentionReview,
                              WorkBreak)
from hajiri.privacy import retention
from hajiri.worker import registry
from tests.devices.jsonapi import Api
from tests.devices.test_biometrics import insert_template
from tests.support.sql import execute
from tests.web.factories import make_employee

R = '/api/v1/privacy/retention'
TODAY = date(2026, 11, 16)


@pytest.fixture
def hr(login_as):
    return Api(login_as(['hr']).token)


@pytest.fixture
def sita(login_as, demo):
    return Api(login_as(['employee'], demo['sita']).token)


def day(demo, employee, d, **kw):
    return AttendanceDay.objects.create(employee_id=employee, local_date=d, version=1, status='Present',
                                        inputs_hash='h', **kw)


def payslip(demo, employee, end: date):
    period = PayrollPeriod.objects.create(company_id=demo['company_id'], bs_year=2070 + end.year % 100, bs_month=end.month,
                                          start_ad=end - timedelta(days=29), end_ad=end, days=30)
    run = PayrollRun.objects.create(company_id=demo['company_id'], period=period, params={})
    p = Payslip.objects.create(run=run, employee_id=employee, inputs_snapshot={}, bs_days_in_month=30, paid_days=30,
                               gross=100, taxable=100, tds=1, total_deductions=1, net=99)
    PayslipLine.objects.create(payslip=p, component_code='BASIC', type='earning', name_en='Basic', amount=100, sort_order=1)
    return run, p


def old_data(demo):
    """An exited employee's template, attendance six years ago and a week ago, payroll eight years ago and last month."""
    execute("UPDATE employee SET exit_date = %s, status = 'exited' WHERE id = %s", [TODAY - timedelta(days=45), demo['ram']])
    insert_template(demo, demo['ram'], 'face')
    old, recent = date(2020, 6, 1), TODAY - timedelta(days=7)
    slip = OtSlip.objects.create(employee_id=demo['sita'], local_date=date(2018, 6, 1), detected_min=60,
                                 multiplier=Decimal('1.5'), day_type='working', status='posted')
    d_old = day(demo, demo['sita'], old)
    day(demo, demo['sita'], recent)
    day(demo, demo['sita'], date(2018, 6, 1), ot_slip=slip)
    OtSlip.objects.filter(pk=slip.pk).update(attendance_day=d_old)
    WorkBreak.objects.create(company_id=demo['company_id'], employee_id=demo['sita'], local_date=old, kind='lunch',
                             paid=False, max_min=60, started_at='2020-06-01T06:00:00Z', source='web')
    old_run, old_slip = payslip(demo, demo['sita'], date(2018, 7, 15))
    _, loan_slip = payslip(demo, demo['ram'], date(2018, 8, 15))
    loan = Loan.objects.create(employee_id=demo['ram'], principal=1000, emi=100, start_bs_year=2075, start_bs_month=1,
                               installments=10)
    LoanInstallment.objects.create(loan=loan, payslip=loan_slip, amount=100)
    _, new_slip = payslip(demo, demo['sita'], TODAY - timedelta(days=20))
    # Real old runs are locked: the payroll lock refuses to delete their payslips, so they are kept and counted.
    locked_run, locked_slip = payslip(demo, demo['ram'], date(2018, 9, 15))
    PayrollRun.objects.filter(pk=locked_run.pk).update(status='locked', locked_at='2018-09-20T00:00:00Z')
    # A decided quarantined punch: append-only (a trigger refuses DELETE), kept and counted.
    PunchQuarantine.objects.create(company_id=demo['company_id'], device_id=demo['device_id'], device_sn='DEMO-01',
                                   vendor='zkteco', device_user_pin='1', employee_id=demo['sita'],
                                   punched_at='2020-06-01T03:00:00Z', device_local_time='2020-06-01 08:45:00',
                                   local_date=old, direction='in', verify_mode='fp', source='device',
                                   idempotency_key='q-old', reason='stale', status='rejected',
                                   decided_at='2020-06-02T00:00:00Z', decision_note='Duplicate punch')
    return {'old_slip': old_slip, 'loan_slip': loan_slip, 'new_slip': new_slip, 'old_run': old_run, 'ot_slip': slip,
            'locked_slip': locked_slip}


def counts(report, key):
    return next(c for c in report['categories'] if c['key'] == key)


def test_the_schedule_is_a_nightly_job_and_cites_its_sources():
    assert 'retention' in {j.name for j in registry.daily_jobs()}
    s = {c['key']: c for c in retention.schedule()}
    assert set(s) == {'biometric_templates', 'attendance', 'payroll'}
    assert '5 years' in s['attendance']['horizon'] and 'plan §6.9' in s['attendance']['source']
    assert '7 years' in s['payroll']['horizon'] and '§12.9' in s['payroll']['source']
    assert all(c['needsConfirmation'] for c in s.values())          # none is a verified statute (plan §18 decision 13)


def test_first_runs_are_dry_runs_that_hr_is_asked_to_review(demo, hr):
    data = old_data(demo)
    out = retention.run_all(today=TODAY)
    assert out['failed'] == 0 and out['applied'] == {}
    assert sorted(out['pending'][demo['company_id']]) == ['attendance', 'biometric_templates', 'payroll']
    # Nothing deleted.
    assert BiometricTemplate.objects.filter(employee_id=demo['ram'], shredded_at__isnull=True).count() == 1
    assert AttendanceDay.objects.filter(employee_id=demo['sita']).count() == 3
    assert Payslip.objects.filter(pk=data['old_slip'].pk).exists()
    review = RetentionReview.objects.get(company_id=demo['company_id'], signed_off_at__isnull=True)
    att = counts(review.report, 'attendance')
    assert att['cutoff'] == '2021-11-16' and att['wouldDelete']['attendance_day'] == 2 and att['wouldDelete']['work_break'] == 1
    assert 'punch_event (append-only)' in att['kept'] and att['kept']['punch_quarantine (append-only)'] == 1
    assert 'punch_quarantine' not in att['wouldDelete']
    pay = counts(review.report, 'payroll')
    assert pay['cutoff'] == '2019-11-16'
    assert pay['wouldDelete']['payslip'] == 1 and pay['wouldDelete']['payslip_line'] == 1 and pay['wouldDelete']['ot_slip'] == 1
    assert pay['kept']['payslip (a loan installment points to it)'] == 1
    assert pay['kept']['payslip (run locked: the payroll lock refuses deletion)'] == 1
    assert counts(review.report, 'biometric_templates')['wouldDelete'] == {'biometric_template': 1}
    assert 'Ram' not in str(review.report) and 'Sita' not in str(review.report)      # counts only
    [n] = NotificationOutbox.objects.filter(template='privacy.retention_review', channel='in_app')
    # The next night refreshes the same report and does not notify again.
    retention.run_all(today=TODAY + timedelta(days=1))
    assert RetentionReview.objects.filter(company_id=demo['company_id']).count() == 1
    assert NotificationOutbox.objects.filter(template='privacy.retention_review', channel='in_app').count() == 1


def test_hr_signs_off_a_category_and_only_that_one_is_deleted_with_an_audit_entry(demo, hr, sita, monkeypatch):
    data = old_data(demo)
    monkeypatch.setattr(retention, 'npt_today', lambda: TODAY)
    report = hr.post(f'{R}/report').json()
    assert sita.get(R).status_code == 403
    assert sita.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['payroll'], 'note': 'checked'}).status_code == 403
    bad = hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['everything'], 'note': 'Checked the counts.'})
    assert bad.status_code == 400
    r = hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['payroll', 'biometric_templates'],
                                  'note': 'Counts match the HR files.'})
    assert r.status_code == 200 and r.json()['enabled'] == ['biometric_templates', 'payroll']
    assert AuditLog.objects.filter(action='retention.sign_off').count() == 1
    # A report is signed once.
    assert hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['attendance'],
                                     'note': 'Counts match the HR files.'}).status_code == 404
    out = retention.run_all(today=TODAY)
    applied = out['applied'][demo['company_id']]
    assert applied['payroll']['payslip'] == 1 and applied['payroll']['payslip_line'] == 1 and applied['payroll']['ot_slip'] == 1
    assert applied['biometric_templates'] == {'biometric_template': 1}
    assert not Payslip.objects.filter(pk=data['old_slip'].pk).exists()
    assert Payslip.objects.filter(pk=data['loan_slip'].pk).exists()                 # a loan installment points to it
    assert Payslip.objects.filter(pk=data['locked_slip'].pk).exists()               # its run is locked
    assert Payslip.objects.filter(pk=data['new_slip'].pk).exists()
    assert PayrollRun.objects.filter(pk=data['old_run'].pk).exists()                # company totals stay
    assert BiometricTemplate.objects.get(employee_id=demo['ram']).shredded_at is not None
    assert AttendanceDay.objects.filter(employee_id=demo['sita']).count() == 3     # attendance not signed off
    entries = AuditLog.objects.filter(action='retention.apply').order_by('id')
    assert [e.row_id for e in entries] == ['biometric_templates', 'payroll']
    assert entries[1].after['deleted']['payslip'] == 1
    # The new current report shows attendance still pending; the enabled ones have nothing left to delete.
    current = hr.get(R).json()['current']['report']
    assert counts(current, 'attendance')['enabled'] is False and counts(current, 'payroll')['enabled'] is True
    assert counts(current, 'payroll')['wouldDelete']['payslip'] == 0


def test_attendance_horizon_keeps_payroll_records_and_punches(demo, hr, monkeypatch):
    data = old_data(demo)
    monkeypatch.setattr(retention, 'npt_today', lambda: TODAY)
    report = hr.post(f'{R}/report').json()
    hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['attendance'], 'note': 'Counts match the HR files.'})
    out = retention.run_all(today=TODAY)
    assert out['applied'][demo['company_id']]['attendance']['attendance_day'] == 2
    assert list(AttendanceDay.objects.filter(employee_id=demo['sita']).values_list('local_date', flat=True)) == [TODAY - timedelta(days=7)]
    assert OtSlip.objects.get(pk=data['ot_slip'].pk).attendance_day_id is None      # the OT slip is payroll's (7 years)
    assert not WorkBreak.objects.filter(employee_id=demo['sita']).exists()
    assert PunchQuarantine.objects.filter(employee_id=demo['sita']).count() == 1     # append-only


def test_optional_holiday_elections_go_with_the_attendance_they_explained(demo, hr, monkeypatch):
    """Elections can reveal a religious observance: the attendance horizon takes those that bear on no kept day.
    Holiday adjustments are pay records the calendar keeps: they lose their links to deleted days and slips."""
    data = old_data(demo)
    monkeypatch.setattr(retention, 'npt_today', lambda: TODAY)
    cid, sita = demo['company_id'], demo['sita']
    old_fest = Holiday.objects.create(company_id=cid, local_date=date(2020, 6, 1), name_en='Old festival', optional=True)
    new_fest = Holiday.objects.create(company_id=cid, local_date=TODAY + timedelta(days=2), name_en='Festival', optional=True)
    left = make_employee(Company.objects.get(pk=cid), code='E950', name='Left long ago')
    execute("UPDATE employee SET exit_date = '2019-03-31', status = 'exited' WHERE id = %s", [left.id])
    gone = [HolidayElection.objects.create(company_id=cid, employee_id=sita, holiday=old_fest).pk,
            HolidayElection.objects.create(company_id=cid, employee_id=sita, observance='harvest_festival',
                                           withdrawn_at='2020-07-01T00:00:00Z').pk,
            HolidayElection.objects.create(company_id=cid, employee_id=left.id, observance='harvest_festival').pk]
    kept = [HolidayElection.objects.create(company_id=cid, employee_id=sita, holiday=new_fest).pk,
            HolidayElection.objects.create(company_id=cid, employee_id=sita, observance='lantern_festival').pk]
    d_old = AttendanceDay.objects.get(employee_id=sita, local_date=date(2020, 6, 1))
    adjustments = [
        HolidayAdjustment.objects.create(company_id=cid, employee_id=sita, local_date=d_old.local_date, kind='locked_day',
                                         reason='Holiday now applies: Old festival.', before={}, after={}, effect='-',
                                         attendance_day=d_old).pk,
        HolidayAdjustment.objects.create(company_id=cid, employee_id=sita, local_date=date(2018, 6, 1), kind='ot_slip',
                                         reason='Holiday now applies: Old festival.', before={}, after={}, effect='-',
                                         ot_slip=data['ot_slip']).pk]
    report = hr.post(f'{R}/report').json()
    assert counts(report['report'], 'attendance')['wouldDelete']['holiday_election'] == 3
    assert counts(report['report'], 'payroll')['kept']['holiday_adjustment (kept for good by the calendar)'] == 1  # 2018
    hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['attendance', 'payroll'],
                              'note': 'Counts match the HR files.'})
    out = retention.run_all(today=TODAY)
    assert out['failed'] == 0 and out['applied'][cid]['attendance']['holiday_election'] == 3
    assert sorted(HolidayElection.objects.filter(pk__in=gone + kept).values_list('pk', flat=True)) == sorted(kept)
    links = HolidayAdjustment.objects.filter(pk__in=adjustments).values_list('attendance_day_id', 'ot_slip_id')
    assert list(links) == [(None, None), (None, None)]
    assert not OtSlip.objects.filter(pk=data['ot_slip'].pk).exists()


def test_disable_stops_deleting_and_a_stale_report_cannot_be_signed(demo, hr, monkeypatch):
    old_data(demo)
    monkeypatch.setattr(retention, 'npt_today', lambda: TODAY)
    report = hr.post(f'{R}/report').json()
    RetentionReview.objects.filter(pk=report['id']).update(generated_at='2026-01-01T00:00:00Z')
    stale = hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['payroll'], 'note': 'Counts match the HR files.'})
    assert stale.status_code == 400 and 'Refresh it' in stale.json()['error']
    report = hr.post(f'{R}/report').json()
    hr.post(f'{R}/sign-off', {'reviewId': report['id'], 'categories': ['payroll'], 'note': 'Counts match the HR files.'})
    assert hr.post(f'{R}/disable', {'categories': ['payroll']}).json()['enabled'] == []
    assert AuditLog.objects.filter(action='retention.disable').count() == 1
    assert retention.run_all(today=TODAY)['applied'] == {}
    # The enabled state is not a setting the Settings page can save.
    assert hr.put(f'/api/v1/company-settings/{retention.STATE_KEY}', {'enabled': ['payroll']}).status_code in (400, 404)
    assert CompanySetting.objects.get(company_id=demo['company_id'], key=retention.STATE_KEY).value['enabled'] == []


def test_a_failed_run_changes_nothing_and_alerts_hr_and_admins(demo, hr, monkeypatch):
    old_data(demo)
    retention.run_all(today=TODAY)
    review = RetentionReview.objects.get(company_id=demo['company_id'])
    from hajiri.core import settings_store
    settings_store.put_setting(demo['company_id'], retention.STATE_KEY, {'enabled': ['payroll', 'biometric_templates']})
    assert retention.enabled_categories(demo['company_id']) == ['biometric_templates', 'payroll']     # schedule order

    def boom(company_id, cutoff):
        raise RuntimeError('disk full')
    monkeypatch.setitem(retention.BY_KEY, 'payroll', replace(retention.BY_KEY['payroll'], apply=boom))
    out = retention.run_all(today=TODAY)
    assert out['failed'] == 1
    # The templates category ran first in the same company savepoint: rolled back too.
    assert BiometricTemplate.objects.filter(employee_id=demo['ram'], shredded_at__isnull=True).count() == 1
    assert not AuditLog.objects.filter(action='retention.apply').exists()
    alerts = NotificationOutbox.objects.filter(template='privacy.retention_failed')
    assert alerts.filter(channel='email').exists() and 'disk full' not in ' '.join(a.body for a in alerts)
    assert RetentionReview.objects.get(pk=review.pk).signed_off_at is None
