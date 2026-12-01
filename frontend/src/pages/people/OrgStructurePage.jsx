import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Group,
  MultiSelect,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconBuilding, IconFileText, IconPencil, IconPlus, IconSitemap, IconTrash } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { people } from '../../api/people';
import { UNIT_KIND_LABEL, UNIT_KINDS, workforce } from '../../api/workforce';
import { useAuth } from '../../auth/AuthProvider';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { EventCatalogue } from '../../components/people/EventCatalogue';
import { ManagedLists } from '../../components/people/ManagedLists';
import { JobFamilies } from '../../components/people/JobFamilies';
import { jobArchitecture } from '../../api/admin';
import { TITLE_CATEGORIES, categoryLabel, levelChoices, levelsSummary } from '../../lib/jobArchitecture';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { withFilters } from '../../lib/useUrlFilters';
import { useQuery } from '../../lib/useQuery';
import { JdEditor } from './JdEditor';

const ICON = { size: 16, stroke: 1.6 };
/** Departments and teams as a tree, each with its head and headcount. */
function UnitTree({ units, onEdit, onAdd, onDelete }) {
  const ids = new Set(units.map((u) => u.id));
  const kids = (p) => units.filter((u) => (p ? u.parent_id === p : !u.parent_id || !ids.has(u.parent_id)));
  const total = (u) => u.headcount + kids(u.id).reduce((s, k) => s + total(k), 0);
  const row = (u, depth) => (
    <Box key={u.id}>
      <Group justify="space-between" wrap="nowrap" py={8} pl={depth * 24} pr="xs" style={{ borderBottom: '1px solid var(--hj-line-soft)' }}>
        <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
          {u.kind === 'department' ? (
            <IconBuilding size={18} stroke={1.6} color="var(--hj-muted)" />
          ) : (
            <IconSitemap size={18} stroke={1.6} color="var(--hj-muted)" />
          )}
          <div style={{ minWidth: 0 }}>
            <Group gap={6} wrap="wrap" style={{ rowGap: 0 }}>
              <Text size="sm" fw={600} style={{ overflowWrap: 'anywhere' }}>
                {u.name_en}
              </Text>
              <Text size="xs" c="dimmed" ff="monospace">
                {u.code}
              </Text>
              {['section', 'line', 'cell'].includes(u.kind) ? (
                <Badge size="xs" variant="light" color="gray">
                  {UNIT_KIND_LABEL[u.kind]}
                </Badge>
              ) : null}
            </Group>
            <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
              {u.head_name ? `Head: ${u.head_name}` : 'No head set'}
            </Text>
          </div>
        </Group>
        <Group gap={4} wrap="nowrap">
          <Tooltip label="Active people in this unit and the teams below it. Opens the list.">
            <Badge
              component={Link}
              to={withFilters('/employees', { orgUnitId: u.id })}
              variant="light"
              color="gray"
              size="sm"
              style={{ cursor: 'pointer', flex: 'none' }}
              aria-label={`${plural(total(u), 'person', 'people')} in ${u.name_en}. Open the list`}
            >
              {plural(total(u), 'person', 'people')}
            </Badge>
          </Tooltip>
          <Tooltip label="Add a unit under this one">
            <ActionIcon variant="subtle" color="gray" onClick={() => onAdd(u)} aria-label={`Add a unit under ${u.name_en}`}>
              <IconPlus {...ICON} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Edit">
            <ActionIcon variant="subtle" color="gray" onClick={() => onEdit(u)} aria-label={`Edit ${u.name_en}`}>
              <IconPencil {...ICON} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Delete">
            <ActionIcon variant="subtle" color="red" onClick={() => onDelete(u)} aria-label={`Delete ${u.name_en}`}>
              <IconTrash {...ICON} />
            </ActionIcon>
          </Tooltip>
        </Group>
      </Group>
      {kids(u.id).map((k) => row(k, depth + 1))}
    </Box>
  );
  return (
    <Paper withBorder px="sm">
      {kids(null).map((u) => row(u, 0))}
    </Paper>
  );
}

