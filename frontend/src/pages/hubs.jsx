import { lazy } from 'react';
import { Hub } from '../components/Hub';

const TeamTodayPage = lazy(() => import('./manager/TeamTodayPage'));
const AttendanceSummaryPage = lazy(() => import('./manager/AttendanceSummaryPage'));
const ContractorsOverviewPage = lazy(() => import('./contractors/OverviewPage'));
const ContractorPaymentsPage = lazy(() => import('./contractors/PaymentsPage'));
const ContractorDirectoryPage = lazy(() => import('./contractors/DirectoryPage'));
const ContractRatesPage = lazy(() => import('./contractors/RatesPage'));
const ContractorReportsPage = lazy(() => import('./contractors/ReportsPage'));
const ExceptionsPage = lazy(() => import('./hr/ExceptionsPage'));
const OtSlipsPage = lazy(() => import('./hr/OtSlipsPage'));
const FixPunchPage = lazy(() => import('./manager/FixPunchPage'));
const RemoteCheckinsPage = lazy(() => import('./manager/RemoteCheckinsPage'));
const LeaveRequestsPage = lazy(() => import('./hr/LeaveRequestsPage'));
const TimeRequestsPage = lazy(() => import('./hr/TimeRequestsPage'));
const LeaveYearEndPage = lazy(() => import('./hr/LeaveYearEndPage'));
const TeamCalendarPage = lazy(() => import('./manager/TeamCalendarPage'));
const LeaveAdjustPage = lazy(() => import('./hr/LeaveAdjustPage'));
const CurrentLeaveBalancesPage = lazy(() => import('./hr/CurrentLeaveBalancesPage'));
const LeaveTypesPage = lazy(() => import('./hr/LeaveTypesPage'));
const SandwichExceptionsPage = lazy(() => import('./hr/SandwichExceptionsPage'));
const PayrollHubPage = lazy(() => import('./payroll/PayrollHubPage'));
const StructuresPage = lazy(() => import('./payroll/StructuresPage'));
const FestivalRulesPage = lazy(() => import('./payroll/FestivalRulesPage'));
const AssignmentsPage = lazy(() => import('./payroll/AssignmentsPage'));
const AllowanceRulesPage = lazy(() => import('./payroll/AllowanceRulesPage'));
const CostCentreTotalsPage = lazy(() => import('./payroll/CostCentreTotalsPage'));
const DeclarationsPage = lazy(() => import('./payroll/DeclarationsPage'));
const LoansPage = lazy(() => import('./payroll/LoansPage'));
const AccountingPage = lazy(() => import('./payroll/AccountingPage'));
const PayrollOptionsPage = lazy(() => import('./payroll/PayrollOptionsPage'));
const MyAdvancePage = lazy(() => import('./employee/MyAdvancePage'));
const SalaryJournalPage = lazy(() => import('./payroll/SalaryJournalPage'));
const RulesPage = lazy(() => import('./payroll/RulesPage'));
const PayrollReportsPage = lazy(() => import('./payroll/compliance/PayrollReportsPage'));
const OptimumCitPage = lazy(() => import('./payroll/compliance/OptimumCitPage'));
const OpeningBalancesPage = lazy(() => import('./payroll/compliance/OpeningBalancesPage'));
const HeldPayPage = lazy(() => import('./payroll/compliance/HeldPayPage'));
const PayrollOverviewPage = lazy(() => import('./payroll/PayrollOverviewPage'));
const PayChangesPage = lazy(() => import('./payroll/PayChangesPage'));
const BankTransfersPage = lazy(() => import('./payroll/compliance/BankTransfersPage'));
const AdditionalSsfPage = lazy(() => import('./payroll/AdditionalSsfPage'));
const EducationFeesPage = lazy(() => import('./payroll/EducationFeesPage'));
const ChildEducationPage = lazy(() => import('./payroll/ChildEducationPage'));
const PayMatrixPage = lazy(() => import('./payroll/PayMatrixPage'));
const ProjectPayPage = lazy(() => import('./payroll/ProjectPayPage'));
const NoShiftReportPage = lazy(() => import('./payroll/NoShiftReportPage'));
const SalaryAttendancePage = lazy(() => import('./payroll/SalaryAttendancePage'));
const LeaveTimeDashboardPage = lazy(() => import('./attendance/LeaveTimeDashboardPage'));
const SettingsPage = lazy(() => import('./hr/SettingsPage'));
const DataImportPage = lazy(() => import('./hr/DataImportPage'));
const PAY_IMPORT = ['pay', 'pay_history'];
const ShiftsPage = lazy(() => import('./hr/ShiftsPage'));
const HolidaysPage = lazy(() => import('./hr/HolidaysPage'));
const DevicesPage = lazy(() => import('./hr/DevicesPage'));
const UsersPage = lazy(() => import('./hr/UsersPage'));
const SetupPage = lazy(() => import('./hr/SetupPage'));
const ApprovalFlowsPage = lazy(() => import('./hr/ApprovalFlowsPage'));
const PrivacyRetentionPage = lazy(() => import('./hr/PrivacyRetentionPage'));
const SystemAccessPage = lazy(() => import('./hr/SystemAccessPage'));
const ChangeLogPage = lazy(() => import('./hr/ChangeLogPage'));
const ProfilePage = lazy(() => import('./employee/ProfilePage'));
const MyDataPage = lazy(() => import('./employee/MyDataPage'));
const MyTicketsPage = lazy(() => import('./helpdesk/MyTicketsPage'));
const MyGrievancesPage = lazy(() => import('./relations/MyGrievancesPage'));
const MyLeavingPage = lazy(() => import('./lifecycle/MyLeavingPage'));
const MyConductPage = lazy(() => import('./relations/MyConductPage'));
const MyDevicesPage = lazy(() => import('./relations/MyDevicesPage'));
const GrievancesAdminPage = lazy(() => import('./relations/GrievancesAdminPage'));
const DisciplinaryPage = lazy(() => import('./relations/DisciplinaryPage'));
const MilestonesPage = lazy(() => import('./relations/MilestonesPage'));
const TempAssignmentsPage = lazy(() => import('./relations/TempAssignmentsPage'));
const KyePage = lazy(() => import('./relations/KyePage'));
const RegisteredDevicesPage = lazy(() => import('./relations/RegisteredDevicesPage'));
const MyAttendancePage = lazy(() => import('./employee/MyAttendancePage'));
const MyOvertimePage = lazy(() => import('./employee/MyOvertimePage'));
const MyAllowancesPage = lazy(() => import('./employee/MyAllowancesPage'));
const MyOptionalHolidaysPage = lazy(() => import('./employee/MyOptionalHolidaysPage'));
const PayslipsPage = lazy(() => import('./employee/PayslipsPage'));
const EmployeesPage = lazy(() => import('./hr/EmployeesPage'));
const SecurityPage = lazy(() => import('./employee/SecurityPage'));
const AppearancePage = lazy(() => import('./employee/AppearancePage'));
const MyTaxPage = lazy(() => import('./employee/MyTaxPage'));
const MyTimesheetPage = lazy(() => import('./time/MyTimesheetPage'));
const TimesheetsReviewPage = lazy(() => import('./time/TimesheetsReviewPage'));
const ProjectsPage = lazy(() => import('./time/ProjectsPage'));
const FieldVisitsPage = lazy(() => import('./field/FieldVisitsPage'));
const MyFieldVisitsPage = lazy(() => import('./field/MyFieldVisitsPage'));
const RostersPage = lazy(() => import('./field/RostersPage'));
const RotationsPage = lazy(() => import('./field/RotationsPage'));
const MyRosterPage = lazy(() => import('./field/MyRosterPage'));
const MyKioskPage = lazy(() => import('./field/MyKioskPage'));
const KiosksPage = lazy(() => import('./field/KiosksPage'));
const LocationsPage = lazy(() => import('./field/LocationsPage'));
const PeopleDirectoryPage = lazy(() => import('./people/PeopleDirectoryPage'));
const OrgChartPage = lazy(() => import('./people/OrgChartPage'));
const OrgStructurePage = lazy(() => import('./people/OrgStructurePage'));
const ReportingPage = lazy(() => import('./people/ReportingPage'));
const HeadsPage = lazy(() => import('./people/HeadsPage'));
const WorkforceSetupPage = lazy(() => import('./people/WorkforceSetupPage'));
const ChangeRequestsPage = lazy(() => import('./people/ChangeRequestsPage'));
const EventsPage = lazy(() => import('./people/EventsPage'));
const MyDocumentsPage = lazy(() => import('./documents/MyDocumentsPage'));
const SharedDocumentsPage = lazy(() => import('./documents/SharedDocumentsPage'));
const DocumentsAdminPage = lazy(() => import('./documents/DocumentsAdminPage'));
const SigningPage = lazy(() => import('./documents/SigningPage'));
const MySignaturePage = lazy(() => import('./documents/MySignaturePage'));
const OnboardingPage = lazy(() => import('./lifecycle/OnboardingPage'));
const ExitsPage = lazy(() => import('./lifecycle/ExitsPage'));
const MyClaimsPage = lazy(() => import('./expenses/MyClaimsPage'));
const MyTravelPage = lazy(() => import('./expenses/MyTravelPage'));
const ClaimsReviewPage = lazy(() => import('./expenses/ClaimsReviewPage'));
const TravelReviewPage = lazy(() => import('./expenses/TravelReviewPage'));
const ExpensePoliciesPage = lazy(() => import('./expenses/ExpensePoliciesPage'));
const MyGoalsPage = lazy(() => import('./performance/MyGoalsPage'));
const MyReviewsPage = lazy(() => import('./performance/MyReviewsPage'));
const OneOnOnesPage = lazy(() => import('./performance/OneOnOnesPage'));
const MyLearningPage = lazy(() => import('./performance/MyLearningPage'));
const FeedbackPage = lazy(() => import('./performance/FeedbackPage'));
const TeamGoalsPage = lazy(() => import('./performance/TeamGoalsPage'));
const ReviewCyclesPage = lazy(() => import('./performance/ReviewCyclesPage'));
const LearningAdminPage = lazy(() => import('./performance/LearningAdminPage'));
const JobsPage = lazy(() => import('./hiring/JobsPage'));
const PipelinePage = lazy(() => import('./hiring/PipelinePage'));
const InterviewsPage = lazy(() => import('./hiring/InterviewsPage'));
const RequisitionsPage = lazy(() => import('./hiring/RequisitionsPage'));
const EngageFeedPage = lazy(() => import('./engage/EngageFeedPage'));
const SurveysPage = lazy(() => import('./engage/SurveysPage'));
const NoticesPage = lazy(() => import('./engage/NoticesPage'));
const AttendanceIssuesPage = lazy(() => import('./attendance-tools/AttendanceIssuesPage'));
const OvernightPage = lazy(() => import('./attendance-tools/OvernightPage'));
const AttendanceCheckPage = lazy(() => import('./attendance-tools/AttendanceCheckPage'));
const LatePenaltiesPage = lazy(() => import('./attendance-tools/LatePenaltiesPage'));
const RemoteFlexiPage = lazy(() => import('./attendance/RemoteFlexiPage'));
const AttendanceRulesPage = lazy(() => import('./attendance-tools/AttendanceRulesPage'));
const AttendanceUploadPage = lazy(() => import('./attendance-tools/AttendanceUploadPage'));
const PunchQuarantinePage = lazy(() => import('./attendance-tools/PunchQuarantinePage'));
const SuggestionsPage = lazy(() => import('./engage/SuggestionsPage'));
const PulsePage = lazy(() => import('./engage/PulsePage'));
const RecognitionPage = lazy(() => import('./engage/RecognitionPage'));
const FeaturesPage = lazy(() => import('./hr/FeaturesPage'));
const ReportsPage = lazy(() => import('./hr/ReportsPage'));
const ReportBuilderPage = lazy(() => import('./hr/ReportBuilderPage'));
const EducationReportPage = lazy(() => import('./people/EducationReportPage'));
const ExperienceReportPage = lazy(() => import('./people/ExperienceReportPage'));
const ReferencesReportPage = lazy(() => import('./people/ReferencesReportPage'));
const GroupOverviewPage = lazy(() => import('./group/GroupOverviewPage'));
const GroupPeoplePage = lazy(() => import('./group/GroupPeoplePage'));
const GroupReportsPage = lazy(() => import('./group/GroupReportsPage'));
const GroupCompaniesPage = lazy(() => import('./group/GroupCompaniesPage'));
const GroupAccessPage = lazy(() => import('./group/GroupAccessPage'));
const GroupTransfersPage = lazy(() => import('./group/GroupTransfersPage'));
const GroupPoliciesPage = lazy(() => import('./group/GroupPoliciesPage'));

