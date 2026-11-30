import {
  Button,
  Group,
  Modal,
  MultiSelect,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconDownload, IconPlus, IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { auth as authApi } from '../../api';
import { insights } from '../../api/insights';
import { relations } from '../../api/relations';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { GrievanceThread } from './GrievanceThread';
import { GrievanceRow } from './MyGrievancesPage';

/** Rigo's three tabs of Grievance Reports (docs/rigo-parity EV-13). */
const TABS = [
  { value: 'new', label: 'New issue' },
  { value: 'pending', label: 'Pending review' },
  { value: 'resolved', label: 'Resolved' },
];

/** HR: the company's grievance types, with Nepali names. A type in use is switched off, never removed. */
function GrievanceTypes({ opened, onClose }) {
  const q = useQuery(() => relations.grievanceCategories(true), [opened], { enabled: opened });
  const [list, setList] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setList((q.data?.categories ?? []).map((c) => ({ ...c, nameNe: c.nameNe ?? '' })));
  }, [q.data]);
  const set = (i, patch) => setList((l) => l.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const save = async () => {
    setBusy(true);
    try {
      await relations.saveGrievanceCategories(
        list.map((c) => ({ code: c.code ?? null, nameEn: c.nameEn.trim(), nameNe: c.nameNe.trim() || null, active: c.active })),
      );
      toast.ok('Grievance types saved.');
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Grievance types" centered size="lg">
      <Stack gap="xs">
        {q.loading && !q.data ? <LoadingState label="Loading the types" lines={4} /> : null}
        {list.map((c, i) => (
          <Group key={c.code ?? `new-${i}`} gap="xs" wrap="nowrap" align="center">
            <TextInput
              aria-label="Name in English"
              placeholder="Name in English"
              style={{ flex: 1 }}
              maxLength={80}
              value={c.nameEn}
              onChange={(e) => set(i, { nameEn: e.currentTarget.value })}
            />
            <TextInput
              aria-label="Name in Nepali"
              placeholder="नेपालीमा नाम"
              style={{ flex: 1 }}
              maxLength={80}
              value={c.nameNe}
              onChange={(e) => set(i, { nameNe: e.currentTarget.value })}
            />
            <Switch
              aria-label={`${c.nameEn || 'Type'} in use`}
              checked={c.active}
              onChange={(e) => set(i, { active: e.currentTarget.checked })}
            />
          </Group>
        ))}
        <Text size="xs" c="dimmed">
          Switch a type off to stop it being chosen; grievances filed under it keep it.
        </Text>
        <Group justify="space-between" mt="xs">
          <Button
            variant="default"
            size="xs"
            leftSection={<IconPlus size={14} />}
            onClick={() => setList((l) => [...l, { code: null, nameEn: '', nameNe: '', active: true }])}
          >
            Add a type
          </Button>
          <Group gap="xs">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!list.length || list.some((c) => !c.nameEn.trim())} onClick={save}>
              Save
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  );
}

