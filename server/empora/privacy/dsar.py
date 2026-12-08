"""
What the data-subject export (GET /api/v1/biometrics/dsar, devices.biometrics.dsar) holds beyond its original
sections: every table with a foreign key to the employee is either exported here (SECTIONS) or left out on purpose
(EXCLUDED, with the reason). tests/privacy/test_dsar.py fails, naming the table, when a migration adds a reference to
the employee that is in neither, so a new table cannot silently stay out of the export.

To cover a new table, add a Section: the export key, the model, the field that names the employee, and either the
fields to export or (default) every column except secrets. Columns that are never exported, whatever the section:
encrypted values (*_enc), hashes, tokens, secrets, signatures, raw device payloads, binary data, letter HTML, and
references to other people's accounts or records. To leave a table out, add "table.field" to EXCLUDED with the reason;
the export lists those reasons under notIncluded, so the person sees what is not in the file and why.

Tables that name the person's sign-in account in a `user` column follow the same rule: a Section through
'user__employee', or an entry in ACCOUNT_EXCLUDED with the reason (the test checks those too). Tables that also name
the employee are exported through that reference. Security records (sessions, PINs, badges, reset links) give the fact
and the dates, never a token, code or hash.

Encrypted narratives (grievance and disciplinary texts, profile change payloads) are not decrypted here: they may name
other people, and HR reviews them before sharing them on request. ID and bank numbers are in the profile section,
masked as on the profile page; HR can show them in full (audited).
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from django.db import models
from psycopg.types.range import Range

from empora.db.models import (SavedSignature, SignatureSigner, AdditionalResponsibility, AdvanceRequest, AllowanceRequest, AnnouncementAck, AppUser, ArrearsPaid,
                              AssetAssignment, AttendanceCarry, AttendanceReopen, BranchDeviceUser, CareerBatchRow, CareerEvent,
                              CitChangeRequest, CitPlan, Company, EducationFeeEntry, EmployeeAccess, EmployeeAttendanceRule,
                              EmployeeBackground, EmployeeFacility, EmployeeReference, EmployeeLicence, EmployeeOnboarding, EmployeePayProfile,
                              EmployeeProxy, EmployeeVehicle, ExitSettlement, FlexiSettlement, HeadAssignment, InsurancePolicy,
                              ImportedAttendanceDay, LatePenaltyLine, LeaveAdjustmentRequest, LeaveEncashment,
                              LeaveSandwichException, ManualAttendanceMonth, PayChangeBatchRow,
                              ProjectAllocation, RemoteAreaPosting, RemoteAssignment, SsfAdditional, SsfAdditionalRequest,
                              CompanyMembership, CrewMember, DeviceUserMap, DisciplinaryCase, Employee,
                              DonationEntry, EmployeeAssignment, EmployeeBadge, EmployeeConfirmation, EmployeeDocument,
                              EmployeeExit, EmployeeFieldHistory, EmployeeTempAssignment, EngageComment, EngagePref,
                              EngageReaction, ExpenseClaim, ExpensePayout, FieldVisit, Grievance, GroupMember,
                              HelpdeskTicket, HiringApplication, HolidayAdjustment, HolidayElection, IssuedLetter,
                              KioskCredential, Kudos, KudosRecipient, KyeResponse, LatePenalty, LetterRequest,
                              LifecycleCase, LifecycleTask, Loan, LocationAssignment, EmployeeLedgerCode, LrnEnrollment, MedicalCreditOpening,
                              MedicalExpense, OtSlip,
                              PasswordResetToken, PayrollHold, PayrollInput, PayrollOpeningBalance, PayStop, Payslip,
                              PayslipLine, PerfFeedback,
                              PerfGoal, PerfOneOnOne, PerfOneOnOneItem, PerfReview, PolicyAck, PolicyNudge,
                              ProbationReview, ProfileChangeRequest, PunchPhoto, PunchQuarantine, RegisteredDevice,
                              EmployeeWeeklyOff, HolidayGroupMember, Roster, SalaryAssignment, SalaryAssignmentHistory, SalaryAssignmentLine, Session, ShiftAssignment, ShiftSwap,
                              SignInPin, Suggestion,
                              SurveyResponse, TaxDeclaration, TaxDeclarationRequest, TimeEntry, Timesheet,
                              TimeProjectMember, TravelRequest, TravelSettlement, WorkBreak, WorkflowInstance)

#: Column names never exported, whatever the section.
_SECRET = re.compile(r'(_enc$|hash|token|secret|ciphertext|signature|fingerprint|^password$|nonce|^raw$|^image|^html$|'
                     r'^aad)')
#: References that are not exported as ids: other people (accounts, employees) and the company itself.
_PEOPLE = (Employee, AppUser, Company)


def _released_only(row: dict) -> dict:
    """A review's manager part is the employee's once it is released (performance/reviews.py)."""
    if row.get('released_at') is None:
        for k in ('manager_summary', 'manager_submitted_at', 'manager_score', 'recommendation', 'final_rating'):
            row.pop(k, None)
    return row


@dataclass(frozen=True)
class Section:
    key: str
    model: type[models.Model]
    #: The lookup naming the employee: a field of the model ('employee'), or a path through a parent ('payslip__employee').
    fk: str
    #: The values() to export; None means every column except secrets, people and the employee reference.
    fields: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    where: dict = field(default_factory=dict)
    post: Callable[[dict], dict] | None = None
    #: Values through a reference added to the default columns, e.g. a name next to its id.
    extra: tuple[str, ...] = ()

    def columns(self) -> list[str]:
        if self.fields is not None:
            return list(self.fields)
        out = []
        for f in self.model._meta.concrete_fields:
            if f.name == self.fk or f.name in self.exclude or isinstance(f, models.BinaryField) or _SECRET.search(f.column):
                continue
            if f.is_relation:
                if not issubclass(f.related_model, _PEOPLE):
                    out.append(f.attname)
            else:
                out.append(f.name)
        return out + list(self.extra)


S = Section
SECTIONS: tuple[Section, ...] = (
    # The person and the job
    S('account', AppUser, 'employee', exclude=('totp_last_step', 'failed_logins')),
    S('companyMemberships', CompanyMembership, 'employee'),
    # With the names of the worker category, cost centre and labour supplier. A supplier (contractor) is a company
    # record, so its PAN, licence and contacts stay out. Its name goes on the assignments it engages this employee
    # through: that is who they work for, which they already know. For a sole proprietor the name is a person's (the
    # borderline case); it still goes in, as it reaches only the people engaged through that supplier.
    S('jobAssignments', EmployeeAssignment, 'employee',
      extra=('worker_category__name_en', 'cost_centre__name_en', 'contractor__name')),
    S('crews', CrewMember, 'employee', fields=('crew_id', 'crew__code', 'crew__name', 'valid')),
    S('careerEvents', CareerEvent, 'employee'),
    S('confirmations', EmployeeConfirmation, 'employee'),
    S('temporaryAssignments', EmployeeTempAssignment, 'employee'),
    S('recordHistory', EmployeeFieldHistory, 'employee'),          # values were stored masked
    S('probationReviews', ProbationReview, 'employee'),
    S('exits', EmployeeExit, 'employee'),
    S('onboardingAndExitCases', LifecycleCase, 'employee'),
    S('onboardingAndExitTasks', LifecycleTask, 'employee'),
    S('documents', EmployeeDocument, 'employee'),                  # the list; files are downloaded in the app
    S('letters', IssuedLetter, 'employee'),
    S('letterRequests', LetterRequest, 'employee'),
    S('profileChangeRequests', ProfileChangeRequest, 'employee'),
    S('assets', AssetAssignment, 'employee'),
    # Records added with the Rigo parity work: education and training beyond education and experience, licences,
    # facilities and vehicles, head appointments, access to company systems, who may act for the person, the
    # self-onboarding steps, rows of mass career events, and remote-area postings.
    S('educationAndTraining', EmployeeBackground, 'employee'),
    S('references', EmployeeReference, 'employee'),              # RP-18: kept apart from educationAndTraining since 0300
    S('licences', EmployeeLicence, 'employee'),
    S('facilities', EmployeeFacility, 'employee'),
    S('vehicles', EmployeeVehicle, 'employee'),
    S('headAppointments', HeadAssignment, 'employee'),
    S('systemAccess', EmployeeAccess, 'employee'),
    S('accessAuthority', EmployeeProxy, 'employee'),             # who may act for the person, never the colleague's id
    S('selfOnboarding', EmployeeOnboarding, 'employee'),
    S('massCareerEvents', CareerBatchRow, 'employee'),
    S('remoteAreaPostings', RemoteAreaPosting, 'employee'),
    # Time and attendance
    S('shiftAssignments', ShiftAssignment, 'employee'),
    S('roster', Roster, 'employee'),
    # The person's own weekly off by date (LV-15) and the holiday groups that name them (LV-7).
    S('weeklyOffRules', EmployeeWeeklyOff, 'employee', fields=('effective_from', 'days', 'note')),
    S('holidayGroups', HolidayGroupMember, 'employee', fields=('group__name',)),
    # The optional holidays the employee takes (or took: withdrawn ones are kept), with the holiday's name and date.
    S('optionalHolidays', HolidayElection, 'employee',
      fields=('id', 'holiday_id', 'holiday__name_en', 'holiday__local_date', 'observance', 'created_at', 'withdrawn_at')),
    S('locations', LocationAssignment, 'employee'),
    # Terminal user numbers (per terminal, and branch-wide): the number the terminal shows for the person, not a
    # secret (models/workforce.py BranchDeviceUser); no hash is stored for them.
    S('terminalPins', DeviceUserMap, 'employee'),
    S('branchTerminalNumbers', BranchDeviceUser, 'employee', fields=('branch_id', 'device_user_pin', 'valid', 'created_at')),
    # Credentials: that they exist and when, never the hash, nor the badge's printed selector (half of the credential).
    S('kioskPin', KioskCredential, 'employee', fields=('updated_at', 'locked_until')),
    S('kioskBadges', EmployeeBadge, 'employee', fields=('id', 'issued_at', 'revoked_at')),
    S('signInPin', SignInPin, 'user__employee', fields=('issued_at', 'retired_at')),
    # The sign-in account. Sessions: when, from which address and browser, with or without two-step sign-in; never the
    # token. Password reset links: who asked (the person or HR) and when, never the token or the password fingerprint.
    S('signInSessions', Session, 'user__employee',
      fields=('created_at', 'last_seen_at', 'expires_at', 'revoked_at', 'two_factor', 'ip', 'user_agent')),
    S('passwordResets', PasswordResetToken, 'user__employee',
      fields=('purpose', 'created_at', 'expires_at', 'used_at', 'revoked_at')),
    S('groupRoles', GroupMember, 'user__employee', fields=('group_id', 'roles', 'created_at')),
    S('registeredDevices', RegisteredDevice, 'employee'),
    S('breaks', WorkBreak, 'employee'),
    S('fieldVisits', FieldVisit, 'employee'),
    S('punchPhotos', PunchPhoto, 'employee'),                      # when and how big; the photo is viewed in the app
    S('quarantinedPunches', PunchQuarantine, 'employee'),
    S('latePenalties', LatePenalty, 'employee'),
    S('latePenaltyCalculations', LatePenaltyLine, 'employee'),
    S('attendanceRules', EmployeeAttendanceRule, 'employee'),
    S('remoteWork', RemoteAssignment, 'employee'),
    S('manualAttendanceMonths', ManualAttendanceMonth, 'employee'),
    S('importedAttendanceDays', ImportedAttendanceDay, 'employee'),     # attendance history import
    S('flexiSettlements', FlexiSettlement, 'employee'),
    S('attendanceCarried', AttendanceCarry, 'employee'),
    S('attendanceReopened', AttendanceReopen, 'employee'),
    S('leaveAdjustmentRequests', LeaveAdjustmentRequest, 'employee'),
    S('leaveSandwichExceptions', LeaveSandwichException, 'employee'),
    S('leaveEncashments', LeaveEncashment, 'employee'),
    S('allowanceRequests', AllowanceRequest, 'employee'),
    S('overtimeSlips', OtSlip, 'employee'),
    S('shiftSwapsRequested', ShiftSwap, 'requester'),
    S('shiftSwapsAsked', ShiftSwap, 'colleague'),
    S('timeEntries', TimeEntry, 'employee'),
    S('projects', TimeProjectMember, 'employee'),
    S('timesheets', Timesheet, 'employee'),
    # Pay
    S('payslips', Payslip, 'employee'),
    S('payslipLines', PayslipLine, 'payslip__employee'),
    S('payrollInputs', PayrollInput, 'employee'),
    S('payrollHolds', PayrollHold, 'employee'),
    S('payrollOpeningBalances', PayrollOpeningBalance, 'employee'),
    # Holiday changes that reached a day or overtime payroll had locked, and how they were settled.
    S('holidayAdjustments', HolidayAdjustment, 'employee'),
    S('salaryAssignments', SalaryAssignment, 'employee'),
    S('salaryHistory', SalaryAssignmentHistory, 'employee'),
    S('salaryLines', SalaryAssignmentLine, 'employee'),           # heads given to the person alone (PS-8)
    S('payStops', PayStop, 'employee'),                           # pay stopped and resumed (PP-5)
    S('loans', Loan, 'employee'),
    S('advanceRequests', AdvanceRequest, 'employee'),
    # Accounts & Tax: the second bank account's number is encrypted and left out; its last four digits go in.
    S('payProfile', EmployeePayProfile, 'employee'),
    S('payChangeBatchRows', PayChangeBatchRow, 'employee'),
    S('arrearsPaid', ArrearsPaid, 'employee'),
    S('projectAllocations', ProjectAllocation, 'employee'),
    S('citPlans', CitPlan, 'employee'),
    S('citChangeRequests', CitChangeRequest, 'employee'),
    S('additionalSsf', SsfAdditional, 'employee'),
    S('additionalSsfRequests', SsfAdditionalRequest, 'employee'),
    S('educationFees', EducationFeeEntry, 'employee'),
    S('insurancePolicies', InsurancePolicy, 'employee'),
    S('exitSettlements', ExitSettlement, 'employee'),
    S('ledgerCodes', EmployeeLedgerCode, 'employee'),           # the person's sub-ledger code in the salary voucher
    S('taxDeclarations', TaxDeclaration, 'employee'),
    S('taxDeclarationRequests', TaxDeclarationRequest, 'employee'),
    # Tax credits and reliefs: medical expenses with the credit carried forward, and donations with HR's decision.
    S('medicalExpenses', MedicalExpense, 'employee', exclude=('created_by',)),
    S('medicalCreditOpenings', MedicalCreditOpening, 'employee', exclude=('updated_by',)),
    S('donations', DonationEntry, 'employee', exclude=('requested_by',)),
    S('expenseClaims', ExpenseClaim, 'employee'),
    S('expensePayouts', ExpensePayout, 'employee'),
    S('travelRequests', TravelRequest, 'employee'),
    S('travelSettlements', TravelSettlement, 'employee'),
    # Performance, learning, relations, engagement
    S('goals', PerfGoal, 'employee'),
    # Additional responsibilities sent to the employee; a draft is HR's until it is sent.
    S('additionalResponsibilities', AdditionalResponsibility, 'employee', where={'status': 'sent'}),
    # Suggestions sent with the person's name (an anonymous one keeps no sender and is not theirs to find).
    S('suggestionsSent', Suggestion, 'sender_employee',
      fields=('category', 'body', 'received_on', 'status', 'reply', 'replied_at')),
    S('oneOnOnes', PerfOneOnOne, 'employee', exclude=('manager_private_notes',)),
    S('oneOnOneItems', PerfOneOnOneItem, 'owner_employee'),
    S('reviews', PerfReview, 'employee', exclude=('calibration_reason',), post=_released_only),
    # Feedback about the employee, without the giver; notes the giver meant for the manager only are left out.
    S('feedbackReceived', PerfFeedback, 'subject_employee', fields=('id', 'status', 'prompt', 'body', 'created_at', 'given_at'),
      where={'private_to_manager': False}),
    S('learning', LrnEnrollment, 'employee'),
    S('helpdeskTickets', HelpdeskTicket, 'employee'),
    S('grievances', Grievance, 'employee', exclude=('excluded_user_ids',)),     # texts are encrypted: see the docstring
    S('disciplinaryCases', DisciplinaryCase, 'employee'),                       # likewise
    S('kyeResponses', KyeResponse, 'employee'),
    S('policyAcknowledgements', PolicyAck, 'employee'),
    S('policyReminders', PolicyNudge, 'employee'),
    S('kudosGiven', Kudos, 'giver_employee'),
    S('kudosReceived', KudosRecipient, 'employee', fields=('kudos_id', 'kudos__message', 'kudos__created_at')),
    S('engagementPreferences', EngagePref, 'employee'),
    S('announcementsAcknowledged', AnnouncementAck, 'user__employee', fields=('announcement_id', 'acked_at')),
    S('comments', EngageComment, 'user__employee', fields=('target_type', 'target_id', 'body', 'created_at', 'deleted_at')),
    S('reactions', EngageReaction, 'user__employee', fields=('target_type', 'target_id', 'emoji', 'created_at')),
    # Documents sent to the person to sign: which document, their part and what they did, from where and when; never
    # the signature images, the signed values or the approval signature (they are in the signed file itself).
    S('documentsToSign', SignatureSigner, 'employee',
      fields=('request_id', 'request__title', 'role', 'status', 'viewed_at', 'signed_at', 'declined_at', 'decline_reason',
              'ip', 'user_agent', 'consent')),
    # A saved signature: that one is kept and when; the image itself is encrypted and not put in the file.
    S('savedSignature', SavedSignature, 'user__employee', fields=('created_at', 'updated_at')),
    # Named surveys only: an anonymous survey's response has no employee (SEC-B-15).
    S('surveyResponses', SurveyResponse, 'employee', fields=('survey_id', 'survey__title', 'submitted_on')),
    S('hiringApplication', HiringApplication, 'hired_employee',
      exclude=('score', 'score_detail', 'knocked_out', 'rating', 'tags', 'cv_file')),
    S('approvals', WorkflowInstance, 'employee',
      fields=('id', 'object_type', 'object_id', 'state', 'current_step', 'created_at', 'completed_at')),
)

#: References to the employee that devices.biometrics.dsar exports itself (its original sections and the profile).
BUILT_IN: dict[str, str] = {
    'employee': 'employee', 'consent_record.employee': 'consents', 'biometric_template.employee': 'templates',
    'attendance_day.employee': 'attendance', 'punch_event.employee': 'punches', 'leave_ledger.employee': 'leaveLedger',
    'leave_request.employee': 'requests', 'regularisation_request.employee': 'requests', 'ot_request.employee': 'requests',
    'notification_outbox.employee': 'notifications', 'employee_education.employee': 'profile',
    'employee_emergency_contact.employee': 'profile', 'employee_family.employee': 'profile',
    'employee_experience.employee': 'profile',
}

#: References left out of the export on purpose, with the reason the export shows.
EXCLUDED: dict[str, str] = {
    'announcement.author_employee': 'Company announcements written in a work role; each shows its author in the app.',
    'branch.head_employee': 'Heading a branch is a company record; the job details show it.',
    'org_unit.head_employee': 'Heading a department is a company record; the job details show it.',
    'employee_assignment.manager': "The job records of the people this employee manages: theirs, not this employee's.",
    'hiring_job.hiring_manager': 'Job openings handled in a work role.',
    'hiring_offer.created_by_employee': 'Offers prepared for candidates: the candidates\' records.',
    'hiring_requisition.raised_by_employee': 'Requests to hire, raised in a work role.',
    'hiring_requisition.replacing_employee': 'A plan to fill the post: a company planning record.',
    'kiosk_qr_use.employee': 'One-time codes that stop a kiosk QR code being used twice, kept briefly; the punches are '
                             'under punches.',
    'kiosk_ticket_use.employee': 'One-time codes that stop a kiosk ticket being used twice, kept briefly; the punches are '
                                 'under punches.',
    'perf_feedback.giver_employee': 'Feedback this employee gave about colleagues: it is about them.',
    'perf_feedback.requester_employee': 'Who asked for feedback; the feedback is exported to the person it is about.',
    'perf_journal.employee': "A manager's private working notes (private to the author and HR); HR reviews them before "
                             'sharing them on request.',
    'perf_one_on_one.manager_employee': "Meetings where this employee is the manager: the other person's records.",
    'perf_review.manager_employee': "Reviews this employee wrote as a manager: the other person's records.",
    'perf_peer.reviewer_employee': 'Peer reviews this employee wrote about colleagues: about them.',
    'recompute_queue.employee': 'An internal queue of days waiting to be recalculated, kept for minutes.',
    'disciplinary_case.reported_by': 'Cases this employee reported about a colleague: the colleague\'s records.',
    'employee_proxy.proxy_employee': 'Acting for a colleague (access authority): an arrangement made in a work role; it '
                                     "is in the colleague's export.",
    'import_row.employee': 'Lines of a data import HR ran (the sheet as uploaded): the values they set are in the '
                           'employee record and its field history, which are exported.',
}


#: Tables naming the person's sign-in account (a `user` column) left out on purpose, with the reason the export shows.
#: registered_device, company_membership, notification_outbox and grievance also name the employee and are exported
#: through that reference.
ACCOUNT_EXCLUDED: dict[str, str] = {
    'login_challenge.user': 'Two-step sign-in steps: security material, valid for 5 minutes; the sessions they opened '
                            'are under signInSessions.',
    'user_recovery_code.user': 'Two-step recovery codes: security material, of which only hashes are kept.',
    'announcement_popup_seen.user': 'Which announcement pop-ups were already shown, so that they are not shown again.',
    'grievance_committee_member.user': 'Serving on the grievance committee: a work role.',
    'task_assignee.user': 'Tasks assigned in a work role: work records, shown in Tasks.',
    'task_board_member.user': 'Task boards shared in a work role: work records, shown in Tasks.',
    'task_comment.user': 'Comments on work tasks: work records, shown with each task.',
    'task_reminder_sent.user': 'Which task reminders were sent, so that none is sent twice.',
    'approver_delegate.user': 'Approval delegations: arrangements made in a work role.',
    'user_group_member.user': 'Approval groups: company records that route requests to approvers.',
    'company_role_member.user': 'Custom roles held (AD-10): access the company gives in a work role, shown on the Users '
                                'page and in the change log.',
}


def _jsonable(v):
    if isinstance(v, Range):
        return {'from': v.lower, 'to': v.upper, 'bounds': v.bounds} if not v.isempty else None
    return v


def covered() -> set[str]:
    """table.field of every direct reference to the employee this module or the built-in sections export."""
    return {f'{s.model._meta.db_table}.{s.fk}' for s in SECTIONS if '__' not in s.fk} | set(BUILT_IN)


def covered_accounts() -> set[str]:
    """table.user of every table exported through the person's sign-in account."""
    return {f'{s.model._meta.db_table}.user' for s in SECTIONS if s.fk == 'user__employee'}


def export(company_id: str, employee_id: str) -> dict:
    """Every section for one employee (already checked to be in the active company), oldest rows first."""
    out = {}
    for s in SECTIONS:
        qs = s.model.objects.for_company(company_id) if getattr(s.model, 'company_scope', None) else s.model.objects.all()
        rows = qs.filter(**{s.fk: employee_id}, **s.where).order_by('pk').values(*s.columns())
        out[s.key] = [s.post(r) if s.post else r for r in ({k: _jsonable(v) for k, v in row.items()} for row in rows)]
    return out


def not_included() -> list[dict]:
    return [{'record': k, 'why': v} for k, v in sorted({**EXCLUDED, **ACCOUNT_EXCLUDED}.items())]