/*
 * The hubs: which page each address shows. Titles, descriptions, sibling pages and who may open each page come from
 * lib/navigation (one source for the menu, the hubs and the route guards). The server checks every rule again.
 */

export function GroupHub() {
  return (
    <Hub
      pages={[
        { path: '/group', element: <GroupOverviewPage /> },
        { path: '/group/people', element: <GroupPeoplePage /> },
        { path: '/group/reports', element: <GroupReportsPage /> },
        { path: '/group/companies', element: <GroupCompaniesPage /> },
        { path: '/group/access', element: <GroupAccessPage /> },
        { path: '/group/transfers', element: <GroupTransfersPage /> },
        { path: '/group/policies', element: <GroupPoliciesPage /> },
      ]}
    />
  );
}

export function ReportsHub() {
  return (
    <Hub
      pages={[
        { path: '/reports', element: <ReportsPage /> },
        { path: '/reports/builder', element: <ReportBuilderPage /> },
        { path: '/reports/education', element: <EducationReportPage /> },
        { path: '/reports/experience', element: <ExperienceReportPage /> },
        { path: '/reports/references', element: <ReferencesReportPage /> },
      ]}
    />
  );
}

export function AttendanceHub() {
  return (
    <Hub
      pages={[
        { path: '/attendance', element: <TeamTodayPage /> },
        { path: '/attendance/summary', element: <AttendanceSummaryPage /> },
        { path: '/attendance/dashboard', element: <LeaveTimeDashboardPage /> },
        { path: '/attendance/from-home', element: <RemoteCheckinsPage /> },
        { path: '/attendance/exceptions', element: <ExceptionsPage /> },
        { path: '/attendance/time-requests', element: <TimeRequestsPage /> },
        { path: '/attendance/overtime', element: <OtSlipsPage /> },
        { path: '/attendance/timesheets', element: <TimesheetsReviewPage /> },
        { path: '/attendance/rosters', element: <RostersPage /> },
        { path: '/attendance/rotations', element: <RotationsPage /> },
        { path: '/attendance/visits', element: <FieldVisitsPage /> },
        { path: '/attendance/projects', element: <ProjectsPage /> },
        { path: '/attendance/kiosks', element: <KiosksPage /> },
        { path: '/attendance/issues', element: <AttendanceIssuesPage /> },
        { path: '/attendance/overnight', element: <OvernightPage /> },
        { path: '/attendance/check', element: <AttendanceCheckPage /> },
        { path: '/attendance/penalties', element: <LatePenaltiesPage /> },
        { path: '/attendance/remote', element: <RemoteFlexiPage /> },
        { path: '/attendance/rules', element: <AttendanceRulesPage /> },
        { path: '/attendance/upload', element: <AttendanceUploadPage /> },
        { path: '/attendance/fix', element: <FixPunchPage /> },
        { path: '/attendance/quarantine', element: <PunchQuarantinePage /> },
      ]}
    />
  );
}