/** HR: the grievance committee and every grievance it hears (HR's own grievances and cases they are excluded from never show here). */
export default function GrievancesAdminPage() {
  const [f, setFilters] = useUrlFilters({ tab: 'new', q: '', branchId: '', category: '', from: '', to: '' });
  const tab = TABS.some((t) => t.value === f.tab) ? f.tab : 'new';
  const query = { group: tab };
  for (const k of ['q', 'branchId', 'category', 'from', 'to']) if (f[k]?.trim()) query[k] = f[k].trim();
  const key = JSON.stringify(query);
  const q = useQuery(() => relations.handledGrievances(query), [key]);
  const committee = useQuery(() => relations.committee(), []);
  const users = useQuery(() => authApi.users(), []);
  const branches = useQuery(() => insights.filters(), []);
  const types = useQuery(() => relations.grievanceCategories(true), []);
  // What is open across employee relations, each number leading to its list (audit 04 §13 C13: relations.summary).
  const summary = useQuery(() => relations.summary(), []);
  const canOpen = useCanOpen();
  const link = (to) => (canOpen(to) ? { to } : {});
  const [members, setMembers] = useState([]);
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [typesOpen, setTypesOpen] = useState(false);
  const allMembers = committee.data?.members ?? [];
  const activeIds = allMembers.filter((m) => m.active !== false).map((m) => m.user_id);
  useEffect(() => {
    setMembers((committee.data?.members ?? []).filter((m) => m.active !== false).map((m) => m.user_id));
  }, [committee.data]);
  const list = q.data?.grievances ?? [];
  const counts = q.data?.counts ?? {};
  const changed = JSON.stringify([...members].sort()) !== JSON.stringify([...activeIds].sort());

  const archive = async (m, archived) => {
    try {
      await relations.archiveMember(m.user_id, archived);
      toast.ok(archived ? `${m.name} archived. They handle no grievances now.` : `${m.name} is back on the committee.`);
      await committee.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const downloadCsv = async () => {
    try {
      await relations.grievancesCsv(query);
    } catch (e) {
      toast.err(e, 'Download failed');
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Grievances"
        subtitle="Grievances are heard by a committee you name here, never by the employee's manager. Contents are encrypted and every view is recorded."
      />
      {summary.data ? (
        <StatStrip
          label="Open in employee relations"
          stats={[
            {
              key: 'g',
              label: 'Open grievances',
              value: summary.data.openGrievances,
              help: 'Grievances not yet closed or withdrawn, appeals included. Ones you filed or are kept out of are not counted.',
              onClick: () => setFilters({ tab: 'pending' }),
            },
            { key: 'd', label: 'Open disciplinary cases', value: summary.data.openCases, ...link('/relations/disciplinary') },
            { key: 'k', label: 'Profile reviews running', value: summary.data.openKye, ...link('/relations/kye') },
            {
              key: 'v',
              label: 'Phones waiting for approval',
              value: summary.data.pendingDevices,
              help: 'Phones employees asked to clock in from.',
              ...link('/relations/devices'),
              ...(summary.data.pendingDevices ? { tone: 'warning' } : {}),
            },
          ]}
        />
      ) : null}
      <div>
        <SectionTitle
          hint="Committee members see and decide grievances. HR hears appeals. An archived member handles none."
          actions={
            <Button size="xs" variant="default" onClick={() => setTypesOpen(true)}>
              Grievance types
            </Button>
          }
        >
          Grievance committee
        </SectionTitle>
        <Paper withBorder p="sm">
          <Group align="flex-end" wrap="wrap">
            <MultiSelect
              style={{ flex: 1, minWidth: 260 }}
              searchable
              placeholder="Add people"
              aria-label="Committee members"
              value={members}
              onChange={setMembers}
              data={(users.data?.users ?? [])
                .filter((u) => u.status === 'active')
                .map((u) => ({ value: u.id, label: `${u.name} (${u.email})` }))}
            />
            <Button
              loading={busy}
              disabled={!changed}
              onClick={async () => {
                setBusy(true);
                try {
                  await relations.setCommittee(members);
                  toast.ok('Committee saved.');
                  await committee.reload();
                } catch (e) {
                  toast.err(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Save
            </Button>
          </Group>
          {allMembers.length ? (
            <Stack gap={4} mt="sm">
              {allMembers.map((m) => (
                <Group key={m.user_id} justify="space-between" wrap="nowrap" gap="sm">
                  <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                    {m.name}
                  </Text>
                  <Group gap="sm" wrap="nowrap">
                    <StatusPill tone={m.active === false ? 'neutral' : 'success'}>
                      {m.active === false ? `Archived ${m.archived_at ? fmtAd(m.archived_at.slice(0, 10)) : ''}`.trim() : 'Active'}
                    </StatusPill>
                    <UnstyledButton fz="xs" c="dimmed" onClick={() => archive(m, m.active !== false)}>
                      {m.active === false ? 'Restore' : 'Archive'}
                    </UnstyledButton>
                  </Group>
                </Group>
              ))}
            </Stack>
          ) : null}
          {!activeIds.length ? (
            <Text size="xs" c="orange" mt="xs">
              No committee yet: only HR will be told about new grievances.
            </Text>
          ) : null}
        </Paper>
      </div>
      <div>
        <SectionTitle
          actions={
            <Button size="xs" variant="default" leftSection={<IconDownload size={14} />} onClick={downloadCsv} disabled={!list.length}>
              Download
            </Button>
          }
        >
          Grievance reports
        </SectionTitle>
        <Stack gap="sm">
          <SegmentedControl
            value={tab}
            onChange={(v) => setFilters({ tab: v })}
            aria-label="Which grievances"
            style={{ alignSelf: 'flex-start' }}
            data={TABS.map((t) => ({ value: t.value, label: counts[t.value] != null ? `${t.label} (${counts[t.value]})` : t.label }))}
          />
          <Group gap="sm" wrap="wrap" align="flex-end">
            <TextInput
              label="Search"
              placeholder="Number, subject or name"
              leftSection={<IconSearch size={14} />}
              w={220}
              value={f.q}
              onChange={(e) => setFilters({ q: e.currentTarget.value })}
            />
            <Select
              label="Branch"
              placeholder="Any branch"
              clearable
              searchable
              w={180}
              value={f.branchId || null}
              onChange={(v) => setFilters({ branchId: v ?? '' })}
              data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name }))}
            />
            <Select
              label="Grievance type"
              placeholder="Any type"
              clearable
              searchable
              w={200}
              value={f.category || null}
              onChange={(v) => setFilters({ category: v ?? '' })}
              data={(types.data?.categories ?? []).map((c) => ({ value: c.code, label: c.nameEn }))}
            />
            <DateField label="From" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} clearable w={170} />
            <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} clearable w={170} />
          </Group>
          {q.loading && !q.data ? <LoadingState label="Loading grievances" lines={3} /> : null}
          {q.error ? <ErrorState title="Could not load grievances" error={q.error} onRetry={() => void q.reload()} /> : null}
          {!q.loading && !q.error && !list.length ? (
            <EmptyState
              title={`No grievances under ${TABS.find((t) => t.value === tab).label.toLowerCase()}`}
              hint="Change the filters. Employees raise grievances from Help desk, Grievances."
            />
          ) : null}
          {list.length ? (
            <Paper withBorder p={4}>
              <Stack gap={0}>
                {list.map((g) => (
                  <GrievanceRow key={g.id} g={g} showName onOpen={() => setOpenId(g.id)} />
                ))}
              </Stack>
            </Paper>
          ) : null}
        </Stack>
      </div>
      <Drawer opened={!!openId} onClose={() => setOpenId(null)} position="right" size="lg" title={<Text fw={600}>Grievance</Text>}>
        {openId ? (
          <GrievanceThread
            id={openId}
            onChanged={() => {
              void q.reload();
            }}
          />
        ) : null}
      </Drawer>
      <GrievanceTypes
        opened={typesOpen}
        onClose={() => {
          setTypesOpen(false);
          void types.reload();
        }}
      />
    </Stack>
  );
}
