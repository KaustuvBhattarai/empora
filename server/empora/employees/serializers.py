"""
Request contracts of the employee master (the zod schemas of apps/api/src/modules/employees/routes.ts) as DRF
serializers. The TS schema does not trim these strings, so neither do the fields here.
"""
from __future__ import annotations

from rest_framework import serializers

from empora.core.validation import IsoDateField
from empora.db.models import Employee, EmployeeAssignment
from empora.people.serializers import PAN_RE, PatternField, raw_text

EMPLOYMENT_TYPES = tuple(EmployeeAssignment.EmploymentType.values)


def _opt(n: int, **kw) -> serializers.CharField:
    """An optional text field that may be cleared: an empty string and null both clear it (service.clean_body)."""
    return raw_text(n, required=False, allow_null=True, **kw)


def _pan(**kw) -> PatternField:
    return PatternField(PAN_RE, error_messages={'invalid': 'PAN must be 9 digits'}, trim_whitespace=False, **kw)


class EmployeeIn(serializers.Serializer):
    """POST /employees (and, with partial=True, PATCH /employees/:id). Optional fields can be cleared with null (or an
    empty string for text): the edit form sends only what changed."""
    empCode = raw_text(32, min_length=1)
    nameEn = raw_text(120, min_length=1)
    nameNe = _opt(120)
    gender = serializers.ChoiceField(Employee.Gender.values, required=False, allow_null=True, allow_blank=True)
    dob = IsoDateField(required=False, allow_null=True)
    # The tax status (single or couple); civilStatus is the marital status in Rigo's five words (CH-10).
    maritalStatus = serializers.ChoiceField(Employee.MaritalStatus.values, required=False, allow_null=True, allow_blank=True)
    civilStatus = serializers.ChoiceField(Employee.CivilStatus.values, required=False, allow_null=True, allow_blank=True)
    joinDate = IsoDateField(required=False, allow_null=True)
    exitDate = IsoDateField(required=False, allow_null=True)
    designation = _opt(120)
    grade = _opt(40)
    phone = _opt(30)
    email = serializers.EmailField(required=False, trim_whitespace=False, allow_null=True, allow_blank=True)
    otEligible = serializers.BooleanField(required=False)
    workFromHome = serializers.BooleanField(required=False)
    weeklyOffDays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False)
    regime = serializers.ChoiceField(Employee.Regime.values, required=False)
    ssfId = _opt(20)
    pfId = _opt(40)
    citId = _opt(40)
    pan = _pan(required=False)
    bankCode = _opt(80)            # the bank as Rigo names it, e.g. "Himalayan Bank Limited"
    bankBranch = _opt(80)
    bankAccount = raw_text(40, min_length=4, required=False)
    isResident = serializers.BooleanField(required=False)
    remoteAreaClass = serializers.ChoiceField(Employee.RemoteAreaClass.values, required=False, allow_null=True)
    disability = serializers.BooleanField(required=False)
    festivalMonth = serializers.IntegerField(min_value=1, max_value=12, required=False, allow_null=True)
    probationEnd = IsoDateField(required=False, allow_null=True)
    # Group structure and the second employee number (plain fields with field history, not career events).
    altCode = _opt(32)
    businessUnit = _opt(120)
    cluster = _opt(80)
    workLocation = _opt(120)
    jobLevel = _opt(120)
    jobLevelSince = IsoDateField(required=False, allow_null=True)
    functionalTitle = _opt(120)
    # Rigo's Account & Codes fields: the payment mode (Bank Deposit or Cash) and the CIT code, amount and rate.
    payMode = serializers.ChoiceField(Employee.PayMode.values, required=False, allow_null=True, allow_blank=True)
    citCode = _opt(40)
    citAmount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True)
    citRate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False, allow_null=True)
    contractEnd = IsoDateField(required=False, allow_null=True)
    # Add Employee as Rigo has it (CH-2): how they were hired and the appointment letter; the contacts.
    hiringMethod = serializers.ChoiceField(Employee.HiringMethod.values, required=False, allow_null=True, allow_blank=True)
    hiringReference = _opt(120)
    appointmentLetterNo = _opt(60)
    appointmentLetterDate = IsoDateField(required=False, allow_null=True)
    personalEmail = serializers.EmailField(required=False, trim_whitespace=False, allow_null=True, allow_blank=True)
    personalPhone = _opt(30)
    workPhone = _opt(30)
    workExtension = _opt(10)
    workMobile = _opt(30)
    # Only when the employee is added: the parents go to Family and the photo to the profile; both are edited there.
    fatherName = _opt(120)
    motherName = _opt(120)
    photoFileId = serializers.UUIDField(required=False, allow_null=True)
    # Placement is set when the employee is added; afterwards it changes through career events (service.update_employee).
    workerCategoryId = serializers.UUIDField(required=False, allow_null=True)
    branchId = serializers.UUIDField(required=False, allow_null=True)
    orgUnitId = serializers.UUIDField(required=False, allow_null=True)
    managerId = serializers.UUIDField(required=False, allow_null=True)
    employmentType = serializers.ChoiceField(EMPLOYMENT_TYPES, required=False)
    # null ends the current shift from today.
    shiftId = serializers.UUIDField(required=False, allow_null=True)