export function LeaveHub() {
  return (
    <Hub
      pages={[
        { path: '/leave', element: <TeamCalendarPage /> },
        { path: '/leave/balances', element: <LeaveAdjustPage /> },
        { path: '/leave/current-balances', element: <CurrentLeaveBalancesPage /> },
        { path: '/leave/policies', element: <LeaveTypesPage /> },
        { path: '/leave/history', element: <LeaveRequestsPage /> },
        { path: '/leave/year-end', element: <LeaveYearEndPage /> },
        { path: '/leave/sandwich-exceptions', element: <SandwichExceptionsPage /> },
      ]}
    />
  );
}

export function PayrollHub() {
  return (
    <Hub
      pages={[
        { path: '/payroll', element: <PayrollHubPage /> },
        { path: '/payroll/overview', element: <PayrollOverviewPage /> },
        { path: '/payroll/structures', element: <StructuresPage /> },
        { path: '/payroll/festival', element: <FestivalRulesPage /> },
        { path: '/payroll/assignments', element: <AssignmentsPage /> },
        { path: '/payroll/pay-changes', element: <PayChangesPage /> },
        { path: '/payroll/import', element: <DataImportPage only={PAY_IMPORT} /> },
        { path: '/payroll/allowances', element: <AllowanceRulesPage /> },
        { path: '/payroll/cost-centres', element: <CostCentreTotalsPage /> },
        { path: '/payroll/declarations', element: <DeclarationsPage /> },
        { path: '/payroll/loans', element: <LoansPage /> },
        { path: '/payroll/reports', element: <PayrollReportsPage /> },
        { path: '/payroll/reports/journal', element: <SalaryJournalPage /> },
        { path: '/payroll/accounting', element: <AccountingPage /> },
        { path: '/payroll/options', element: <PayrollOptionsPage /> },
        { path: '/payroll/optimum-cit', element: <OptimumCitPage /> },
        { path: '/payroll/held-pay', element: <HeldPayPage /> },
        { path: '/payroll/bank-transfers', element: <BankTransfersPage /> },
        { path: '/payroll/ssf-additional', element: <AdditionalSsfPage /> },
        { path: '/payroll/education-fees', element: <EducationFeesPage /> },
        { path: '/payroll/child-education', element: <ChildEducationPage /> },
        { path: '/payroll/pay-matrix', element: <PayMatrixPage /> },
        { path: '/payroll/project-pay', element: <ProjectPayPage /> },
        { path: '/payroll/no-shift', element: <NoShiftReportPage /> },
        { path: '/payroll/salary-attendance', element: <SalaryAttendancePage /> },
        { path: '/payroll/opening-balances', element: <OpeningBalancesPage /> },
        { path: '/payroll/rules', element: <RulesPage /> },
      ]}
    />
  );
}

