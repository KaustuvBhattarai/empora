import { lazy } from 'react';
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { Layout } from './components/Layout';
import { PageLoader } from './components/feedback';
import { RequireRole } from './auth/RequireRole';
import { RouteGuard } from './auth/RouteGuard';
import { useAuth } from './auth/AuthProvider';
import { FeaturesProvider, useFeatures } from './lib/features';
import { landingPath } from './lib/navigation';
import { useAccess } from './lib/useAccess';
import { CompaniesProvider, useCompanies } from './auth/CompaniesProvider';
import {
  AttendanceHub,
  EMPLOYEES_HUB_PATHS,
  EmployeesHub,
  EngageHub,
  ExpensesHub,
  GroupHub,
  GrowthHub,
  HiringHub,
  LeaveHub,
  MyAttendanceHub,
  MyClaimsHub,
  MyPayHub,
  PayrollHub,
  ContractorsHub,
  PeopleHub,
  HelpHub,
  RelationsHub,
  PerformanceHub,
  ProfileHub,
  ReportsHub,
  SettingsHub,
  TimesheetHub,
} from './pages/hubs';

const LoginPage = lazy(() => import('./pages/LoginPage'));
const PlannedPage = lazy(() => import('./pages/planned/PlannedPage'));
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'));
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'));
const ChangePasswordPage = lazy(() => import('./pages/ChangePasswordPage'));
const TwoStepSetupPage = lazy(() => import('./pages/employee/TwoStepSetupPage'));
const SelfOnboardingPage = lazy(() => import('./pages/onboarding/SelfOnboardingPage'));
const HomePage = lazy(() => import('./pages/employee/HomePage'));
const LeavePage = lazy(() => import('./pages/employee/LeavePage'));
const MyTeamPage = lazy(() => import('./pages/people/MyTeamPage'));
const PayslipDetailPage = lazy(() => import('./pages/employee/PayslipDetailPage'));
const NotificationsPage = lazy(() => import('./pages/employee/NotificationsPage'));
const ApprovalsPage = lazy(() => import('./pages/manager/ApprovalsPage'));
// Grievances stay reachable when the help desk is switched off (SEC-C-06): a statutory channel, not a help desk add-on.
const DashboardPage = lazy(() => import('./pages/hr/DashboardPage'));
const EmployeeDetailPage = lazy(() => import('./pages/hr/EmployeeDetailPage'));

const RunWizardPage = lazy(() => import('./pages/payroll/RunWizardPage'));
const MassIncrementPage = lazy(() => import('./pages/payroll/MassIncrementPage'));
const ArrearReviewPage = lazy(() => import('./pages/payroll/ArrearReviewPage'));
const ContractorPaymentDetailPage = lazy(() => import('./pages/contractors/PaymentDetailPage'));
const HelpdeskPage = lazy(() => import('./pages/helpdesk/HelpdeskPage'));
const InsightsPage = lazy(() => import('./pages/insights/InsightsPage'));
const CareersPage = lazy(() => import('./pages/hiring/CareersPage'));
const KioskPage = lazy(() => import('./pages/field/KioskPage'));
const TasksPage = lazy(() => import('./pages/tasks/TasksPage'));

/**
 * "/" is the landing page (lib/navigation landingPath): people with an employee record get their own day; everyone
 * else goes where their role's work is (HR the overview, an executive insights, payroll its pay runs, a manager the
 * approvals, …). Nobody lands on an empty state.
 */
function Home() {
  const { user } = useAuth();
  const { loading } = useCompanies();
  const { loaded } = useFeatures();
  const ctx = useAccess();
  if (user?.employeeId) return <HomePage />;
  if (loading || !loaded) return <PageLoader />;
  return <Navigate to={landingPath(ctx)} replace />;
}

/** A page behind the guard of its base address (lib/navigation ROUTE_GUARDS). */
const guard = (path, element) => <RouteGuard path={path}>{element}</RouteGuard>;

function EmployeeRedirect() {
  const { id } = useParams();
  return <Navigate to={`/employees/${id ?? ''}`} replace />;
}

/** The old HR signing page: Signing, in Waiting for others; its query (a copied ?doc=<id>) comes along. */
function SigningRedirect() {
  const { search, hash } = useLocation();
  const params = new URLSearchParams(search);
  if (!params.has('folder')) params.set('folder', 'waiting');
  return <Navigate to={`/me/profile/sign?${params}${hash}`} replace />;
}

