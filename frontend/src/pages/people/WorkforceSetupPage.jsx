import { Anchor, Button, Group, MultiSelect, Select, SimpleGrid, Stack, Switch, Tabs, Text, Textarea, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ENGAGEMENT_LABEL, LICENCE_STATE, workforce } from '../../api/workforce';
import { leave as leaveApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { StatStrip } from '../../components/Kpi';
import { fmtAd } from '../../lib/format';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };
const blankToNull = (v) => (typeof v === 'string' && v.trim() === '' ? null : v);

/** A drawer with the form of one row (the inputs are its children). */
function EditDrawer({ title, draft, setDraft, onSave, busy, children }) {
  return (
    <Drawer opened={!!draft} onClose={() => setDraft(null)} position="right" size="md" title={title}>
      {draft ? (
        <Stack gap="md">
          {children}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDraft(null)}>
              Cancel
            </Button>
            <Button onClick={onSave} loading={busy}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}

function CostCentresTab() {
  const q = useQuery(() => workforce.costCentres(), []);
  const [draft, setDraft] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = q.data?.costCentres ?? [];
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const open = (c) =>
    setDraft(
      c
        ? {
            id: c.id,
            code: c.code,
            nameEn: c.name_en,
            nameNe: c.name_ne ?? '',
            parentId: c.parent_id,
            active: c.active,
            note: c.note ?? '',
          }
        : { code: '', nameEn: '', nameNe: '', parentId: null, active: true, note: '' },
    );
  const save = async () => {
    setBusy(true);
    try {
      const { id, ...rest } = draft;
      const body = { ...rest, nameNe: blankToNull(rest.nameNe), note: blankToNull(rest.note) };
      if (id) await workforce.updateCostCentre(id, body);
      else await workforce.createCostCentre(body);
      toast.ok('Saved.');
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const byId = Object.fromEntries(rows.map((c) => [c.id, c]));
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          Labour cost is totalled by cost centre. A unit in Org structure gives its people a default; an employee&apos;s own placement wins
          over it.
        </Text>
        <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => open(null)}>
          New cost centre
        </Button>
      </Group>
      <DataTable
        rows={rows}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={(c) => open(c)}
        rowLabel={(c) => `Edit ${c.code}`}
        emptyTitle="No cost centres yet"
        emptyHint="Add one per plant, line or service department, then set them on units in Org structure."
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (c) => (
              <Text ff="monospace" size="sm">
                {c.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (c) => c.name_en },
          { key: 'parent', header: 'Part of', render: (c) => (c.parent_id ? (byId[c.parent_id]?.code ?? '—') : '—') },
          { key: 'units', header: 'Units', align: 'right', render: (c) => c.units },
          { key: 'people', header: 'People (own)', align: 'right', render: (c) => c.people },
          {
            key: 'active',
            header: 'Status',
            render: (c) => <StatusPill tone={c.active ? 'success' : 'neutral'}>{c.active ? 'Active' : 'Inactive'}</StatusPill>,
          },
          {
            key: 'actions',
            render: (c) => (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => setDel(c)}>
                Delete
              </Button>
            ),
          },
        ]}
      />
      <EditDrawer title={draft?.id ? 'Edit cost centre' : 'New cost centre'} draft={draft} setDraft={setDraft} onSave={save} busy={busy}>
        {draft ? (
          <>
            <TextInput
              label="Code"
              required
              maxLength={20}
              value={draft.code}
              onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
            />
            <TextInput label="Name" required value={draft.nameEn} onChange={(e) => set('nameEn', e.currentTarget.value)} />
            <TextInput label="Name in Nepali" value={draft.nameNe} onChange={(e) => set('nameNe', e.currentTarget.value)} />
            <Select
              label="Part of"
              placeholder="Top level"
              clearable
              searchable
              value={draft.parentId}
              onChange={(v) => set('parentId', v)}
              data={rows.filter((c) => c.id !== draft.id).map((c) => ({ value: c.id, label: `${c.code} · ${c.name_en}` }))}
            />
            <Textarea label="Note" autosize minRows={2} value={draft.note} onChange={(e) => set('note', e.currentTarget.value)} />
            <Switch
              label="Active"
              description="Inactive cost centres stay on history but cannot be given to units or people."
              checked={draft.active}
              onChange={(e) => set('active', e.currentTarget.checked)}
            />
          </>
        ) : null}
      </EditDrawer>
      <ConfirmDialog
        opened={!!del}
        title="Delete cost centre"
        message={del ? `Delete ${del.code}? A cost centre that is or was in use cannot be deleted; make it inactive instead.` : ''}
        confirmLabel="Delete"
        onClose={() => setDel(null)}
        onConfirm={async () => {
          try {
            await workforce.deleteCostCentre(del.id);
            toast.ok('Deleted.');
            await q.reload();
          } catch (e) {
            toast.err(e, 'Not deleted');
          } finally {
            setDel(null);
          }
        }}
      />
    </Stack>
  );
}