export function SettingsHub() {
  return (
    <Hub
      pages={[
        { path: '/settings', element: <SettingsPage /> },
        { path: '/settings/shifts', element: <ShiftsPage /> },
        { path: '/settings/holidays', element: <HolidaysPage /> },
        { path: '/settings/devices', element: <DevicesPage /> },
        { path: '/settings/locations', element: <LocationsPage /> },
        { path: '/settings/users', element: <UsersPage /> },
        { path: '/settings/approvals', element: <ApprovalFlowsPage /> },
        { path: '/settings/features', element: <FeaturesPage /> },
        { path: '/settings/setup', element: <SetupPage /> },
        { path: '/settings/data-import', element: <DataImportPage /> },
        { path: '/settings/privacy', element: <PrivacyRetentionPage /> },
        { path: '/settings/system-access', element: <SystemAccessPage /> },
        { path: '/settings/change-log', element: <ChangeLogPage /> },
      ]}
    />
  );
}

export function ProfileHub() {
  return (
    <Hub
      pages={[
        { path: '/me/profile', element: <ProfilePage /> },
        { path: '/me/profile/documents', element: <MyDocumentsPage /> },
        { path: '/me/profile/documents/shared', element: <SharedDocumentsPage /> },
        { path: '/me/profile/sign', element: <SigningPage /> },
        { path: '/me/profile/signature', element: <MySignaturePage /> },
        { path: '/me/profile/security', element: <SecurityPage /> },
        { path: '/me/profile/appearance', element: <AppearancePage /> },
        { path: '/me/profile/conduct', element: <MyConductPage /> },
        { path: '/me/profile/privacy', element: <MyDataPage /> },
      ]}
    />
  );
}