/** Addresses from the earlier layout keep working. */
const LEGACY = [
  ['/hr/dashboard', '/overview'],
  ['/hr/employees', '/employees'],
  ['/manager/approvals', '/approvals'],
  ['/manager/team', '/attendance'],
  ['/hr/exceptions', '/attendance/exceptions'],
  ['/hr/ot-slips', '/attendance/overtime'],
  ['/manager/fix-punch', '/attendance/fix'],
  ['/manager/calendar', '/leave'],
  ['/hr/requests', '/leave/history'],
  ['/hr/leave-adjust', '/leave/balances'],
  ['/hr/leave-types', '/leave/policies'],
  ['/hr/reports', '/reports'],
  ['/hr/settings', '/settings'],
  ['/hr/shifts', '/settings/shifts'],
  ['/hr/holidays', '/settings/holidays'],
  ['/hr/devices', '/settings/devices'],
  ['/hr/users', '/settings/users'],
  ['/hr/setup', '/settings/setup'],
  ['/me/data', '/me/profile/privacy'],
];

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/careers/*" element={<CareersPage />} />
      <Route path="/kiosk" element={<KioskPage />} />
      <Route element={<RequireRole />}>
        <Route path="/change-password" element={<ChangePasswordPage />} />
        <Route path="/setup-two-step" element={<TwoStepSetupPage />} />
        <Route path="/onboarding" element={<SelfOnboardingPage />} />
        <Route
          element={
            <FeaturesProvider>
              <CompaniesProvider>
                <Layout />
              </CompaniesProvider>
            </FeaturesProvider>
          }
        >
          <Route path="/" element={<Home />} />
          <Route path="/me/attendance/*" element={guard('/me/attendance', <MyAttendanceHub />)} />
          <Route path="/me/timesheet" element={guard('/me/timesheet', <TimesheetHub />)} />
          <Route path="/me/claims/*" element={guard('/me/claims', <MyClaimsHub />)} />
          <Route path="/me/growth/*" element={guard('/me/growth', <GrowthHub />)} />
          <Route path="/me/leave" element={guard('/me/leave', <LeavePage />)} />
          <Route path="/me/team" element={guard('/me/team', <MyTeamPage />)} />
          <Route path="/me/payslips" element={guard('/me/payslips', <MyPayHub />)} />
          <Route path="/me/payslips/tax" element={guard('/me/payslips/tax', <MyPayHub />)} />
          <Route path="/me/payslips/advance" element={guard('/me/payslips/advance', <MyPayHub />)} />
          <Route path="/me/payslips/allowances" element={guard('/me/payslips/allowances', <MyPayHub />)} />
          {/* Grievances are a statutory channel, not a help desk add-on (SEC-C-06): open whatever the switch says. */}
          <Route path="/me/help/grievances" element={guard('/me/help/grievances', <HelpHub />)} />
          {/* Resigning belongs to the exits module, not the help desk (audit 04 §13 B8). */}
          <Route path="/me/help/leaving" element={guard('/me/help/leaving', <HelpHub />)} />
          <Route path="/me/help/*" element={guard('/me/help', <HelpHub />)} />
          <Route path="/tasks" element={guard('/tasks', <TasksPage />)} />
          <Route path="/tasks/:boardId" element={guard('/tasks', <TasksPage />)} />
          <Route path="/people/*" element={<PeopleHub />} />
          <Route path="/engage/*" element={<EngageHub />} />
          {/* HR opens any payslip here from the pay run, so this one is not limited to employees. */}
          <Route path="/me/payslips/:id" element={<PayslipDetailPage />} />
          <Route path="/me/notifications" element={<NotificationsPage />} />
          <Route path="/me/profile/*" element={<ProfileHub />} />
          {/* Anyone can be asked to approve (a named person or a group member in a flow); the inbox shows only their items. */}
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/group/*" element={guard('/group', <GroupHub />)} />
          <Route path="/attendance/*" element={guard('/attendance', <AttendanceHub />)} />
          <Route path="/leave/*" element={guard('/leave', <LeaveHub />)} />
          <Route path="/expenses/*" element={guard('/expenses', <ExpensesHub />)} />
          <Route path="/performance/*" element={guard('/performance', <PerformanceHub />)} />
          <Route path="/hiring/*" element={guard('/hiring', <HiringHub />)} />
          <Route path="/overview" element={guard('/overview', <DashboardPage />)} />
          {/* HR menu screens Empora does not have yet (lib/rigoNav): what each will do and which plan item builds it. */}
          <Route path="/planned/:id" element={guard('/planned', <PlannedPage />)} />
          <Route path="/insights" element={guard('/insights', <InsightsPage />)} />
          <Route path="/employees/signatures" element={<SigningRedirect />} />
          {EMPLOYEES_HUB_PATHS.map((p) => (
            <Route key={p} path={p} element={guard('/employees', <EmployeesHub />)} />
          ))}
          <Route path="/employees/:id" element={guard('/employees', <EmployeeDetailPage />)} />
          <Route path="/helpdesk" element={guard('/helpdesk', <HelpdeskPage />)} />
          <Route path="/relations/*" element={guard('/relations', <RelationsHub />)} />
          <Route path="/reports/builder" element={guard('/reports/builder', <ReportsHub />)} />
          <Route path="/reports/*" element={guard('/reports', <ReportsHub />)} />
          <Route path="/settings/*" element={guard('/settings', <SettingsHub />)} />
          <Route path="/payroll/runs/:id" element={guard('/payroll', <RunWizardPage />)} />
          <Route path="/payroll/runs/:id/arrears" element={guard('/payroll', <ArrearReviewPage />)} />
          <Route path="/payroll/pay-changes/mass/new" element={guard('/payroll', <MassIncrementPage />)} />
          <Route path="/payroll/pay-changes/mass/:id" element={guard('/payroll', <MassIncrementPage />)} />
          <Route path="/payroll/*" element={guard('/payroll', <PayrollHub />)} />
          <Route path="/contractors/payments/:id" element={guard('/contractors', <ContractorPaymentDetailPage />)} />
          <Route path="/contractors/*" element={guard('/contractors', <ContractorsHub />)} />
          <Route path="/hr/employees/:id" element={<EmployeeRedirect />} />
          {LEGACY.map(([from, to]) => (
            <Route key={from} path={from} element={<Navigate to={to} replace />} />
          ))}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Route>
    </Routes>
  );
}
