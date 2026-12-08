"""
What the least-privileged runtime role may do to each table of schema public (SEC-B-13, docs/security/DATABASE_ROLES.md,
"Tables added later"). Every table has a decision here.

- FULL: SELECT, INSERT, UPDATE and DELETE, never TRUNCATE. The owner's default privileges give exactly this to every
  table a later migration creates, so a new table works for the application as soon as `migrate` has run, before
  anyone re-runs the grants.
- NARROWER: less, on purpose. infra/db/provision-roles.sql applies these (re-run after every migrate: the Docker web
  container does it on start, scripts/update.sh when MIGRATE_DATABASE_URL is set), the nightly privilege check
  (empora.core.audit_chain.privilege_drift) reports any table that has more, and the run as the runtime role checks
  every table against its decision (tests/ops/test_db_roles_live.py).

A table added by a later migration needs one line here, in FULL or, with the reason, in NARROWER (and then in
provision-roles.sql); tests/ops/test_db_roles.py names every table that has no decision. The gateway role gets nothing
on a new table: its tables and columns are granted one by one in provision-roles.sql.
"""

#: Table-level privileges of the runtime role where they are narrower than FULL_PRIVILEGES.
NARROWER: dict[str, frozenset[str]] = {
    # Rows only through hj_audit_append / hj_accept_audit_row (SECURITY DEFINER, owned by the owner; SEC-B-08).
    'audit_log': frozenset({'SELECT'}),
    'audit_chain_checkpoint': frozenset({'SELECT'}),
    # Added by SECURITY DEFINER functions; the worker may only mark them notified (a column grant on notified_at).
    'security_alert': frozenset({'SELECT'}),
    # Only the gateway records its signing key (SEC-B-16).
    'punch_signing_key': frozenset({'SELECT'}),
    # Only migrate (the owner) records migrations.
    'django_migrations': frozenset({'SELECT'}),
    # Append-only: read and add, never change or remove (a trigger refuses it too, for every role).
    'punch_event': frozenset({'SELECT', 'INSERT'}),
    'salary_assignment_history': frozenset({'SELECT', 'INSERT'}),      # SEC-C-04, the payroll workstream's 0014
    # The e-signature trail (empora/esign, 0300_esign): its trigger refuses UPDATE and DELETE too.
    'signature_event': frozenset({'SELECT', 'INSERT'}),
    # BS month lengths and their provenance (empora/core/bs_months.py): a correction adds rows, earlier ones stay.
    # Its trigger refuses UPDATE and DELETE too.
    'bs_calendar_month': frozenset({'SELECT', 'INSERT'}),
    # Holiday calendars kept for good (docs/calendar-holidays.md): added and updated (a calendar published), never
    # removed.
    'holiday_calendar': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
    # Holiday adjustments for locked payroll (docs/calendar-holidays.md section 4): settled, dismissed or closed by a
    # status change, never removed.
    'holiday_adjustment': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
    # Calendar corrections (empora/core/bs_corrections.py): decided and applied by a status change, never removed.
    'bs_calendar_correction': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
    # Reset links are marked used or revoked, never removed: the record of who reset whose password stays
    # (docs/security/remediation/account-recovery.md).
    'password_reset_token': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
    # Flexi settlements (AT-22): posted once per person and month and reversed by a status change with the reason,
    # never removed (the leave and overtime they posted point back at them).
    'flexi_settlement': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
    # Where each audit row was written from (AD-8, the change log): added with its audit row, never changed or removed.
    'audit_context': frozenset({'SELECT', 'INSERT'}),
    # Year-end leave encashment lines (LV-3): claimed and paid by pay runs, or cancelled with a reason by a status
    # change, never removed (the ledger rows and payslips they paid point at them).
    'leave_encashment': frozenset({'SELECT', 'INSERT', 'UPDATE'}),
}

FULL_PRIVILEGES = frozenset({'SELECT', 'INSERT', 'UPDATE', 'DELETE'})