/** A small CRUD list: rows from `load`, a drawer for one row, delete with a confirmation. */
function useCrud(load, key) {
  const q = useQuery(load, []);
  const [draft, setDraft] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const run = async (fn, ok = 'Saved.') => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return { q, rows: q.data?.[key] ?? [], draft, setDraft, del, setDel, busy, set, run };
}

const OT_OPTIONS = [
  { value: 'inherit', label: "Each person's own setting" },
  { value: 'yes', label: 'Overtime paid' },
  { value: 'no', label: 'No overtime' },
];

function CategoriesTab() {
  const c = useCrud(() => workforce.categories(), 'categories');
  const types = useQuery(() => leaveApi.types(), []);
  const leaveOptions = (types.data?.types ?? []).map((t) => ({ value: t.code, label: `${t.code} · ${t.name_en}` }));
  const open = (r) =>
    c.setDraft(
      r
        ? {
            id: r.id,
            code: r.code,
            nameEn: r.name_en,
            description: r.description ?? '',
            payrollEligible: r.payroll_eligible,
            ot: r.ot_eligible === null ? 'inherit' : r.ot_eligible ? 'yes' : 'no',
            limitLeave: r.leave_codes !== null,
            leaveCodes: r.leave_codes ?? [],
            active: r.active,
          }
        : { code: '', nameEn: '', description: '', payrollEligible: true, ot: 'inherit', limitLeave: false, leaveCodes: [], active: true },
    );
  const save = () => {
    const { id, ot, limitLeave, ...rest } = c.draft;
    const body = {
      ...rest,
      description: rest.description.trim() || null,
      otEligible: ot === 'inherit' ? null : ot === 'yes',
      leaveCodes: limitLeave ? rest.leaveCodes : null,
    };
    return c.run(() => (id ? workforce.updateCategory(id, body) : workforce.createCategory(body)));
  };
  const d = c.draft;
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          Your own list. A category can leave its people out of pay runs, override overtime eligibility and limit the leave types that
          apply. These are your company&apos;s settings; check them against your agreements before relying on them.
        </Text>
        <Group gap="xs">
          <Button size="xs" variant="default" onClick={() => c.run(() => workforce.addStarterCategories(), 'Usual categories added.')}>
            Add the usual categories
          </Button>
          <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => open(null)}>
            New category
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={c.rows}
        rowKey={(r) => r.id}
        loading={c.q.loading}
        error={c.q.error}
        onRetry={c.q.reload}
        onRowClick={open}
        rowLabel={(r) => `Edit ${r.name_en}`}
        emptyTitle="No worker categories yet"
        emptyHint="Add the usual ones (permanent, temporary, casual, trainee, apprentice, substitute) and adjust them."
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (r) => (
              <Text ff="monospace" size="sm">
                {r.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (r) => r.name_en },
          { key: 'pay', header: 'Pay runs', render: (r) => (r.payroll_eligible ? 'Included' : 'Left out') },
          { key: 'ot', header: 'Overtime', render: (r) => (r.ot_eligible === null ? 'Per person' : r.ot_eligible ? 'Paid' : 'None') },
          { key: 'leave', header: 'Leave types', render: (r) => (r.leave_codes === null ? 'All' : r.leave_codes.join(', ') || 'None') },
          { key: 'people', header: 'People', align: 'right', render: (r) => r.people },
          {
            key: 'active',
            header: 'Status',
            render: (r) => <StatusPill tone={r.active ? 'success' : 'neutral'}>{r.active ? 'Active' : 'Inactive'}</StatusPill>,
          },
          {
            key: 'actions',
            render: (r) => (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => c.setDel(r)}>
                Delete
              </Button>
            ),
          },
        ]}
      />
      <EditDrawer
        title={d?.id ? 'Edit worker category' : 'New worker category'}
        draft={d}
        setDraft={c.setDraft}
        onSave={save}
        busy={c.busy}
      >
        {d ? (
          <>
            <TextInput
              label="Code"
              required
              maxLength={20}
              value={d.code}
              onChange={(e) => c.set('code', e.currentTarget.value.toUpperCase())}
            />
            <TextInput label="Name" required value={d.nameEn} onChange={(e) => c.set('nameEn', e.currentTarget.value)} />
            <Textarea
              label="What it means"
              autosize
              minRows={2}
              value={d.description}
              onChange={(e) => c.set('description', e.currentTarget.value)}
            />
            <Switch
              label="Paid through payroll"
              description="Off: people of this category are left out of pay runs (pre-flight lists them)."
              checked={d.payrollEligible}
              onChange={(e) => c.set('payrollEligible', e.currentTarget.checked)}
            />
            <Select label="Overtime" data={OT_OPTIONS} value={d.ot} onChange={(v) => c.set('ot', v ?? 'inherit')} allowDeselect={false} />
            <Switch
              label="Only some leave types"
              description="Off: every leave type applies, as for anyone else."
              checked={d.limitLeave}
              onChange={(e) => c.set('limitLeave', e.currentTarget.checked)}
            />
            {d.limitLeave ? (
              <MultiSelect
                label="Leave types that apply"
                data={leaveOptions}
                value={d.leaveCodes}
                onChange={(v) => c.set('leaveCodes', v)}
                searchable
              />
            ) : null}
            <Switch label="Active" checked={d.active} onChange={(e) => c.set('active', e.currentTarget.checked)} />
          </>
        ) : null}
      </EditDrawer>
      <ConfirmDialog
        opened={!!c.del}
        title="Delete worker category"
        message={c.del ? `Delete ${c.del.name_en}? A category that was given to anyone cannot be deleted; make it inactive instead.` : ''}
        confirmLabel="Delete"
        onClose={() => c.setDel(null)}
        onConfirm={async () => {
          const r = c.del;
          c.setDel(null);
          await c.run(() => workforce.deleteCategory(r.id), 'Deleted.');
        }}
      />
    </Stack>
  );
}