class EmployeeListQuery(serializers.Serializer):
    # 'retired': people who left by retirement (Rigo's State filter); they are among 'exited' too.
    status = serializers.ChoiceField((*Employee.Status.values, 'retired'), required=False)
    search = _opt(100)
    # Rigo's filters (CH-4). Text values match whole, ignoring case; the job status, outsourced company and region
    # (the province of the branch) are today's placement, or the last one of someone who has left.
    jobLevel = _opt(120)
    designation = _opt(120)
    # Job architecture (AD-11): the job family of the person's title, and people whose level is not one of their
    # title's levels.
    jobFamilyId = serializers.UUIDField(required=False)
    levelMismatch = serializers.BooleanField(required=False)
    workerCategoryId = serializers.UUIDField(required=False)
    # The job statuses that are not a worker category (CH-21): no category and the probation period running, or neither.
    jobStatus = serializers.ChoiceField(('probation', 'unset'), required=False)
    businessUnit = _opt(120)
    workLocation = _opt(120)
    province = _opt(40)
    cluster = _opt(80)
    contractorId = serializers.UUIDField(required=False)
    functionalTitle = _opt(120)
    gender = serializers.ChoiceField(Employee.Gender.values, required=False)
    civilStatus = serializers.ChoiceField(Employee.CivilStatus.values, required=False)
    # The download's columns, comma-separated keys of service.EXPORT_COLUMNS (all of them when not given).
    columns = _opt(600)
    branchId = serializers.UUIDField(required=False)
    pan = _pan(required=False)
    # The people behind an Insights number (audit 03 §4): a department with the units below it, and join and exit
    # dates, read exactly as Insights counts them (service.with_placement_and_dates).
    orgUnitId = serializers.UUIDField(required=False)
    # Only the department itself, not the units below it (an Insights department bar counts each unit on its own).
    orgUnitOnly = serializers.BooleanField(required=False)
    joinedFrom = IsoDateField(required=False)
    joinedTo = IsoDateField(required=False)
    exitedFrom = IsoDateField(required=False)
    exitedTo = IsoDateField(required=False)
    # On the books on that day: joined by then and not yet left (Insights' headcount at a month end).
    activeOn = IsoDateField(required=False)
    # The employees page (UX-008, PERF-004): one page, sorted by a column, with the total. Without `page` the whole list
    # comes back as before, which the pickers that load everyone once rely on.
    page = serializers.IntegerField(required=False, min_value=1, max_value=1_000_000)
    pageSize = serializers.IntegerField(required=False, min_value=1, max_value=200)
    sort = serializers.ChoiceField(('code', 'name', 'joined', 'left', 'status'), required=False)
    order = serializers.ChoiceField(('asc', 'desc'), required=False)
    # The filtered list as a CSV download, streamed and audited.
    format = serializers.ChoiceField(('csv',), required=False)

    def validate(self, attrs):
        for a, b in (('joinedFrom', 'joinedTo'), ('exitedFrom', 'exitedTo')):
            if attrs.get(a) and attrs.get(b) and attrs[a] > attrs[b]:
                raise serializers.ValidationError({b: 'the end date is before the start date'})
        return attrs