export function MyAttendanceHub() {
  return (
    <Hub
      pages={[
        { path: '/me/attendance', element: <MyAttendancePage /> },
        { path: '/me/attendance/roster', element: <MyRosterPage /> },
        { path: '/me/attendance/holidays', element: <MyOptionalHolidaysPage /> },
        { path: '/me/attendance/overtime', element: <MyOvertimePage /> },
        { path: '/me/attendance/visits', element: <MyFieldVisitsPage /> },
        { path: '/me/attendance/kiosk', element: <MyKioskPage /> },
        { path: '/me/attendance/devices', element: <MyDevicesPage /> },
      ]}
    />
  );
}

export function MyPayHub() {
  return (
    <Hub
      pages={[
        { path: '/me/payslips', element: <PayslipsPage /> },
        { path: '/me/payslips/tax', element: <MyTaxPage /> },
        { path: '/me/payslips/advance', element: <MyAdvancePage /> },
        { path: '/me/payslips/allowances', element: <MyAllowancesPage /> },
      ]}
    />
  );
}

export function MyClaimsHub() {
  return (
    <Hub
      pages={[
        { path: '/me/claims', element: <MyClaimsPage /> },
        { path: '/me/claims/travel', element: <MyTravelPage /> },
      ]}
    />
  );
}

export function GrowthHub() {
  return (
    <Hub
      pages={[
        { path: '/me/growth', element: <MyGoalsPage /> },
        { path: '/me/growth/reviews', element: <MyReviewsPage /> },
        { path: '/me/growth/one-on-ones', element: <OneOnOnesPage /> },
        { path: '/me/growth/feedback', element: <FeedbackPage /> },
        { path: '/me/growth/learning', element: <MyLearningPage /> },
      ]}
    />
  );
}