const CHANNEL_OPTIONS = [
  { value: 'default', label: 'Company default' },
  { value: 'on', label: 'On' },
  { value: 'off', label: 'Off' },
];
const channelChoice = (v) => (v === true ? 'on' : v === false ? 'off' : 'default');
const channelValue = (v) => (v === 'on' ? true : v === 'off' ? false : null);

/** HR maintains the company's departments, teams, branches and designations. */
export default function OrgStructurePage() {
  const q = useQuery(() => people.structure(), []);
  const loc = useLocation();
  // /employees/structure#branches (the directory's Branches number) lands on that section once the lists are drawn.
  useEffect(() => {
    if (!q.data || !loc.hash) return;
    document.getElementById(loc.hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [q.data, loc.hash]);
  const policy = useQuery(() => people.policy(), []);
  const centres = useQuery(() => workforce.costCentres(), []);
  // Job architecture (AD-11): the levels a title is open to, and the job families.
  const levels = useQuery(() => people.listItems('levels'), []);
  const families = useQuery(() => jobArchitecture.families(), []);
  const levelItems = levels.data?.items ?? [];
  const familyItems = families.data?.items ?? [];
  const { hasRole } = useAuth();
  const isAdmin = hasRole('admin');
  // Turning the bank/ID second approval off needs a reason (recorded and sent to the other administrators).
  const [mcOff, setMcOff] = useState(null);
  const [edit, setEdit] = useState(null);
  const [del, setDel] = useState(null);
  const [jdFor, setJdFor] = useState(null);
  const [busy, setBusy] = useState(false);
  const units = q.data?.units ?? [];
  const set = (k, v) => setEdit((e) => e && { ...e, draft: { ...e.draft, [k]: v } });

  const openUnit = (u, parent) =>
    setEdit({
      kind: 'unit',
      draft: u
        ? {
            id: u.id,
            kind: u.kind,
            code: u.code,
            nameEn: u.name_en,
            parentId: u.parent_id,
            branchId: u.branch_id,
            headName: u.head_name ?? null,
            description: u.description ?? '',
            costCentreId: u.cost_centre_id ?? null,
          }
        : {
            kind: !parent ? 'department' : parent.kind === 'section' ? 'line' : parent.kind === 'line' ? 'cell' : 'team',
            code: '',
            nameEn: '',
            parentId: parent?.id ?? null,
            branchId: parent?.branch_id ?? null,
            description: '',
            costCentreId: null,
          },
    });
  const openBranch = (b) =>
    setEdit({
      kind: 'branch',
      draft: b
        ? {
            id: b.id,
            code: b.code,
            nameEn: b.name_en,
            address: b.address ?? '',
            phone: b.phone ?? '',
            headName: b.head_name ?? null,
            province: b.province ?? '',
            district: b.district ?? '',
            municipality: b.municipality ?? '',
            webClockIn: channelChoice(b.web_clock_in),
            mobileClockIn: channelChoice(b.mobile_clock_in),
          }
        : {
            code: '',
            nameEn: '',
            address: '',
            phone: '',
            province: '',
            district: '',
            municipality: '',
            webClockIn: 'default',
            mobileClockIn: 'default',
          },
    });
  const openDesignation = (d) =>
    setEdit({
      kind: 'designation',
      draft: d
        ? {
            id: d.id,
            code: d.code,
            nameEn: d.name_en,
            grade: d.grade ?? '',
            jobLevel: d.job_level,
            orgUnitId: d.org_unit_id,
            description: d.description ?? '',
            active: d.active,
            levelIds: d.level_ids ?? [],
            familyId: d.job_family_id ?? null,
            category: d.category ?? null,
            sortOrder: d.sort_order ?? '',
          }
        : {
            code: '',
            nameEn: '',
            grade: '',
            jobLevel: null,
            orgUnitId: null,
            description: '',
            active: true,
            levelIds: [],
            familyId: null,
            category: null,
            sortOrder: '',
          },
    });

  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      // The head is shown, not edited: appointments go through approval on Heads (docs/rigo-parity CH-8).
      const { id, headName: _head, ...rest } = edit.draft;
      // Empty optional text becomes null so it clears; required text is sent as typed.
      const body = Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, v === '' && !['code', 'nameEn'].includes(k) ? null : v]));
      if (edit.kind === 'branch') {
        body.webClockIn = channelValue(rest.webClockIn);
        body.mobileClockIn = channelValue(rest.mobileClockIn);
      }
      if (edit.kind === 'unit') {
        if (id) await people.updateUnit(id, body);
        else await people.createUnit(body);
      }
      if (edit.kind === 'branch') {
        if (id) await people.updateBranch(id, body);
        else await people.createBranch(body);
      }
      if (edit.kind === 'designation') {
        if (id) await people.updateDesignation(id, body);
        else await people.createDesignation(body);
      }
      toast.ok('Saved.');
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!del) return;
    try {
      if (del.kind === 'unit') await people.deleteUnit(del.id);
      if (del.kind === 'branch') await people.deleteBranch(del.id);
      if (del.kind === 'designation') await people.deleteDesignation(del.id);
      toast.ok(`${del.name} deleted.`);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not deleted');
    }
  };
  const unitOptions = (exclude) => units.filter((u) => u.id !== exclude).map((u) => ({ value: u.id, label: u.name_en }));
  const d = edit?.draft ?? {};
  const str = (k) => d[k] ?? '';

  return (
    <Stack gap="xl">
      <PageHeader
        title="Org structure"
        subtitle="Departments, teams, branches and designations. They drive approvals, reports and the org chart."
      />

      <div>
        <SectionTitle
          hint="Departments hold teams; a plant's sections hold production lines and cells. Each unit can have a head."
          actions={
            <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => openUnit()}>
              New department
            </Button>
          }
        >
          Departments and teams
        </SectionTitle>
        {q.loading && !q.data ? null : units.length ? (
          <UnitTree
            units={units}
            onEdit={(u) => openUnit(u)}
            onAdd={(p) => openUnit(undefined, p)}
            onDelete={(u) => setDel({ kind: 'unit', id: u.id, name: u.name_en })}
          />
        ) : (
          <EmptyState
            icon={<IconBuilding size={20} stroke={1.6} />}
            title="No departments yet"
            hint="Start with your main departments, then add teams under them."
            action={{ label: 'Add a department', onClick: () => openUnit() }}
          />
        )}
      </div>

      <div>
        <SectionTitle
          hint="Job titles with their grade, the levels they are open to and their job family. Picking one on a promotion sets the grade."
          actions={
            <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => openDesignation()}>
              New designation
            </Button>
          }
        >
          Designations
        </SectionTitle>
        <DataTable
          rows={q.data?.designations ?? []}
          rowKey={(x) => x.id}
          loading={q.loading}
          error={q.error}
          onRowClick={(x) => openDesignation(x)}
          emptyTitle="No designations yet"
          emptyHint="Add the job titles you use, such as Software Engineer or Accountant."
          columns={[
            {
              key: 'n',
              header: 'Designation',
              render: (x) => (
                <div>
                  <Text size="sm" fw={500}>
                    {x.name_en}
                    {!x.active ? (
                      <Badge ml={6} size="xs" color="gray" variant="light">
                        Inactive
                      </Badge>
                    ) : null}
                  </Text>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {x.code}
                  </Text>
                </div>
              ),
            },
            { key: 'g', header: 'Grade', render: (x) => x.grade ?? '—' },
            { key: 'lv', header: 'Levels', render: (x) => levelsSummary(x.level_ids, levelItems) },
            { key: 'f', header: 'Job family', render: (x) => familyItems.find((f) => f.id === x.job_family_id)?.name_en ?? '—' },
            { key: 'c', header: 'Category', render: (x) => categoryLabel(x.category) },
            { key: 'u', header: 'Department', render: (x) => units.find((u) => u.id === x.org_unit_id)?.name_en ?? 'Any' },
            { key: 'h', header: 'People', align: 'right', render: (x) => <span className="num">{x.headcount}</span> },
            {
              key: 'x',
              header: '',
              align: 'right',
              render: (x) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    onClick={(e) => {
                      e.stopPropagation();
                      setJdFor(x);
                    }}
                    aria-label={`Job description of ${x.name_en}`}
                  >
                    <IconFileText {...ICON} />
                  </ActionIcon>
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDel({ kind: 'designation', id: x.id, name: x.name_en });
                    }}
                    aria-label={`Delete ${x.name_en}`}
                  >
                    <IconTrash {...ICON} />
                  </ActionIcon>
                </Group>
              ),
            },
          ]}
        />
      </div>

      <JobFamilies q={families} onChanged={() => void q.reload()} />

      <ManagedLists branches={q.data?.branches ?? []} />
      <EventCatalogue />

      <div>
        <SectionTitle
          id="branches"
          hint="Offices and sites. Holidays, devices and reports can be set per branch."
          actions={
            <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => openBranch()}>
              New branch
            </Button>
          }
        >
          Branches
        </SectionTitle>
        <DataTable
          rows={q.data?.branches ?? []}
          rowKey={(x) => x.id}
          loading={q.loading}
          error={q.error}
          onRowClick={(x) => openBranch(x)}
          emptyTitle="No branches yet"
          emptyHint="Add your head office first."
          columns={[
            {
              key: 'n',
              header: 'Branch',
              render: (x) => (
                <div>
                  <Text size="sm" fw={500}>
                    {x.name_en}
                  </Text>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {x.code}
                  </Text>
                </div>
              ),
            },
            { key: 'a', header: 'Address', render: (x) => x.address ?? '—' },
            { key: 'di', header: 'District', render: (x) => x.district || '—' },
            { key: 'hd', header: 'Head', render: (x) => x.head_name ?? '—' },
            {
              key: 'h',
              header: 'People',
              align: 'right',
              render: (x) =>
                x.headcount ? (
                  <Anchor
                    component={Link}
                    to={withFilters('/employees', { branchId: x.id })}
                    size="sm"
                    className="num"
                    aria-label={`${plural(x.headcount, 'person', 'people')} in ${x.name_en}. Open the list`}
                  >
                    {x.headcount}
                  </Anchor>
                ) : (
                  <span className="num">0</span>
                ),
            },
            {
              key: 'x',
              header: '',
              align: 'right',
              render: (x) => (
                <ActionIcon
                  variant="subtle"
                  color="red"
                  onClick={(e) => {
                    e.stopPropagation();
                    setDel({ kind: 'branch', id: x.id, name: x.name_en });
                  }}
                  aria-label={`Delete ${x.name_en}`}
                >
                  <IconTrash {...ICON} />
                </ActionIcon>
              ),
            },
          ]}
        />
      </div>

      <Paper withBorder p="lg">
        {policy.data && !policy.data.policy.makerChecker ? (
          <Alert color="orange" variant="light" mb="md" title="Second approval is off">
            One HR person can change anyone's bank account, PAN, salary or job record on their own.
            {isAdmin ? '' : ' Only an administrator can switch it back on.'}
          </Alert>
        ) : null}
        <Switch
          checked={!!policy.data?.policy.makerChecker}
          disabled={!policy.data || !isAdmin}
          label="Second HR approval for bank, ID, salary and job changes"
          description={`When on, a change to someone's bank account, PAN or ID numbers, a new salary, or a promotion, salary revision or separation recorded by one HR person waits until a different HR person approves it.${isAdmin ? '' : ' Only an administrator can change this.'}`}
          onChange={async (e) => {
            const on = e.currentTarget.checked;
            if (!on) {
              setMcOff('');
              return;
            }
            try {
              await people.setPolicy({ makerChecker: true });
              toast.ok('Second approval turned on.');
              await policy.reload();
            } catch (err) {
              toast.err(err);
            }
          }}
        />
        {mcOff !== null ? (
          <Stack gap="sm" mt="md">
            <TextInput
              label="Why switch the second approval off?"
              description="Required. The reason is recorded in the audit log and sent to the other administrators."
              value={mcOff}
              onChange={(e) => setMcOff(e.currentTarget.value)}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setMcOff(null)}>
                Keep it on
              </Button>
              <Button
                color="red"
                disabled={mcOff.trim().length < 10}
                onClick={async () => {
                  try {
                    await people.setPolicy({ makerChecker: false, reason: mcOff.trim() });
                    toast.ok('Second approval turned off.');
                    setMcOff(null);
                    await policy.reload();
                  } catch (err) {
                    toast.err(err);
                  }
                }}
              >
                Switch off
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Paper>

      <Drawer
        opened={!!edit}
        onClose={() => setEdit(null)}
        size="md"
        title={
          edit ? `${edit.draft.id ? 'Edit' : 'New'} ${edit.kind === 'unit' ? (UNIT_KIND_LABEL[d.kind] ?? 'department') : edit.kind}` : ''
        }
      >
        {edit ? (
          <Stack gap="md">
            {edit.kind === 'unit' ? (
              <SegmentedControl
                value={str('kind') || 'department'}
                onChange={(v) => set('kind', v)}
                data={UNIT_KINDS}
                fullWidth
                size="xs"
                aria-label="Kind of unit"
              />
            ) : null}
            <TextInput label="Name" required value={str('nameEn')} onChange={(e) => set('nameEn', e.currentTarget.value)} />
            <TextInput
              label="Code"
              required
              description="Short and unique, e.g. ENG or KTM"
              value={str('code')}
              onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
              maxLength={20}
            />
            {edit.kind === 'unit' ? (
              <>
                <Select
                  label="Part of"
                  placeholder="Top level"
                  clearable
                  searchable
                  value={d.parentId ?? null}
                  onChange={(v) => set('parentId', v)}
                  data={unitOptions(edit.draft.id)}
                />
                <Select
                  label="Branch"
                  placeholder="All branches"
                  clearable
                  value={d.branchId ?? null}
                  onChange={(v) => set('branchId', v)}
                  data={(q.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
                />
                <Select
                  label="Cost centre"
                  placeholder="As the unit above"
                  description="Labour cost of the people here goes to this cost centre unless their own assignment names one."
                  clearable
                  searchable
                  value={d.costCentreId ?? null}
                  onChange={(v) => set('costCentreId', v)}
                  data={(centres.data?.costCentres ?? [])
                    .filter((c) => c.active || c.id === d.costCentreId)
                    .map((c) => ({ value: c.id, label: `${c.code} · ${c.name_en}` }))}
                />
              </>
            ) : null}
            {edit.kind === 'designation' ? (
              <>
                <Group grow>
                  <TextInput
                    label="Grade"
                    placeholder="e.g. G5"
                    value={str('grade')}
                    onChange={(e) => set('grade', e.currentTarget.value)}
                  />
                  <NumberInput
                    label="Job level"
                    min={1}
                    max={20}
                    value={d.jobLevel ?? ''}
                    onChange={(v) => set('jobLevel', v === '' ? null : Number(v))}
                  />
                </Group>
                <MultiSelect
                  label="Levels"
                  description="The levels this job title is open to; none means any level. People on another level are flagged, not refused."
                  placeholder={d.levelIds?.length ? undefined : 'Any level'}
                  searchable
                  clearable
                  value={d.levelIds ?? []}
                  onChange={(v) => set('levelIds', v)}
                  data={levelChoices(levelItems, d.levelIds)}
                  nothingFoundMessage="No level by that name (Levels, below)"
                />
                <Group grow>
                  <Select
                    label="Job family"
                    placeholder="—"
                    clearable
                    searchable
                    value={d.familyId ?? null}
                    onChange={(v) => set('familyId', v)}
                    data={familyItems.filter((f) => f.active || f.id === d.familyId).map((f) => ({ value: f.id, label: f.name_en }))}
                  />
                  <Select
                    label="Category"
                    placeholder="—"
                    clearable
                    value={d.category ?? null}
                    onChange={(v) => set('category', v)}
                    data={TITLE_CATEGORIES}
                  />
                </Group>
                <NumberInput
                  label="Order"
                  description="Orders job titles in lists: lower first."
                  min={0}
                  max={9999}
                  allowDecimal={false}
                  value={d.sortOrder ?? ''}
                  onChange={(v) => set('sortOrder', v === '' ? '' : Number(v))}
                />
                <Select
                  label="Department"
                  placeholder="Any department"
                  clearable
                  searchable
                  value={d.orgUnitId ?? null}
                  onChange={(v) => set('orgUnitId', v)}
                  data={unitOptions()}
                />
                <Switch
                  label="Active"
                  description="Inactive designations stay on the people who hold them but are not offered for new changes."
                  checked={d.active !== false}
                  onChange={(e) => set('active', e.currentTarget.checked)}
                />
              </>
            ) : null}
            {edit.kind === 'branch' ? (
              <>
                <Textarea
                  label="Address"
                  autosize
                  minRows={2}
                  value={str('address')}
                  onChange={(e) => set('address', e.currentTarget.value)}
                />
                <TextInput label="Phone" value={str('phone')} onChange={(e) => set('phone', e.currentTarget.value)} />
                <TextInput
                  label="District"
                  description="Holidays given to a district (Indra Jatra for the Kathmandu valley, for example) apply to this branch's employees when it matches"
                  value={str('district')}
                  onChange={(e) => set('district', e.currentTarget.value)}
                />
                <TextInput label="Province" value={str('province')} onChange={(e) => set('province', e.currentTarget.value)} />
                <TextInput label="Municipality" value={str('municipality')} onChange={(e) => set('municipality', e.currentTarget.value)} />
                <Select
                  label="Mobile check-in"
                  description="Clocking in from the app on a phone"
                  data={CHANNEL_OPTIONS}
                  allowDeselect={false}
                  value={d.mobileClockIn ?? 'default'}
                  onChange={(v) => set('mobileClockIn', v)}
                />
                <Select
                  label="Web check-in"
                  description="Clocking in from a web browser"
                  data={CHANNEL_OPTIONS}
                  allowDeselect={false}
                  value={d.webClockIn ?? 'default'}
                  onChange={(v) => set('webClockIn', v)}
                />
              </>
            ) : null}
            {edit.kind !== 'designation' ? (
              <TextInput
                label="Head"
                readOnly
                value={d.headName ?? 'No head yet'}
                description={
                  <>
                    Heads, regular or acting, are appointed through approval on <Link to="/employees/heads">Heads</Link>.
                  </>
                }
              />
            ) : null}
            {edit.kind !== 'branch' ? (
              <Textarea
                label="Description"
                autosize
                minRows={2}
                value={str('description')}
                onChange={(e) => set('description', e.currentTarget.value)}
              />
            ) : null}
            <Group justify="flex-end" mt="sm">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy} disabled={!str('nameEn').trim() || !str('code').trim()}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title={`Delete ${del?.name ?? ''}?`}
        confirmLabel="Delete"
        message="This cannot be undone. Anything still assigned to it must be moved first."
        onConfirm={remove}
      />
      <JdEditor designation={jdFor} onClose={() => setJdFor(null)} />
    </Stack>
  );
}
