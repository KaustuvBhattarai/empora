import { Anchor, Button, Group, Paper, Stack, Table, Tabs, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconChevronRight, IconEye, IconFingerprint, IconLock, IconPencil, IconReceipt, IconTrash } from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { biometrics as bioApi, employees as empApi, leave as leaveApi, payroll as payApi } from '../../api';
import { people } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { BiometricConsentModal, CONSENT_METHOD } from '../../components/BiometricConsent';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeeForm } from '../../components/EmployeeForm';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd, fmtMoney, fmtTime, NPT_OFFSET_MIN, todayNpt } from '../../lib/format';
import { useFeatures } from '../../lib/features';
import { toast } from '../../lib/toast';
import { useCanOpen, useDocumentTitle } from '../../lib/useAccess';
import { RemoteAreaPostings } from '../payroll/RemoteAreaPostings';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { LeaveApplyForm } from '../employee/LeavePage';
import { EmployeeDocumentsTab } from '../documents/EmployeeDocumentsTab';
import { EmployeePay } from './pay/EmployeePay';
import { StopPaySheet } from '../payroll/compliance/StoppedPay';
import { EmployeePerformanceTab } from '../performance/EmployeePerformanceTab';
import { EmployeeJobTab } from '../people/EmployeeJobTab';
import { LifecycleSection } from '../lifecycle/LifecycleSection';
import { EmployeeRelationsSection } from '../../components/relations/EmployeeRelationsSection';
import { EmployeeProfilePanel } from '../../components/people/EmployeeProfilePanel';
import { FieldHistory } from '../../components/people/FieldHistory';
import { ProxyAccess } from '../../components/workforce/ProxyAccess';
import { AttendanceRulesCard } from '../../components/workforce/AttendanceRulesCard';
import { ShopFloorAccess } from '../../components/workforce/ShopFloorAccess';
import { WorkforcePanel } from '../../components/workforce/WorkforcePanel';
import { CareerStory } from '../../components/profile/CareerStory';
import { FactsCard } from '../../components/profile/Facts';
import { GlanceTiles } from '../../components/profile/GlanceTiles';
import { LeaveRings } from '../../components/profile/LeaveRings';
import { LeaveBalanceActions } from '../../components/leave/LeaveBalanceActions';
import { ProfileHero, ProfileHeroSkeleton, useRecordCrumbs } from '../../components/profile/ProfileHero';
import { ProfilePhoto } from '../../components/profile/ProfilePhoto';
import { AccountsTaxCard } from '../../components/pay/AccountsTaxCard';

const DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const EMPLOYMENT = { regular: 'Regular', work_based: 'Work-based', time_based: 'Time-based', casual: 'Casual', part_time: 'Part-time' };
const REGIME = { ssf: 'SSF', pf: 'PF and gratuity', none: 'None' };
// Shown when set: where the person sits in a group's structure, and a second employee number.
const GROUP_FIELDS = [
  ['job_level', 'Level'],
  ['functional_title', 'Functional title'],
  ['business_unit', 'Business unit'],
  ['cluster', 'Cluster'],
  ['work_location', 'Work location'],
  ['alt_code', 'Second employee number'],
];
// How many steps of the career the overview shows; the Career tab has them all.
const OVERVIEW_STEPS = 4;

