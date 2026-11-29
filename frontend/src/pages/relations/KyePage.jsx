import { Button, Checkbox, Group, Modal, Progress, SegmentedControl, Select, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { people } from '../../api/people';
import { KYE_SECTION_LABEL, relations } from '../../api/relations';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { CategoryBadge, StatusPill } from '../../components/StatusBadge';
import { addDays, fmtAd, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

/** An employee's name and code, linked to their record when the viewer can open it. */
function EmployeeLink({ id, name, code }) {
  const canOpen = useCanOpen();
  const body = (
    <>
      <Text size="sm">{name}</Text>
      <Text size="xs" c="dimmed">
        {code}
      </Text>
    </>
  );
  return canOpen(`/employees/${id}`) ? (
    <Link to={`/employees/${id}`} style={{ color: 'inherit' }}>
      {body}
    </Link>
  ) : (
    body
  );
}

const SECTIONS = Object.keys(KYE_SECTION_LABEL);

function Launch({ opened, onClose, onDone }) {
  const structure = useQuery(() => people.structure(), [opened], { enabled: opened });
  const [title, setTitle] = useState('Annual record check');
  const [message, setMessage] = useState('');
  const [sections, setSections] = useState(['personal', 'contact', 'emergency', 'family', 'bank']);
  const [aud, setAud] = useState('all');
  const [audId, setAudId] = useState(null);
  const [due, setDue] = useState(addDays(todayNpt(), 14));
  const [busy, setBusy] = useState(false);
  return (
    <Modal opened={opened} onClose={onClose} title="Ask employees to review their records" centered size="lg">
      <Stack>
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} maxLength={160} required />
        <Textarea
          label="Message (optional)"
          value={message}
          onChange={(e) => setMessage(e.currentTarget.value)}
          autosize
          maxLength={2000}
        />
        <Checkbox.Group label="Sections to review" value={sections} onChange={(v) => setSections(v)}>
          <Group mt={6} gap="md">
            {SECTIONS.map((s) => (
              <Checkbox key={s} value={s} label={KYE_SECTION_LABEL[s]} />
            ))}
          </Group>
        </Checkbox.Group>
        <Group grow>
          <Select
            label="Who"
            value={aud}
            onChange={(v) => {
              setAud(v);
              setAudId(null);
            }}
            allowDeselect={false}
            data={[
              { value: 'all', label: 'Everyone' },
              { value: 'branch', label: 'One branch' },
              { value: 'department', label: 'One department' },
            ]}
          />
          {aud !== 'all' ? (
            <Select
              label={aud === 'branch' ? 'Branch' : 'Department'}
              searchable
              value={audId}
              onChange={setAudId}
              data={(aud === 'branch' ? (structure.data?.branches ?? []) : (structure.data?.units ?? [])).map((x) => ({
                value: x.id,
                label: x.name_en,
              }))}
            />
          ) : (
            <span />
          )}
        </Group>
        <DateField label="Confirm by" value={due} onChange={setDue} minDate={todayNpt()} required />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabled={!title.trim() || !sections.length || !due || (aud !== 'all' && !audId)}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await relations.launchCampaign({
                  title: title.trim(),
                  message: message.trim() || null,
                  sections,
                  audienceKind: aud,
                  audienceId: audId,
                  dueDate: due,
                });
                toast.ok(`Sent to ${r.employees} employees.`);
                onDone();
                onClose();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Send
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function CampaignDetail({ id, onChanged }) {
  const q = useQuery(() => relations.campaign(id), [id]);
  const [busy, setBusy] = useState(false);
  if (q.error && !q.data) return <ErrorState title="Could not open this review request" error={q.error} onRetry={() => void q.reload()} />;
  if (!q.data) return <LoadingState label="Opening the review request" lines={4} />;
  const c = q.data.campaign;
  return (
    <Stack>
      <Text fw={600}>{c.title}</Text>
      <Text size="sm" c="dimmed">
        Confirm by {fmtAd(c.due_date)}. Sections: {c.sections.map((s) => KYE_SECTION_LABEL[s]).join(', ')}.
      </Text>
      {c.status === 'open' ? (
        <Group gap="xs">
          <Button
            size="xs"
            variant="default"
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await relations.nudge(id);
                toast.ok(r.nudged ? `Reminded ${r.nudged} people.` : 'Everyone pending was already reminded today.');
                await q.reload();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Remind those pending
          </Button>
          <Button
            size="xs"
            variant="subtle"
            color="gray"
            onClick={async () => {
              try {
                await relations.closeCampaign(id);
                toast.ok('Closed.');
                onChanged();
                await q.reload();
              } catch (e) {
                toast.err(e);
              }
            }}
          >
            Close
          </Button>
        </Group>
      ) : null}
      <DataTable
        rows={q.data.responses}
        rowKey={(r) => r.employee_id}
        columns={[
          {
            key: 'e',
            header: 'Employee',
            render: (r) => <EmployeeLink id={r.employee_id} name={r.name_en} code={r.emp_code} />,
          },
          {
            key: 's',
            header: 'Response',
            render: (r) => (
              <StatusPill tone={r.status === 'confirmed' ? 'success' : r.status === 'changes_requested' ? 'warning' : 'neutral'}>
                {r.status === 'confirmed' ? 'Confirmed' : r.status === 'changes_requested' ? 'Asked for changes' : 'Pending'}
              </StatusPill>
            ),
          },
          {
            key: 'c',
            header: 'Record',
            render: (r) =>
              r.completeness === null ? (
                ''
              ) : (
                <Text size="sm" {...(r.completeness < 100 ? { c: 'orange' } : {})}>
                  {r.completeness}%
                </Text>
              ),
          },
          {
            key: 'w',
            header: 'When',
            render: (r) =>
              r.responded_at ? relativeTime(r.responded_at) : r.last_nudged_at ? `reminded ${relativeTime(r.last_nudged_at)}` : '',
          },
        ]}
      />
    </Stack>
  );
}

/** HR: Know Your Employee campaigns that keep records current, and the record completeness report. */
export default function KyePage() {
  const camps = useQuery(() => relations.campaigns(), []);
  const comp = useQuery(() => relations.completeness(), []);
  const [f, setFilters] = useUrlFilters({ view: 'incomplete' });
  const view = f.view === 'all' ? 'all' : 'incomplete';
  const [launching, setLaunching] = useState(false);
  const [openId, setOpenId] = useState(null);
  const rows = (comp.data?.employees ?? []).filter((e) => view === 'all' || e.percent < 100);
  const avg = comp.data?.employees.length
    ? Math.round(comp.data.employees.reduce((s, e) => s + e.percent, 0) / comp.data.employees.length)
    : null;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Know your employee"
        subtitle="Ask employees to review and confirm their records. Changes they need go through the usual profile change approval."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setLaunching(true)}>
            New review request
          </Button>
        }
      />
      <div>
        <SectionTitle>Review requests</SectionTitle>
        {camps.error ? (
          <ErrorState title="Could not load the review requests" error={camps.error} onRetry={() => void camps.reload()} />
        ) : null}
        {camps.loading && !camps.data ? <LoadingState label="Loading the review requests" lines={2} /> : null}
        {!camps.loading && !camps.error && !(camps.data?.campaigns ?? []).length ? (
          <EmptyState
            compact
            title="None yet"
            hint="Send one a year, or before payroll go-live, so bank, ID and family details are current."
          />
        ) : null}
        {(camps.data?.campaigns ?? []).length ? (
          <DataTable
            rows={camps.data.campaigns}
            rowKey={(r) => r.id}
            onRowClick={(r) => setOpenId(r.id)}
            columns={[
              {
                key: 't',
                header: 'Request',
                render: (r) => (
                  <>
                    <Text size="sm">{r.title}</Text>
                    <Text size="xs" c="dimmed">
                      by {fmtAd(r.due_date)}
                    </Text>
                  </>
                ),
              },
              {
                key: 'p',
                header: 'Confirmed',
                render: (r) => (
                  <Group gap="xs" wrap="nowrap">
                    <Progress w={90} value={r.total ? (r.confirmed / r.total) * 100 : 0} />
                    <Text size="xs">
                      {r.confirmed} of {r.total}
                    </Text>
                  </Group>
                ),
              },
              { key: 'c', header: 'Asked for changes', render: (r) => r.changes_requested || '' },
              {
                key: 's',
                header: 'Status',
                render: (r) => (
                  <StatusPill tone={r.status === 'open' ? 'info' : 'neutral'}>{r.status === 'open' ? 'Open' : 'Closed'}</StatusPill>
                ),
              },
            ]}
          />
        ) : null}
      </div>
      <div>
        <SectionTitle
          hint={avg !== null ? `Average record ${avg}% complete. Previous employment is optional and not counted.` : undefined}
          actions={
            <SegmentedControl
              size="xs"
              value={view}
              onChange={(v) => setFilters({ view: v })}
              aria-label="Which records"
              data={[
                { value: 'incomplete', label: 'Incomplete' },
                { value: 'all', label: 'All' },
              ]}
            />
          }
        >
          Record completeness
        </SectionTitle>
        <DataTable
          rows={rows}
          rowKey={(r) => r.employeeId}
          loading={comp.loading}
          error={comp.error}
          onRetry={() => void comp.reload()}
          emptyTitle="Every record is complete"
          columns={[
            {
              key: 'e',
              header: 'Employee',
              render: (r) => <EmployeeLink id={r.employeeId} name={r.name} code={r.empCode} />,
            },
            {
              key: 'p',
              header: 'Complete',
              render: (r) => (
                <Group gap="xs" wrap="nowrap">
                  <Progress w={80} value={r.percent} color={r.percent < 60 ? 'red' : r.percent < 100 ? 'orange' : 'teal'} />
                  <Text size="xs">{r.percent}%</Text>
                </Group>
              ),
            },
            {
              key: 'm',
              header: 'Missing',
              render: (r) => (
                <Group gap={4}>
                  {r.missing.map((m) => (
                    <CategoryBadge key={m} size="xs">
                      {KYE_SECTION_LABEL[m] ?? m}
                    </CategoryBadge>
                  ))}
                </Group>
              ),
            },
          ]}
        />
      </div>
      <Launch
        opened={launching}
        onClose={() => setLaunching(false)}
        onDone={() => {
          void camps.reload();
        }}
      />
      <Drawer opened={!!openId} onClose={() => setOpenId(null)} position="right" size="lg" title={<Text fw={600}>Review request</Text>}>
        {openId ? (
          <CampaignDetail
            id={openId}
            onChanged={() => {
              void camps.reload();
            }}
          />
        ) : null}
      </Drawer>
    </Stack>
  );
}