export function TimesheetHub() {
  return <Hub pages={[{ path: '/me/timesheet', element: <MyTimesheetPage /> }]} />;
}

export function PeopleHub() {
  return (
    <Hub
      pages={[
        { path: '/people', element: <PeopleDirectoryPage /> },
        { path: '/people/org-chart', element: <OrgChartPage /> },
      ]}
    />
  );
}

export function EngageHub() {
  return (
    <Hub
      pages={[
        { path: '/engage', element: <EngageFeedPage /> },
        { path: '/engage/notices', element: <NoticesPage /> },
        { path: '/engage/surveys', element: <SurveysPage /> },
        { path: '/engage/pulse', element: <PulsePage /> },
        { path: '/engage/recognition', element: <RecognitionPage /> },
        { path: '/engage/suggestions', element: <SuggestionsPage /> },
      ]}
    />
  );
}

/** Addresses of the Employees hub; App registers each one explicitly so they win over /employees/:id. */
export const EMPLOYEES_HUB_PATHS = [
  '/employees',
  '/employees/structure',
  '/employees/reporting',
  '/employees/heads',
  '/employees/workforce',
  '/employees/onboarding',
  '/employees/exits',
  '/employees/documents',
  '/employees/events',
  '/employees/requests',
];

export function EmployeesHub() {
  return (
    <Hub
      pages={[
        { path: '/employees', element: <EmployeesPage /> },
        { path: '/employees/structure', element: <OrgStructurePage /> },
        { path: '/employees/reporting', element: <ReportingPage /> },
        { path: '/employees/heads', element: <HeadsPage /> },
        { path: '/employees/workforce', element: <WorkforceSetupPage /> },
        { path: '/employees/onboarding', element: <OnboardingPage /> },
        { path: '/employees/exits', element: <ExitsPage /> },
        { path: '/employees/documents', element: <DocumentsAdminPage /> },
        { path: '/employees/events', element: <EventsPage /> },
        { path: '/employees/requests', element: <ChangeRequestsPage /> },
      ]}
    />
  );
}

export function ContractorsHub() {
  return (
    <Hub
      pages={[
        { path: '/contractors', element: <ContractorsOverviewPage /> },
        { path: '/contractors/payments', element: <ContractorPaymentsPage /> },
        { path: '/contractors/reports', element: <ContractorReportsPage /> },
        { path: '/contractors/directory', element: <ContractorDirectoryPage /> },
        { path: '/contractors/rates', element: <ContractRatesPage /> },
      ]}
    />
  );
}

export function ExpensesHub() {
  return (
    <Hub
      pages={[
        { path: '/expenses', element: <ClaimsReviewPage /> },
        { path: '/expenses/travel', element: <TravelReviewPage /> },
        { path: '/expenses/policies', element: <ExpensePoliciesPage /> },
      ]}
    />
  );
}

export function PerformanceHub() {
  return (
    <Hub
      pages={[
        { path: '/performance', element: <TeamGoalsPage /> },
        { path: '/performance/reviews', element: <ReviewCyclesPage /> },
        { path: '/performance/learning', element: <LearningAdminPage /> },
      ]}
    />
  );
}

export function HiringHub() {
  return (
    <Hub
      pages={[
        { path: '/hiring', element: <JobsPage /> },
        { path: '/hiring/pipeline', element: <PipelinePage /> },
        { path: '/hiring/interviews', element: <InterviewsPage /> },
        { path: '/hiring/requisitions', element: <RequisitionsPage /> },
      ]}
    />
  );
}

export function HelpHub() {
  return (
    <Hub
      pages={[
        { path: '/me/help', element: <MyTicketsPage /> },
        { path: '/me/help/grievances', element: <MyGrievancesPage /> },
        { path: '/me/help/leaving', element: <MyLeavingPage /> },
      ]}
    />
  );
}

export function RelationsHub() {
  return (
    <Hub
      pages={[
        { path: '/relations', element: <GrievancesAdminPage /> },
        { path: '/relations/disciplinary', element: <DisciplinaryPage /> },
        { path: '/relations/milestones', element: <MilestonesPage /> },
        { path: '/relations/assignments', element: <TempAssignmentsPage /> },
        { path: '/relations/kye', element: <KyePage /> },
        { path: '/relations/devices', element: <RegisteredDevicesPage /> },
      ]}
    />
  );
}