const CONTRACTOR_TEXT = [
  ['pan', 'PAN'],
  ['licenceNo', 'Licence number'],
  ['contactName', 'Contact person'],
  ['phone', 'Phone'],
  ['email', 'E-mail'],
  ['address', 'Address'],
];

function ContractorsTab() {
  const c = useCrud(() => workforce.contractors(), 'contractors');
  const canOpen = useCanOpen();
  const suppliers = c.rows.filter((r) => r.kind !== 'individual');
  const open = (r) =>
    c.setDraft(
      r
        ? {
            id: r.id,
            code: r.code,
            name: r.name,
            pan: r.pan ?? '',
            licenceNo: r.licence_no ?? '',
            licenceValidFrom: r.licence_valid_from,
            licenceValidTo: r.licence_valid_to,
            contactName: r.contact_name ?? '',
            phone: r.phone ?? '',
            email: r.email ?? '',
            address: r.address ?? '',
            payrollIncluded: r.payroll_included,
            status: r.status,
            note: r.note ?? '',
          }
        : {
            code: '',
            name: '',
            pan: '',
            licenceNo: '',
            licenceValidFrom: null,
            licenceValidTo: null,
            contactName: '',
            phone: '',
            email: '',
            address: '',
            payrollIncluded: false,
            status: 'active',
            note: '',
          },
    );
  const save = () => {
    const { id, ...rest } = c.draft;
    const body = Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, blankToNull(v)]));
    return c.run(() => (id ? workforce.updateContractor(id, body) : workforce.createContractor(body)));
  };
  const d = c.draft;
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          Labour suppliers whose workers work here. Their workers are placed as contract labour on the employee record and stay out of pay
          runs unless the supplier is marked as paid through payroll.
          {canOpen('/contractors/directory') ? (
            <>
              {' '}
              Their bank, VAT and TDS details, and individual contractors, are in{' '}
              <Anchor component={Link} to="/contractors/directory">
                the contractor directory
              </Anchor>
              .
            </>
          ) : null}
        </Text>
        <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => open(null)}>
          New labour supplier
        </Button>
      </Group>
      <DataTable
        rows={suppliers}
        rowKey={(r) => r.id}
        loading={c.q.loading}
        error={c.q.error}
        onRetry={c.q.reload}
        onRowClick={open}
        rowLabel={(r) => `Edit ${r.name}`}
        emptyTitle="No labour suppliers yet"
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (r) => (
              <Text ff="monospace" size="sm">
                {r.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (r) => r.name },
          { key: 'licence', header: 'Licence', render: (r) => r.licence_no ?? '—' },
          {
            key: 'validity',
            header: 'Valid to',
            render: (r) => (
              <Group gap={6} wrap="nowrap">
                <span>{r.licence_valid_to ? fmtAd(r.licence_valid_to) : '—'}</span>
                <StatusPill tone={LICENCE_STATE[r.licence_state]?.tone} size="sm">
                  {LICENCE_STATE[r.licence_state]?.label}
                </StatusPill>
              </Group>
            ),
          },
          { key: 'workers', header: 'Workers now', align: 'right', render: (r) => r.workers },
          { key: 'pay', header: 'Pay runs', render: (r) => (r.payroll_included ? 'Included' : 'Paid by supplier') },
          {
            key: 'status',
            header: 'Status',
            render: (r) => (
              <StatusPill tone={r.status === 'active' ? 'success' : 'neutral'}>{r.status === 'active' ? 'Active' : 'Inactive'}</StatusPill>
            ),
          },
          {
            key: 'actions',
            render: (r) => (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => c.setDel(r)}>
                Delete
              </Button>
            ),
          },
        ]}
      />
      <EditDrawer
        title={d?.id ? 'Edit labour supplier' : 'New labour supplier'}
        draft={d}
        setDraft={c.setDraft}
        onSave={save}
        busy={c.busy}
      >
        {d ? (
          <>
            <TextInput
              label="Code"
              required
              maxLength={20}
              value={d.code}
              onChange={(e) => c.set('code', e.currentTarget.value.toUpperCase())}
            />
            <TextInput label="Name" required value={d.name} onChange={(e) => c.set('name', e.currentTarget.value)} />
            {CONTRACTOR_TEXT.map(([k, l]) => (
              <TextInput key={k} label={l} value={d[k]} onChange={(e) => c.set(k, e.currentTarget.value)} />
            ))}
            <SimpleGrid cols={2}>
              <DateField label="Licence valid from" value={d.licenceValidFrom} onChange={(v) => c.set('licenceValidFrom', v)} />
              <DateField label="Licence valid to" value={d.licenceValidTo} onChange={(v) => c.set('licenceValidTo', v)} />
            </SimpleGrid>
            <Switch
              label="Paid through our payroll"
              description="Off (usual): the supplier pays its workers, so they are left out of pay runs."
              checked={d.payrollIncluded}
              onChange={(e) => c.set('payrollIncluded', e.currentTarget.checked)}
            />
            <Switch
              label="Active"
              checked={d.status === 'active'}
              onChange={(e) => c.set('status', e.currentTarget.checked ? 'active' : 'inactive')}
            />
            <Textarea label="Note" autosize minRows={2} value={d.note} onChange={(e) => c.set('note', e.currentTarget.value)} />
          </>
        ) : null}
      </EditDrawer>
      <ConfirmDialog
        opened={!!c.del}
        title="Delete labour supplier"
        message={
          c.del ? `Delete ${c.del.name}? A supplier whose workers were placed here cannot be deleted; make it inactive instead.` : ''
        }
        confirmLabel="Delete"
        onClose={() => c.setDel(null)}
        onConfirm={async () => {
          const r = c.del;
          c.setDel(null);
          await c.run(() => workforce.deleteContractor(r.id), 'Deleted.');
        }}
      />
    </Stack>
  );
}

