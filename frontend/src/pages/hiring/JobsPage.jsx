import {
  ActionIcon,
  Anchor,
  Button,
  Divider,
  Group,
  Menu,
  Modal,
  NumberInput,
  Paper,
  Progress,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Switch,
  Text,
} from '@mantine/core';
import { IconCopy, IconDots, IconExternalLink, IconPlus, IconSettings } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { EMPLOYMENT, hiring, SOURCE_LABEL, WORK_MODE } from '../../api/hiring';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters, withFilters } from '../../lib/useUrlFilters';
import { JobForm } from './JobForm';
import { ICON, JobStatusBadge } from './shared';
import { WebsiteWebhook } from './WebsiteWebhook';

function careersUrl(jobId, code) {
  const base = `${window.location.origin}/careers${jobId ? `/${jobId}` : ''}`;
  return code ? `${base}?company=${encodeURIComponent(code)}` : base;
}

async function copy(text, what) {
  try {
    await navigator.clipboard.writeText(text);
    toast.ok(`${what} copied.`);
  } catch {
    toast.info(text, 'Copy this link');
  }
}

function PolicyModal({ opened, onClose }) {
  const q = useQuery(() => hiring.policy(), [opened], { enabled: opened });
  const [p, setP] = useState({ retentionDays: 180, careersEnabled: true });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data) setP(q.data.policy);
  }, [q.data]);
  const save = async () => {
    setBusy(true);
    try {
      await hiring.setPolicy(p);
      toast.ok('Hiring settings saved.');
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>Hiring settings</Text>}>
      <Stack gap="md">
        <Switch
          label="Public careers page"
          description="Open jobs are listed at /careers and anyone can apply."
          checked={p.careersEnabled}
          onChange={(e) => setP({ ...p, careersEnabled: e.currentTarget.checked })}
        />
        <NumberInput
          label="Keep data of candidates who were not selected for (days)"
          description="After this, their name, contact details, CV and answers are deleted automatically. Hired candidates are kept."
          min={30}
          max={1095}
          value={p.retentionDays}
          onChange={(v) => setP({ ...p, retentionDays: Number(v) || 180 })}
        />
        <Divider />
        <WebsiteWebhook opened={opened} />
        <Divider />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** A count that opens its candidates when the viewer can open the pipeline; plain text otherwise. */
function CountLink({ to, children, size, strong }) {
  if (!to)
    return (
      <Text span size={size} className="num" fw={strong ? 600 : undefined}>
        {children}
      </Text>
    );
  return (
    <Anchor component={Link} to={to} size={size} className="num" fw={strong ? 600 : undefined}>
      {children}
    </Anchor>
  );
}

/**
 * The jobs behind each headline number (`has` in the URL): the totals are across all jobs, and a candidate list is per
 * job, so a number lists the jobs that have such candidates and each job's count opens exactly those candidates.
 */
const HAS = {
  any: { test: (j) => (j.applications ?? 0) > 0, text: 'with applications' },
  active: { test: (j) => (j.active ?? 0) > 0, text: 'with candidates in progress' },
  hired: { test: (j) => (j.hired ?? 0) > 0, text: 'with hires' },
};

/** A job's candidates on the pipeline board: in progress (the default), hired, or everyone. */
function pipelineLink(jobId, show) {
  return withFilters('/hiring/pipeline', { job: jobId, ...(show && show !== 'active' ? { show } : {}) });
}

function Reports({ has, onHas, pipeline }) {
  const r = useQuery(() => hiring.reports(), []);
  const d = r.data;
  if (!d) return null;
  const toggle = (value) => onHas(has === value ? '' : value);
  return (
    <Stack gap="lg">
      <StatStrip
        label="Hiring across all jobs"
        stats={[
          {
            key: 'a',
            label: 'Applications',
            value: d.totals.applications,
            help: 'Every application received, across all jobs. Click to list the jobs that have them.',
            onClick: () => toggle('any'),
            active: has === 'any',
          },
          {
            key: 'p',
            label: 'In progress',
            value: d.totals.active,
            help: 'Candidates still being considered (not hired, turned down or withdrawn), across all jobs.',
            onClick: () => toggle('active'),
            active: has === 'active',
          },
          {
            key: 'h',
            label: 'Hired',
            value: d.totals.hired,
            help: 'Candidates hired, across all jobs.',
            onClick: () => toggle('hired'),
            active: has === 'hired',
          },
          {
            key: 't',
            label: 'Average time to hire',
            value: d.timeToHire.averageDays === null ? '—' : `${d.timeToHire.averageDays} days`,
            hint: d.timeToHire.medianDays === null ? undefined : `Median ${d.timeToHire.medianDays} days`,
            help: 'Days from application to hire, averaged over hired candidates. The median is the middle value.',
          },
        ]}
      />
      {d.funnel.length ? (
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
          <Paper withBorder radius="lg" p="md">
            <SectionTitle hint="How many applicants reached each stage">Funnel by job</SectionTitle>
            <Stack gap="md">
              {d.funnel.slice(0, 5).map((f) => (
                <div key={f.jobId}>
                  {pipeline ? (
                    <Anchor component={Link} to={pipelineLink(f.jobId, 'all')} size="sm" fw={500} mb={4} display="inline-block">
                      {f.title} ({f.total})
                    </Anchor>
                  ) : (
                    <Text size="sm" fw={500} mb={4}>
                      {f.title} ({f.total})
                    </Text>
                  )}
                  <Stack gap={3}>
                    {f.stages.map((s) => (
                      <Group key={s.stage} gap="xs" wrap="nowrap">
                        <Text size="xs" w={96} c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                          {s.stage}
                        </Text>
                        <Progress style={{ flex: 1 }} value={f.total ? (100 * s.reached) / f.total : 0} size="md" radius="sm" />
                        <Text size="xs" w={70} ta="right" className="num">
                          {s.reached}
                          {f.total ? ` (${Math.round((100 * s.reached) / f.total)}%)` : ''}
                        </Text>
                      </Group>
                    ))}
                  </Stack>
                </div>
              ))}
            </Stack>
          </Paper>
          <Paper withBorder radius="lg" p="md">
            <SectionTitle hint="Where applicants came from and who was hired">Sources</SectionTitle>
            <DataTable
              rows={d.sources}
              rowKey={(x) => x.source}
              caption="Applications by source"
              emptyTitle="No applications yet"
              columns={[
                { key: 'source', header: 'Source', render: (x) => <Text size="sm">{SOURCE_LABEL[x.source] ?? x.source}</Text> },
                {
                  key: 'applications',
                  header: 'Applications',
                  align: 'right',
                  render: (x) => <span className="num">{x.applications}</span>,
                },
                { key: 'hired', header: 'Hired', align: 'right', render: (x) => <span className="num">{x.hired}</span> },
              ]}
            />
          </Paper>
        </SimpleGrid>
      ) : null}
    </Stack>
  );
}

/** Job openings: draft, publish to the careers page, share, close; HR also sees the hiring funnel. */
export default function JobsPage() {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  const canOpen = useCanOpen();
  const pipeline = canOpen('/hiring/pipeline');
  const [f, setFilters] = useUrlFilters({ status: 'all', has: '' });
  const status = ['all', 'open', 'draft', 'closed'].includes(f.status) ? f.status : 'all';
  const has = hr && HAS[f.has] ? f.has : '';
  const q = useQuery(() => hiring.jobs(status === 'all' ? undefined : status), [status]);
  const jobs = q.data?.jobs ?? [];
  const shown = has ? jobs.filter(HAS[has].test) : jobs;
  const [edit, setEdit] = useState(undefined);
  const [settings, setSettings] = useState(false);
  const code = q.data?.companyCode ?? null;

  const act = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Jobs"
        subtitle="Open a role, publish it to the careers page, and follow every candidate through to hire."
        {...(hr
          ? {
              actions: (
                <>
                  <Button
                    variant="default"
                    leftSection={<IconExternalLink {...ICON} />}
                    onClick={() => window.open(careersUrl(undefined, code), '_blank', 'noopener')}
                  >
                    Careers page
                  </Button>
                  <ActionIcon variant="default" size="lg" aria-label="Hiring settings" onClick={() => setSettings(true)}>
                    <IconSettings {...ICON} />
                  </ActionIcon>
                  <Button leftSection={<IconPlus {...ICON} />} onClick={() => setEdit(null)}>
                    New job
                  </Button>
                </>
              ),
            }
          : {})}
      />
      {hr ? <Reports has={has} onHas={(v) => setFilters({ has: v, ...(v ? { status: 'all' } : {}) })} pipeline={pipeline} /> : null}
      <SegmentedControl
        w="fit-content"
        value={status}
        onChange={(v) => setFilters({ status: v })}
        aria-label="Show jobs"
        data={[
          { value: 'all', label: 'All' },
          { value: 'open', label: 'Open' },
          { value: 'draft', label: 'Drafts' },
          { value: 'closed', label: 'Closed' },
        ]}
      />
      {has ? (
        <Group gap="xs" wrap="wrap">
          <Text size="sm" c="dimmed">
            {q.data ? `Showing the ${shown.length} ${shown.length === 1 ? 'job' : 'jobs'}` : 'The jobs'} {HAS[has].text}. Each job's count
            opens its candidates.
          </Text>
          <Button variant="subtle" size="compact-sm" onClick={() => setFilters({ has: '' })}>
            Show all jobs
          </Button>
        </Group>
      ) : null}
      <DataTable
        rows={shown}
        rowKey={(j) => j.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle="No jobs here"
        emptyHint={
          hr ? 'Create a job, or turn an approved hiring request into one.' : 'Jobs for your department appear here once HR creates them.'
        }
        {...(pipeline ? { rowHref: (j) => pipelineLink(j.id), rowLabel: (j) => `Open the candidates for ${j.title}` } : {})}
        columns={[
          {
            key: 'title',
            header: 'Job',
            render: (j) => (
              <div>
                <Text size="sm" fw={500}>
                  {j.title}
                </Text>
                <Text size="xs" c="dimmed">
                  {[j.department, j.location, WORK_MODE[j.work_mode], EMPLOYMENT[j.employment_type]].filter(Boolean).join(' · ')}
                </Text>
              </div>
            ),
          },
          { key: 'status', header: 'Status', render: (j) => <JobStatusBadge status={j.status} /> },
          {
            key: 'apps',
            header: 'Candidates',
            align: 'right',
            render: (j) => (
              <div>
                <CountLink to={pipeline ? pipelineLink(j.id) : null} size="sm" strong={has === 'active'}>
                  {j.active ?? 0} in progress
                </CountLink>
                <Text size="xs" c="dimmed">
                  <CountLink to={pipeline && j.applications ? pipelineLink(j.id, 'all') : null} size="xs" strong={has === 'any'}>
                    {j.applications ?? 0} in total
                  </CountLink>
                  {j.hired ? (
                    <>
                      {', '}
                      <CountLink to={pipeline ? pipelineLink(j.id, 'hired') : null} size="xs" strong={has === 'hired'}>
                        {j.hired} hired
                      </CountLink>
                    </>
                  ) : null}
                  {j.new_this_week ? `, ${j.new_this_week} new this week` : ''}
                </Text>
              </div>
            ),
          },
          {
            key: 'deadline',
            header: 'Apply by',
            render: (j) => (
              <Text size="sm" c={j.deadline && j.deadline < todayNpt() && j.status === 'open' ? 'red' : 'inherit'}>
                {j.deadline ? fmtDateShort(j.deadline) : 'No deadline'}
              </Text>
            ),
          },
          { key: 'manager', header: 'Hiring manager', render: (j) => <Text size="sm">{j.hiring_manager_name ?? '—'}</Text> },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (j) => (
              <Group gap={4} justify="flex-end" wrap="nowrap" onClick={(e) => e.stopPropagation()}>
                {j.status === 'open' ? (
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label="Copy link to this job"
                    onClick={() => copy(careersUrl(j.id, code), 'Job link')}
                  >
                    <IconCopy {...ICON} />
                  </ActionIcon>
                ) : null}
                {hr ? (
                  <Menu position="bottom-end" withinPortal>
                    <Menu.Target>
                      <ActionIcon variant="subtle" color="gray" aria-label={`Actions for ${j.title}`}>
                        <IconDots {...ICON} />
                      </ActionIcon>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item onClick={() => setEdit(j)}>Edit</Menu.Item>
                      {j.status !== 'open' ? (
                        <Menu.Item onClick={() => act(() => hiring.publishJob(j.id), 'Published. The job is on the careers page.')}>
                          Publish
                        </Menu.Item>
                      ) : null}
                      {j.status === 'open' ? (
                        <Menu.Item onClick={() => window.open(careersUrl(j.id, code), '_blank', 'noopener')}>
                          View on careers page
                        </Menu.Item>
                      ) : null}
                      {j.status === 'open' ? (
                        <Menu.Item
                          color="red"
                          onClick={() => act(() => hiring.closeJob(j.id), 'Closed. No new applications will be accepted.')}
                        >
                          Close
                        </Menu.Item>
                      ) : null}
                    </Menu.Dropdown>
                  </Menu>
                ) : null}
              </Group>
            ),
          },
        ]}
      />
      <JobForm
        opened={edit !== undefined}
        job={edit ?? null}
        onClose={() => setEdit(undefined)}
        onSaved={() => {
          setEdit(undefined);
          void q.reload();
        }}
      />
      <PolicyModal opened={settings} onClose={() => setSettings(false)} />
    </Stack>
  );
}