#: Tables the runtime role reads and writes like any other (the default for a table a migration creates).
FULL: frozenset[str] = frozenset({
    'announcement', 'announcement_ack', 'announcement_popup_seen', 'app_user', 'approval_action', 'approval_flow',
    'approver_delegate', 'asset', 'asset_assignment', 'asset_type', 'attendance_change_request', 'attendance_day',
    'attendance_nudge', 'attendance_upload', 'bank_file', 'biometric_template', 'branch', 'bs_calendar',
    'career_event', 'company', 'company_group', 'company_membership', 'company_policy', 'company_setting',
    'consent_record', 'designation', 'device', 'device_command', 'device_command_request', 'device_user_map',
    'disciplinary_case', 'disciplinary_stage', 'django_content_type', 'django_tasks_database_dbtaskresult',
    'document_category', 'document_expiry_alert', 'employee', 'employee_assignment', 'employee_confirmation',
    'employee_document', 'employee_education', 'employee_emergency_contact', 'employee_exit', 'employee_experience',
    'employee_family', 'employee_field_history', 'employee_onboarding', 'employee_temp_assignment', 'engage_comment',
    'engage_pref',
    'engage_reaction', 'engage_setting', 'engage_value', 'exit_interview', 'exit_interview_question',
    'expense_category', 'expense_claim', 'expense_item', 'expense_limit', 'expense_payout', 'field_visit',
    'gateway_audit_event', 'grievance', 'grievance_category', 'grievance_committee_member', 'grievance_file',
    'grievance_note', 'group_member', 'helpdesk_category', 'helpdesk_message', 'helpdesk_ticket', 'hiring_application',
    'hiring_candidate', 'hiring_event', 'hiring_interview', 'hiring_job', 'hiring_offer', 'hiring_requisition',
    'hiring_scorecard', 'holiday', 'holiday_applicability', 'issued_letter', 'kiosk', 'kiosk_credential',
    'kiosk_qr_use', 'kiosk_ticket_use',
    'kudos', 'kudos_recipient', 'kye_campaign', 'kye_response', 'late_penalty', 'leave_ledger', 'leave_request',
    'leave_type', 'letter_request', 'letter_sequence', 'letter_template', 'lifecycle_case', 'lifecycle_reminder',
    'lifecycle_task', 'lifecycle_task_comment', 'lifecycle_template', 'lifecycle_template_task', 'loan',
    'exit_settlement', 'exit_settlement_line',
    'loan_installment', 'location', 'location_assignment', 'login_challenge', 'lrn_attempt', 'lrn_course',
    'lrn_enrollment', 'lrn_question', 'lrn_session', 'notification_outbox', 'org_unit', 'ot_request', 'ot_slip',
    'payroll_hold', 'payroll_input', 'payroll_opening_balance', 'payroll_period', 'payroll_run', 'payslip',
    'payslip_line', 'perf_checkin', 'perf_competency', 'perf_cycle', 'perf_feedback', 'perf_goal', 'perf_journal',
    'perf_key_result', 'perf_kpi', 'perf_one_on_one', 'perf_one_on_one_item', 'perf_peer', 'perf_reminder_sent',
    'perf_review', 'perf_review_item', 'policy_ack', 'policy_nudge', 'probation_review', 'profile_change_request',
    'punch_photo', 'punch_quarantine', 'rate_limit_event', 'recompute_queue', 'registered_device',
    'regularisation_line', 'regularisation_request', 'relations_reminder_sent', 'remote_area_posting', 'roster',
    'rule_version', 'salary_assignment',
    'salary_component', 'salary_structure', 'salary_structure_version', 'saved_report', 'saved_signature', 'session', 'shift',
    'shift_assignment', 'shift_swap', 'signature_request', 'signature_signer', 'stored_file', 'suggestion', 'survey', 'survey_answer', 'survey_question',
    'survey_response', 'tada_rate', 'task', 'task_assignee', 'task_attachment', 'task_board', 'task_board_member',
    'task_checklist_item', 'task_comment', 'task_reminder_sent', 'tax_declaration', 'tax_declaration_request',
    'time_activity', 'time_client', 'time_entry', 'time_project', 'time_project_member', 'timesheet', 'travel_bill',
    'travel_request', 'travel_settlement', 'user_group', 'user_group_member', 'user_recovery_code', 'work_break',
    'workflow_definition', 'workflow_instance',
}) | frozenset({
    # Industrial baseline (docs/industrial-baseline.md): organisation, worker categories and labour suppliers, rotations
    # shop-floor access and allowance rules. The gateway also reads branch_device_user (its column grant is in
    # provision-roles.sql).
    'allowance_rule', 'branch_device_user', 'contractor', 'cost_centre', 'crew', 'crew_member', 'employee_badge', 'shift_pattern',
    'shift_pattern_day', 'sign_in_pin', 'worker_category',
}) | frozenset({
    # WP6 part 1 (data protection).
    'retention_review',                         # dry runs and HR sign-offs of the retention schedule
    'survey_participation',                     # who answered a survey, apart from the answers
    # Optional-holiday elections: the elections code withdraws them and never deletes one, but observing a festival can
    # reveal a religious belief, so the retention schedule (empora/privacy/retention.py) deletes those that no longer
    # bear on a kept attendance day, after HR's sign-off and audited. A holiday's own elections still go with it.
    'holiday_election',
}) | frozenset({
    # Contractor payments (empora/contractors): agreed rates, bills and wage sheets and their lines. A payment is
    # cancelled or rejected by a status change and kept; only a draft's lines are replaced.
    'contract_rate', 'contractor_payment', 'contractor_payment_line',
}) | frozenset({
    # RigoHR parity: office time versions (AT-12), replaced when a shift's hours change; salary attendance (AT-4), days
    # carried past the cut-off (settled, and removed when a lock is undone) and re-openings (closed when relocked).
    'shift_version', 'attendance_carry', 'attendance_reopen',
    # Remote work (AT-22): categories (an unused one may be removed) and who is in which, dated.
    'remote_category', 'remote_assignment',
    # Access authority (CH-15): a proxy that has not started yet is deleted when removed; a running one is ended.
    'employee_proxy',
    # Loan and advance schemes and month-wise repayment plans (PS-10); the payroll voucher setting: accounts, the
    # head-to-account mapping and employee ledger codes (PS-11).
    'loan_scheme', 'loan_schedule', 'gl_account', 'gl_mapping', 'employee_ledger_code',
}) | frozenset({
    # Pay on the employee record (PS-8): event reasons of a pay change and heads given to one person alone (a head
    # assigned by mistake and never paid is deleted, as in Rigo).
    'pay_change_reason', 'salary_assignment_line',
}) | frozenset({
    # Standing stops of pay (PP-5): resumed and cancelled stops are kept; nothing is deleted.
    'pay_stop',
}) | frozenset({
    # Mass increments and heads given to similar employees in batches (PP-14, PS-9); arrears a regular run paid,
    # written again each time the run is calculated (PP-21); the salary advance rule and employees' advance requests
    # (PS-19); income reset on a branch transfer (PS-26).
    'pay_change_batch', 'pay_change_batch_row', 'arrears_paid', 'salary_advance_rule', 'advance_request', 'pay_reset_rule',
}) | frozenset({
    # Manual leave balance entries waiting for a second HR (CH-23); facilities and personal vehicles on the record
    # (CH-14, EV-25), which HR removes when entered by mistake, as in Rigo.
    'leave_adjustment_request', 'employee_facility', 'employee_vehicle',
}) | frozenset({
    # Holiday groups and their members (LV-7), and weekly off history by date (LV-15): HR changes and removes them.
    'holiday_group', 'holiday_group_member', 'company_weekly_off', 'employee_weekly_off',
}) | frozenset({
    # Organization resources (EV-27): categories, access groups and acknowledgement templates, removable once no
    # resource uses them.
    'resource_category', 'resource_access_group', 'resource_ack_template',
}) | frozenset({
    # System access register (EV-28): systems, roles and access groups HR keeps; access changes are decided by a
    # status change and kept as the change log.
    'access_system', 'access_system_role', 'access_group', 'employee_access',
    # Rigo parity (PS-4, PR-21, PP-20): festival allowance rules, medical expenses and the credit carried in, and
    # donations with their review.
    'festival_rule', 'medical_expense', 'medical_credit_opening', 'donation_entry',
}) | frozenset({
    # Job descriptions by version and additional responsibilities (CH-19). A published JD is kept as history by the
    # service; drafts and draft responsibilities are deleted.
    'job_description', 'additional_responsibility',
    # Additional SSF (docs/rigo-parity PP-3): HR edits and removes amounts; requests are decided and kept.
    'ssf_additional', 'ssf_additional_request',
    # Accounts & Tax (docs/rigo-parity PS-13): one row per employee, edited by payroll.
    'employee_pay_profile',
    # Children's education fees (docs/rigo-parity PP-4): requests are decided and kept; HR removes payment lines.
    'education_fee_entry', 'education_fee_payment',
    # Rigo's managed lists of Core HR (docs/rigo-parity CH-3): levels, business units and work locations, edited and
    # switched off like branches and designations.
    'business_unit', 'job_level', 'work_location',
    # HR data imports (docs/rigo-parity EV-1 to EV-3): a checked upload and its rows.
    'import_job', 'import_row',
    # Branch and department head appointments (CH-8): a waiting request is withdrawn by a status change and kept.
    'head_assignment',
    # Education & Training records beyond education and experience (CH-11), rewritten like the other profile lists.
    'employee_background',
    # References (RP-18), moved out of employee_background into a table of their own and rewritten the same way.
    'employee_reference',
    # Professional licences (CH-12): the company's licence list (switched off, kept) and each person's licences
    # (removed by a date, kept).
    'licence_type', 'employee_licence',
}) | frozenset({
    # Attendance rules per employee (AT-10), the late penalty's monthly calculation (rewritten each time it is
    # calculated) and manual monthly attendance (AT-16); the late check-in reminder's editable messages and its sends.
    'employee_attendance_rule', 'late_penalty_run', 'late_penalty_line', 'manual_attendance_month',
    'notification_template', 'reminder_batch',
    # Overtime types and their automatic rules (OT-1, OT-2), edited and switched off by HR.
    'ot_type', 'ot_auto_rule',
    # Allowance types with employee requests, CIT requests and the monthly CIT plan, and insurance policies with their
    # requests: requests are decided by a status change and kept; HR edits plans and policies.
    'allowance_type', 'allowance_request', 'cit_change_request', 'cit_plan', 'insurance_policy',
    # The defined pay matrix (a head's amount by level and grade) and pay shared between projects, edited by payroll.
    'pay_matrix', 'project_allocation',
    # Replacing an approver, mass career events with their rows, and the disciplinary ladder's dated steps.
    'approver_change', 'career_batch', 'career_batch_row', 'disciplinary_step',
}) | frozenset({
    # Attendance history import: the files loaded and the past days they wrote (a re-import replaces a day).
    'attendance_import_batch', 'imported_attendance_day',
    # Custom roles (AD-10): a company's roles, switched off rather than removed, and who holds them (an administrator
    # removes a holder; the audit log keeps who held what).
    'company_role', 'company_role_member',
    # Job architecture (AD-11): job families and the levels a job title is open to, edited by HR.
    'job_family', 'designation_level',
    # Sandwich leave exception dates (LV-1): HR adds them and removes one entered by mistake, as in Rigo.
    'leave_sandwich_exception',
    # Events and reasons catalogue (AD-13): HR edits each event type's settings and adds, switches off or removes
    # reasons; events keep their reason as text, so removing one leaves history intact.
    'career_event_type', 'career_event_reason',
})


def runtime_privileges(table: str) -> frozenset[str] | None:
    """The runtime role's table-level privileges on `table`, or None when nobody has decided yet."""
    if table in NARROWER:
        return NARROWER[table]
    return FULL_PRIVILEGES if table in FULL else None