function HeadcountTab() {
  const [date, setDate] = useState(null);
  const q = useQuery(() => workforce.headcount(date), [date]);
  const h = q.data;
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap" align="flex-end">
        <Text size="sm" c="dimmed" maw={560}>
          Active people with an assignment on the day, by cost centre, worker category and engagement.
        </Text>
        <DateField label="On" value={date} onChange={setDate} placeholder="Today" w={200} />
      </Group>
      <StatStrip
        label="Headcount"
        stats={[
          { key: 'total', label: 'People', value: h?.total ?? '—' },
          { key: 'direct', label: 'Direct', value: h?.direct ?? '—' },
          { key: 'contract', label: 'Contract labour', value: h?.contractLabour ?? '—' },
        ]}
      />
      <DataTable
        rows={h?.rows ?? []}
        rowKey={(r) => `${r.costCentreId}|${r.workerCategoryId}|${r.engagementType}|${r.contractorId}`}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nobody on that day"
        columns={[
          { key: 'cc', header: 'Cost centre', render: (r) => r.costCentre },
          { key: 'cat', header: 'Category', render: (r) => r.workerCategory },
          { key: 'eng', header: 'Engagement', render: (r) => ENGAGEMENT_LABEL[r.engagementType] ?? r.engagementType },
          { key: 'sup', header: 'Supplier', render: (r) => r.contractor ?? '—' },
          { key: 'n', header: 'People', align: 'right', render: (r) => r.people },
        ]}
      />
    </Stack>
  );
}

const TABS = [
  { value: 'cost-centres', label: 'Cost centres', element: <CostCentresTab /> },
  { value: 'categories', label: 'Worker categories', element: <CategoriesTab /> },
  { value: 'suppliers', label: 'Labour suppliers', element: <ContractorsTab /> },
  { value: 'headcount', label: 'Headcount', element: <HeadcountTab /> },
];

/** HR: the lists the industrial workforce is described with (docs/industrial-baseline.md). */
export default function WorkforceSetupPage() {
  const [f, setFilters] = useUrlFilters({ tab: TABS[0].value });
  const tab = TABS.some((t) => t.value === f.tab) ? f.tab : TABS[0].value;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Workforce setup"
        subtitle="Cost centres, worker categories and labour suppliers for plants and production lines."
      />
      <Tabs value={tab} onChange={(v) => setFilters({ tab: v })} keepMounted={false}>
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        {TABS.map((t) => (
          <Tabs.Panel key={t.value} value={t.value} pt="md">
            {t.element}
          </Tabs.Panel>
        ))}
      </Tabs>
    </Stack>
  );
}