/** Calendar date in Nepal time for an ISO instant. */
function nptDate(iso) {
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? iso : new Date(ms + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
}

/** Postgres daterange "[2026-01-01,2026-06-30)" becomes "1 Jan 2026 to 30 Jun 2026". */
function fmtRange(v) {
  const m = /^[[(]([\d-]*),([\d-]*)[\])]$/.exec(String(v ?? ''));
  if (!m) return String(v ?? '—');
  return `${m[1] ? fmtAd(m[1]) : 'Start'} to ${m[2] ? fmtAd(m[2]) : 'present'}`;
}

function humanize(v) {
  if (v === null || v === undefined || v === '') return '—';
  const s = String(v).replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** A quiet link-like button at the head of a card that opens another tab of the page. */
function TabLink({ children, onClick }) {
  return (
    <Button variant="subtle" size="compact-sm" rightSection={<IconChevronRight size={15} stroke={1.8} />} onClick={onClick}>
      {children}
    </Button>
  );
}

export default function EmployeeDetailPage() {
  const { id = '' } = useParams();
  const { hasRole } = useAuth();
  const canOpen = useCanOpen();
  const emp = useQuery(() => empApi.get(id), [id]);
  const card = useQuery(() => people.card(id), [id]);
  const career = useQuery(() => people.career(id), [id]);
  const balances = useQuery(() => leaveApi.balances(id), [id]);
  const assignments = useQuery(() => empApi.assignments(id), [id]);
  const audit = useQuery(() => empApi.audit(id), [id]);
  const templates = useQuery(() => bioApi.templates(id), [id]);
  const consents = useQuery(() => bioApi.consents(id), [id]);
  const notice = useQuery(() => bioApi.transparency(), []);
  const [paperConsent, setPaperConsent] = useState(false);
  const payslips = useQuery(() => payApi.payslips({ employeeId: id }), [id], { enabled: hasRole('hr') });
  const [sensitive, setSensitive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [shred, setShred] = useState(false);
  const [editing, setEditing] = useState(false);
  // The open tab is in the URL (?tab=career), so a link can open the career history; `careerStart` opens its recorder.
  const [{ tab }, setFilters] = useUrlFilters({ tab: 'overview' });
  const [careerStart, setCareerStart] = useState(null);
  // A suspension or leave of absence just recorded: offer to stop pay from its date (Rigo's Stop Payment).
  const [stopOffer, setStopOffer] = useState(null);
  const nav = useNavigate();
  const exitsOn = useFeatures().on('lifecycle');
  const perfOn = useFeatures().on('performance');
  const back = { to: '/employees', label: 'Employees' };
  const crumbs = useRecordCrumbs(back);
  const e = emp.data?.employee;
  useDocumentTitle(e?.name_en, [id]);
  // The photo is changed under the Profile tab; coming back from it, the hero picks up the new one.
  const lastTab = useRef(tab);
  useEffect(() => {
    if (lastTab.current === 'profile' && tab !== 'profile') void card.reload();
    lastTab.current = tab;
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps
  const today = todayNpt();
  const openTab = (t) => setFilters({ tab: t });
  const careerChanged = () => {
    void emp.reload();
    void assignments.reload();
    void career.reload();
  };

  if (emp.error)
    return (
      <>
        <PageHeader title="Employee not found" back={back} />
        <EmptyState title="We could not load this employee" hint={emp.error} />
      </>
    );
  if (!e) return <ProfileHeroSkeleton crumbs={crumbs} />;

  const person = card.data?.person;
  const manager =
    e.manager_id && e.manager_name ? (
      canOpen(`/employees/${e.manager_id}`) ? (
        <Anchor component={Link} to={`/employees/${e.manager_id}`} inherit>
          {e.manager_name}
        </Anchor>
      ) : (
        e.manager_name
      )
    ) : null;
  const details = [
    {
      key: 'job',
      title: 'Job',
      facts: [
        { label: 'Branch', value: e.branch_name },
        { label: 'Department', value: e.org_unit_name },
        { label: 'Reports to', value: manager },
        { label: 'Employment type', value: e.employment_type ? (EMPLOYMENT[e.employment_type] ?? humanize(e.employment_type)) : null },
        { label: 'Grade', value: e.grade },
        ...GROUP_FIELDS.filter(([k]) => e[k]).map(([k, label]) => ({
          key: k,
          label,
          value: k === 'job_level' && e.job_level_since ? `${e.job_level}, since ${fmtAd(e.job_level_since)}` : e[k],
        })),
        { label: 'Join date', value: <span className="num">{fmtAd(e.join_date)}</span> },
        { label: 'Probation ends', value: <span className="num">{fmtAd(e.probation_end)}</span> },
        { label: 'Exit date', value: <span className="num">{fmtAd(e.exit_date)}</span> },
      ],
    },
    {
      key: 'contact',
      title: 'Contact and personal',
      facts: [
        { label: 'Email', value: e.email, wide: true },
        { label: 'Phone', value: e.phone ? <span className="num">{e.phone}</span> : null },
        { label: 'Gender', value: humanize(e.gender) },
        // Personal and statutory fields come only to HR, payroll and the employee (SEC-A-18).
        ...('dob' in e ? [{ label: 'Date of birth', value: <span className="num">{fmtAd(e.dob)}</span> }] : []),
      ],
    },
    {
      key: 'time',
      title: 'Time and pay',
      facts: [
        { label: 'Weekly off', value: e.weekly_off_days.length ? e.weekly_off_days.map((d) => DAY_NAMES[d] ?? d).join(', ') : 'None' },
        { label: 'Overtime', value: e.ot_eligible ? 'Eligible' : 'Not eligible' },
        { label: 'Work from home', value: e.work_from_home ? 'Allowed' : 'Office only' },
        ...('regime' in e ? [{ label: 'Retirement scheme', value: REGIME[e.regime] ?? e.regime }] : []),
      ],
    },
  ];

  return (
    <div className="hj-pf">
      <ProfileHero
        employee={e}
        today={today}
        crumbs={crumbs}
        photo={<ProfilePhoto id={e.id} name={e.name_en} hasAvatar={!!person?.has_avatar} />}
        actions={
          <>
            {/* HR's payslip list for this person is the Pay tab: /me/payslips is the employee's own page (audit 04 §13 B7). */}
            {hasRole('hr') ? (
              <Button variant="default" leftSection={<IconReceipt size={16} stroke={1.6} />} onClick={() => openTab('pay')}>
                Payslips
              </Button>
            ) : null}
            <Button leftSection={<IconPencil size={16} stroke={1.6} />} onClick={() => setEditing(true)}>
              Edit profile
            </Button>
          </>
        }
      />
      <Tabs value={tab} onChange={(v) => setFilters({ tab: v ?? 'overview' })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="profile">Profile</Tabs.Tab>
          <Tabs.Tab value="career">Career</Tabs.Tab>
          {perfOn ? <Tabs.Tab value="performance">Performance</Tabs.Tab> : null}
          <Tabs.Tab value="job">Job description</Tabs.Tab>
          <Tabs.Tab value="leave">Leave</Tabs.Tab>
          <Tabs.Tab value="history">Employment history</Tabs.Tab>
          <Tabs.Tab value="workforce">Workforce</Tabs.Tab>
          <Tabs.Tab value="lifecycle">Lifecycle</Tabs.Tab>
          <Tabs.Tab value="relations">Relations</Tabs.Tab>
          <Tabs.Tab value="pay">Pay</Tabs.Tab>
          <Tabs.Tab value="documents">Documents</Tabs.Tab>
          <Tabs.Tab value="biometrics">Biometrics</Tabs.Tab>
          <Tabs.Tab value="changes">Change history</Tabs.Tab>
          <Tabs.Tab value="audit">Audit</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="lg">
          <div className="hj-pf">
            <GlanceTiles employeeId={id} employee={e} balances={balances} today={today} onLeave={() => openTab('leave')} />
            <LeaveRings
              className="hj-pf-rise"
              style={{ '--hj-pf-i': 5 }}
              balances={balances}
              action={<TabLink onClick={() => openTab('leave')}>Leave details</TabLink>}
            />
            <CareerStory
              className="hj-pf-rise"
              style={{ '--hj-pf-i': 6 }}
              employeeId={id}
              employee={e}
              events={career.data?.events}
              assignments={assignments.data?.assignments}
              loading={career.loading}
              error={career.error}
              today={today}
              limit={OVERVIEW_STEPS}
              action={<TabLink onClick={() => openTab('career')}>Full career</TabLink>}
            />
            <FactsCard className="hj-pf-rise" style={{ '--hj-pf-i': 7 }} title="Details" groups={details} />
            <section className="hj-pf-card hj-pf-rise" style={{ '--hj-pf-i': 8 }} aria-label="Sensitive fields">
              <Group justify="space-between" wrap="wrap" gap="md">
                <Group gap="md" wrap="nowrap" align="flex-start">
                  <IconLock size={20} stroke={1.6} color="var(--hj-muted)" style={{ flex: 'none', marginTop: 1 }} />
                  <div>
                    <Text fw={600} size="sm">
                      Sensitive fields
                    </Text>
                    <Text size="xs" c="dimmed">
                      PAN and bank account are encrypted. Revealing them is logged.
                    </Text>
                  </div>
                </Group>
                {sensitive ? (
                  <dl className="hj-pf-dl" style={{ flex: '1 1 320px', maxWidth: 480 }}>
                    <div>
                      <dt>PAN</dt>
                      <dd className="num">{sensitive.pan ?? '—'}</dd>
                    </div>
                    <div>
                      <dt>Bank account</dt>
                      <dd className="num">{sensitive.bankAccount ?? '—'}</dd>
                    </div>
                  </dl>
                ) : (
                  <Button
                    variant="default"
                    leftSection={<IconEye size={16} stroke={1.6} />}
                    onClick={async () => {
                      try {
                        setSensitive(await empApi.sensitive(id));
                      } catch (err) {
                        toast.err(err);
                      }
                    }}
                  >
                    Reveal
                  </Button>
                )}
              </Group>
            </section>
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="profile" pt="lg">
          <EmployeeProfilePanel employeeId={id} />
        </Tabs.Panel>
        <Tabs.Panel value="career" pt="lg">
          <CareerStory
            employeeId={id}
            employee={e}
            events={career.data?.events}
            assignments={assignments.data?.assignments}
            loading={career.loading}
            error={career.error}
            today={today}
            canEdit={hasRole('hr')}
            startWith={careerStart}
            onStarted={() => setCareerStart(null)}
            onChanged={careerChanged}
            onRecorded={(r) => {
              const ev = r?.event;
              if (ev && ['suspension', 'leave_of_absence'].includes(ev.kind) && canOpen('/payroll/held-pay'))
                setStopOffer({ employeeId: id, careerEventId: ev.id, category: ev.kind, from: ev.effective_date });
            }}
          />
          <StopPaySheet opened={!!stopOffer} initial={stopOffer} onClose={() => setStopOffer(null)} />
        </Tabs.Panel>
        {perfOn ? (
          <Tabs.Panel value="performance" pt="lg">
            {tab === 'performance' && id ? <EmployeePerformanceTab employeeId={id} /> : null}
          </Tabs.Panel>
        ) : null}
        <Tabs.Panel value="job" pt="lg">
          {tab === 'job' && id ? <EmployeeJobTab employeeId={id} /> : null}
        </Tabs.Panel>
        <Tabs.Panel value="changes" pt="lg">
          <FieldHistory employeeId={id} />
        </Tabs.Panel>

        <Tabs.Panel value="leave" pt="lg">
          <div className="hj-pf">
            <LeaveRings balances={balances} all />
            <div>
              <SectionTitle hint="Opening balance, accruals, carry-forward and adjustments, less what was taken, lapsed or encashed.">
                How each balance adds up
              </SectionTitle>
              <DataTable
                rows={balances.data?.balances ?? []}
                rowKey={(b) => b.leaveTypeId}
                loading={balances.loading}
                error={balances.error}
                emptyTitle="No leave balances"
                emptyHint="Balances appear once leave types are set up."
                columns={[
                  {
                    key: 'type',
                    header: 'Leave type',
                    render: (b) => (
                      <Text size="sm" fw={500}>
                        {b.nameEn}
                      </Text>
                    ),
                  },
                  {
                    key: 'available',
                    header: 'Available',
                    align: 'right',
                    render: (b) => (
                      <span className="num" style={{ whiteSpace: 'nowrap' }}>
                        {b.available.toFixed(1)} days
                      </span>
                    ),
                  },
                  {
                    key: 'explanation',
                    header: 'How it adds up',
                    render: (b) => (
                      <Text size="xs" c="dimmed">
                        {b.explanation}
                      </Text>
                    ),
                  },
                  {
                    key: 'act',
                    header: '',
                    align: 'right',
                    render: (b) => <LeaveBalanceActions employeeId={id} balance={b} canAdjust={canOpen('/leave/balances')} />,
                  },
                ]}
              />
            </div>
            <section className="hj-pf-card" aria-labelledby="pf-apply-leave">
              <div className="hj-pf-card-head">
                <div>
                  <h2 className="hj-pf-card-title" id="pf-apply-leave">
                    Apply on their behalf
                  </h2>
                  <p className="hj-pf-card-sub">Files a leave request for this employee.</p>
                </div>
              </div>
              <LeaveApplyForm
                employeeId={id}
                onDone={() => {
                  void balances.reload();
                }}
              />
            </section>
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="lg">
          <DataTable
            rows={assignments.data?.assignments ?? []}
            rowKey={(r) => String(r.valid)}
            loading={assignments.loading}
            error={assignments.error}
            emptyTitle="No employment history yet"
            emptyHint="Changes to branch, department, manager or employment type are recorded here."
            columns={[
              { key: 'valid', header: 'Period', render: (r) => <span className="num">{fmtRange(r.valid)}</span> },
              {
                key: 'employment_type',
                header: 'Type',
                render: (r) => EMPLOYMENT[String(r.employment_type)] ?? humanize(r.employment_type),
              },
              { key: 'branch', header: 'Branch', render: (r) => r.branch_name ?? '—' },
              { key: 'unit', header: 'Department', render: (r) => r.org_unit_name ?? '—' },
              { key: 'manager', header: 'Manager', render: (r) => r.manager_name ?? '—' },
            ]}
          />
        </Tabs.Panel>

        <Tabs.Panel value="workforce" pt="lg">
          <WorkforcePanel employeeId={id}>
            <ShopFloorAccess employeeId={id} />
            <ProxyAccess employeeId={id} />
            <AttendanceRulesCard employeeId={id} />
          </WorkforcePanel>
        </Tabs.Panel>
        <Tabs.Panel value="lifecycle" pt="lg">
          <LifecycleSection employeeId={id} />
        </Tabs.Panel>
        <Tabs.Panel value="relations" pt="lg">
          <EmployeeRelationsSection employeeId={id} />
        </Tabs.Panel>

        <Tabs.Panel value="pay" pt="lg">
          <Stack gap="md">
            {canOpen('/payroll/assignments') ? <AccountsTaxCard employeeId={id} /> : null}
            <Group gap="xs">
              {canOpen('/payroll/assignments') ? (
                <Button component={Link} to={`/payroll/assignments?employeeId=${id}`} variant="default">
                  Salary assignments
                </Button>
              ) : null}
              {canOpen('/payroll/loans') ? (
                <Button component={Link} to={`/payroll/loans?employeeId=${id}`} variant="default">
                  Loans
                </Button>
              ) : null}
            </Group>
            {canOpen('/payroll/assignments') ? <EmployeePay employeeId={id} /> : null}
            {canOpen('/payroll/reports') ? <RemoteAreaPostings employeeId={id} /> : null}
            <SectionTitle>Payslips</SectionTitle>
            <DataTable
              rows={payslips.data?.payslips ?? []}
              rowKey={(r) => r.id}
              loading={payslips.loading}
              error={payslips.error}
              emptyTitle="No payslips yet"
              emptyHint="Payslips appear here after a payroll run is calculated."
              columns={[
                {
                  key: 'p',
                  header: 'Month',
                  render: (r) => (
                    <Text size="sm" fw={500}>
                      {r.bs_year && r.bs_month ? bsMonthLabel(r.bs_year, r.bs_month) : '—'}
                      {r.run_type && r.run_type !== 'regular' ? (
                        <Text span size="xs" c="dimmed">
                          {' '}
                          {humanize(r.run_type)}
                        </Text>
                      ) : null}
                    </Text>
                  ),
                },
                { key: 'net', header: 'Net pay', align: 'right', render: (r) => <span className="num">{fmtMoney(r.net)}</span> },
                { key: 'pub', header: 'Status', render: (r) => <StatusBadge status={r.published_at ? 'published' : 'draft'} /> },
                {
                  key: 'open',
                  header: '',
                  align: 'right',
                  render: (r) =>
                    canOpen(`/me/payslips/${r.id}`) ? (
                      <Button component={Link} to={`/me/payslips/${r.id}`} size="xs" variant="subtle">
                        Open
                      </Button>
                    ) : null,
                },
              ]}
            />
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="documents" pt="lg">
          {id ? <EmployeeDocumentsTab employeeId={id} /> : null}
        </Tabs.Panel>

        <Tabs.Panel value="biometrics" pt="lg">
          <Stack gap="lg">
            <Group gap="xs" wrap="wrap">
              <Button variant="default" leftSection={<IconFingerprint size={16} stroke={1.6} />} onClick={() => setPaperConsent(true)}>
                Record signed consent form
              </Button>
              <Button
                variant="subtle"
                color="red"
                leftSection={<IconTrash size={16} stroke={1.6} />}
                onClick={() => setShred(true)}
                ml="auto"
              >
                Shred all templates
              </Button>
            </Group>
            <div>
              <SectionTitle>Consents</SectionTitle>
              {(consents.data?.consents ?? []).length ? (
                <Paper withBorder style={{ overflow: 'hidden' }}>
                  <Table>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Modality</Table.Th>
                        <Table.Th>Notice version</Table.Th>
                        <Table.Th>Given</Table.Th>
                        <Table.Th>Granted</Table.Th>
                        <Table.Th>Status</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(consents.data?.consents ?? []).map((c) => (
                        <Table.Tr key={c.id}>
                          <Table.Td>{humanize(c.modality)}</Table.Td>
                          <Table.Td className="num">{c.notice_version}</Table.Td>
                          <Table.Td>
                            {CONSENT_METHOD[c.method] ?? humanize(c.method)}
                            {c.has_form ? (
                              <>
                                {' '}
                                <Anchor href={bioApi.consentFormUrl(c.id)} target="_blank" rel="noopener" size="sm">
                                  View form
                                </Anchor>
                              </>
                            ) : null}
                          </Table.Td>
                          <Table.Td className="num">{fmtAd(nptDate(c.granted_at))}</Table.Td>
                          <Table.Td>
                            <StatusBadge status={c.revoked_at ? 'cancelled' : 'active'} />
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </Paper>
              ) : (
                <EmptyState
                  compact
                  title="No consent recorded"
                  hint="Before enrolling a face or fingerprint, record the employee's signed consent form, or ask them to give consent under My data and privacy."
                  icon={<IconFingerprint size={20} stroke={1.6} />}
                />
              )}
            </div>
            <div>
              <SectionTitle>Templates</SectionTitle>
              <DataTable
                rows={templates.data?.templates ?? []}
                rowKey={(r) => r.id}
                loading={templates.loading}
                error={templates.error}
                emptyTitle="No templates stored"
                emptyHint="Templates appear after the employee enrols on a terminal."
                columns={[
                  { key: 'modality', header: 'Modality', render: (r) => humanize(r.modality) },
                  { key: 'vendor_format', header: 'Format' },
                  { key: 'device_sn', header: 'Device', render: (r) => r.device_sn ?? '—' },
                  { key: 'created_at', header: 'Enrolled', render: (r) => <span className="num">{fmtAd(nptDate(r.created_at))}</span> },
                  {
                    key: 'shredded_at',
                    header: 'Shredded',
                    render: (r) => <span className="num">{r.shredded_at ? fmtAd(nptDate(r.shredded_at)) : '—'}</span>,
                  },
                ]}
              />
            </div>
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="audit" pt="lg">
          <DataTable
            rows={audit.data?.events ?? []}
            rowKey={(r) => String(r.id)}
            loading={audit.loading}
            error={audit.error}
            emptyTitle="No changes recorded yet"
            columns={[
              {
                key: 'occurred_at',
                header: 'When',
                render: (r) => (
                  <span className="num">
                    {fmtAd(nptDate(r.occurred_at))}, {fmtTime(r.occurred_at)}
                  </span>
                ),
              },
              { key: 'action', header: 'Action', render: (r) => humanize(r.action) },
              {
                key: 'table_name',
                header: 'Record',
                render: (r) => (
                  <Text size="sm" ff="monospace" c="dimmed">
                    {r.table_name}
                  </Text>
                ),
              },
              { key: 'actor', header: 'By', render: (r) => r.actor_name ?? (r.actor_id ? 'A removed user' : 'System') },
            ]}
          />
        </Tabs.Panel>
      </Tabs>

      <Drawer opened={editing} onClose={() => setEditing(false)} title="Edit profile" position="right" size="lg">
        <EmployeeForm
          initial={e}
          busy={busy}
          onRecordJobChange={
            hasRole('hr')
              ? () => {
                  setEditing(false);
                  setFilters({ tab: 'career' });
                  setCareerStart('promotion');
                }
              : undefined
          }
          onRecordExit={
            hasRole('hr')
              ? () => {
                  setEditing(false);
                  if (exitsOn) {
                    nav(`/employees/exits?record=${id}`);
                    return;
                  }
                  setFilters({ tab: 'career' });
                  setCareerStart('separation');
                }
              : undefined
          }
          onSubmit={async (draft) => {
            setBusy(true);
            try {
              await empApi.update(id, draft);
              toast.ok('Changes saved.');
              setEditing(false);
              await emp.reload();
            } finally {
              // An error goes back to the form, which shows it at the field it names (UX-005).
              setBusy(false);
            }
          }}
        />
      </Drawer>
      <BiometricConsentModal
        opened={paperConsent}
        onClose={() => setPaperConsent(false)}
        employeeId={id}
        notice={notice.data}
        paper
        onRecorded={consents.reload}
        onNoticeChanged={notice.reload}
      />
      <ConfirmDialog
        opened={shred}
        onClose={() => setShred(false)}
        title="Shred all biometric templates?"
        confirmLabel="Shred templates"
        message={`Every stored template for ${e.name_en} will be permanently destroyed and their consents withdrawn. They will need to enrol again to use face or fingerprint.`}
        onConfirm={async () => {
          try {
            const r = await bioApi.shredAll(id);
            toast.ok(`${r.shredded} ${r.shredded === 1 ? 'template' : 'templates'} shredded.`);
            await Promise.all([templates.reload(), consents.reload()]);
          } catch (err) {
            toast.err(err);
          }
        }}
      />
    </div>
  );
}
