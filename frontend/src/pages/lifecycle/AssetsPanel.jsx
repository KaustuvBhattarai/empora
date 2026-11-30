import { Anchor, Button, Group, Modal, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, Textarea } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useDebouncedValue } from '@mantine/hooks';
import { IconDownload, IconPlus, IconSearch, IconUpload } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { lifecycle } from '../../api/lifecycle';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { AssetImport } from './AssetImport';

const ICON = { size: 16, stroke: 1.6 };
const CONDITIONS = [
  { value: 'new', label: 'New' },
  { value: 'good', label: 'Good' },
  { value: 'fair', label: 'Fair' },
  { value: 'poor', label: 'Poor' },
  { value: 'damaged', label: 'Damaged' },
  { value: 'lost', label: 'Lost' },
];
const STATUS_TONE = { available: 'success', assigned: 'info', retired: 'neutral', given_away: 'neutral' };
const STATUS_LABEL = { available: 'Available', assigned: 'With someone', retired: 'Retired', given_away: 'Given away' };
const STATUSES = ['all', 'assigned', 'available', 'retired', 'given_away'];
// What became of the asset at its return (Rigo's return treatment).
const TREATMENTS = [
  { value: 'returned', label: 'Returned' },
  { value: 'personal_use', label: 'Personal use' },
  { value: 'disposed', label: 'Disposed' },
];
const TREATMENT_LABEL = Object.fromEntries(TREATMENTS.map((t) => [t.value, t.label]));

/** The asset type, with a way to add a new type on the spot (the API could, the screen could not: audit 04 §13 C11). */
function AssetTypeField({ value, onChange, types, onAdded }) {
  const [adding, setAdding] = useState(null);
  const [busy, setBusy] = useState(false);
  if (adding !== null)
    return (
      <Group gap="xs" align="flex-end" wrap="nowrap">
        <TextInput
          label="New asset type"
          placeholder="e.g. Laptop"
          value={adding}
          onChange={(e) => setAdding(e.currentTarget.value)}
          maxLength={80}
          style={{ flex: 1 }}
          data-autofocus
        />
        <Button variant="default" onClick={() => setAdding(null)}>
          Cancel
        </Button>
        <Button
          loading={busy}
          disabled={!adding.trim()}
          onClick={async () => {
            setBusy(true);
            try {
              const r = await lifecycle.createAssetType(adding.trim());
              await onAdded();
              onChange(r.type.id);
              toast.ok(`Asset type "${r.type.name}" added.`);
              setAdding(null);
            } catch (e) {
              toast.err(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Add
        </Button>
      </Group>
    );
  return (
    <Select
      label="Type"
      value={value ?? null}
      onChange={onChange}
      data={(types ?? []).map((t) => ({ value: t.id, label: t.name }))}
      clearable
      description={
        <Anchor component="button" type="button" size="xs" onClick={() => setAdding('')}>
          Add a new type
        </Anchor>
      }
    />
  );
}

/** One asset: change its details, retire it or bring it back, and see who held it when (the asset history). */
function AssetDetail({ asset, types, onTypesChanged, onClose, onChanged }) {
  const history = useQuery(() => lifecycle.assetHistory(asset.id), [asset.id]);
  const [f, setF] = useState({
    name: asset.name,
    typeId: asset.type_id ?? null,
    serial: asset.serial ?? '',
    condition: asset.condition,
    purchaseDate: asset.purchase_date ?? null,
    cost: asset.cost ?? '',
    notes: asset.notes ?? '',
  });
  const [busy, setBusy] = useState(false);
  const save = async (extra, msg) => {
    setBusy(true);
    try {
      await lifecycle.updateAsset(
        asset.id,
        extra ?? {
          name: f.name.trim(),
          typeId: f.typeId ?? null,
          serial: f.serial.trim() || null,
          condition: f.condition,
          purchaseDate: f.purchaseDate ?? null,
          cost: f.cost ? Number(f.cost).toFixed(2) : null,
          notes: f.notes.trim() || null,
        },
      );
      toast.ok(msg ?? 'Asset updated.');
      await onChanged();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.currentTarget.value })} />
        <AssetTypeField value={f.typeId} onChange={(v) => setF({ ...f, typeId: v })} types={types} onAdded={onTypesChanged} />
        <TextInput label="Serial number" value={f.serial} onChange={(e) => setF({ ...f, serial: e.currentTarget.value })} />
        <Select
          label="Condition"
          value={f.condition}
          allowDeselect={false}
          onChange={(v) => v && setF({ ...f, condition: v })}
          data={CONDITIONS}
        />
        <DateField label="Purchased" value={f.purchaseDate} onChange={(v) => setF({ ...f, purchaseDate: v })} />
        <TextInput label="Cost (NPR)" value={f.cost} onChange={(e) => setF({ ...f, cost: e.currentTarget.value.replace(/[^\d.]/g, '') })} />
      </SimpleGrid>
      <Textarea label="Notes" value={f.notes} onChange={(e) => setF({ ...f, notes: e.currentTarget.value })} autosize minRows={1} />
      <Group justify="space-between">
        {asset.status === 'available' ? (
          <Button variant="subtle" color="red" loading={busy} onClick={() => save({ status: 'retired' }, 'Asset retired.')}>
            Retire asset
          </Button>
        ) : asset.status === 'retired' || asset.status === 'given_away' ? (
          <Button variant="subtle" loading={busy} onClick={() => save({ status: 'available' }, 'Asset is available again.')}>
            Make available again
          </Button>
        ) : (
          <Text size="xs" c="dimmed">
            Record the return before retiring it.
          </Text>
        )}
        <Button loading={busy} disabled={!f.name.trim()} onClick={() => save()}>
          Save changes
        </Button>
      </Group>
      <div>
        <SectionTitle hint="Every hand-over and return of this asset.">History</SectionTitle>
        <DataTable
          rows={history.data?.history ?? []}
          rowKey={(h) => h.id}
          loading={history.loading}
          error={history.error}
          onRetry={() => void history.reload()}
          emptyTitle="Never handed over"
          emptyHint="Hand-overs and returns appear here."
          columns={[
            {
              key: 'who',
              header: 'Held by',
              render: (h) => (
                <Text size="sm">
                  {h.name_en}{' '}
                  <Text span size="xs" c="dimmed" ff="monospace">
                    {h.emp_code}
                  </Text>
                </Text>
              ),
            },
            { key: 'out', header: 'From', render: (h) => <span className="num">{fmtAd(h.assigned_on)}</span> },
            {
              key: 'in',
              header: 'Returned',
              render: (h) =>
                h.returned_on ? (
                  <Text size="sm">
                    <span className="num">{fmtAd(h.returned_on)}</span>
                    {h.return_treatment && h.return_treatment !== 'returned'
                      ? `, ${TREATMENT_LABEL[h.return_treatment].toLowerCase()}`
                      : ''}
                  </Text>
                ) : (
                  'Still held'
                ),
            },
            {
              key: 'cond',
              header: 'Condition',
              render: (h) => (
                <Text size="sm" tt="capitalize">
                  {h.condition_out ?? '—'}
                  {h.condition_in ? ` → ${h.condition_in}` : ''}
                </Text>
              ),
            },
          ]}
        />
      </div>
    </Stack>
  );
}

/** Company assets (laptops, phones, ID cards) and who holds them. Assets still held block an exit from completing. */
export function AssetsPanel() {
  // Filters in the URL (`status`, `search`, the holder's `branchId`, `orgUnitId` and `jobLevel`); the search is written a
  // moment after typing stops.
  const [f, setFilters] = useUrlFilters({ status: 'all', search: '', branchId: '', orgUnitId: '', jobLevel: '' });
  const status = STATUSES.includes(f.status) ? f.status : 'all';
  const search = f.search.trim();
  const [searchInput, setSearchInput] = useState(f.search);
  const [typed] = useDebouncedValue(searchInput, 300);
  useEffect(() => {
    if (typed !== f.search) setFilters({ search: typed });
  }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps
  const params = {
    ...(status !== 'all' ? { status } : {}),
    ...(search ? { search } : {}),
    ...(f.branchId ? { branchId: f.branchId } : {}),
    ...(f.orgUnitId ? { orgUnitId: f.orgUnitId } : {}),
    ...(f.jobLevel ? { jobLevel: f.jobLevel } : {}),
  };
  const filtered = Object.keys(params).length > 0;
  const q = useQuery(() => lifecycle.assets(params), [status, search, f.branchId, f.orgUnitId, f.jobLevel]);
  const types = useQuery(() => lifecycle.assetTypes(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [importing, setImporting] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [create, setCreate] = useState(null);
  const [assign, setAssign] = useState(null);
  const [ret, setRet] = useState(null);
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn, ok, close) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      close();
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <SectionTitle
        hint="Hand equipment to people and record its return. Someone cannot finish their exit while they still hold an asset."
        actions={
          <Group gap="xs">
            <Button
              size="sm"
              variant="default"
              leftSection={<IconDownload {...ICON} />}
              loading={downloading}
              onClick={async () => {
                setDownloading(true);
                try {
                  await lifecycle.assetsCsv(params);
                } catch (e) {
                  toast.err(e);
                } finally {
                  setDownloading(false);
                }
              }}
            >
              Download
            </Button>
            <Button size="sm" variant="default" leftSection={<IconUpload {...ICON} />} onClick={() => setImporting(true)}>
              Import
            </Button>
            <Button
              size="sm"
              leftSection={<IconPlus {...ICON} />}
              onClick={() => setCreate({ tag: '', name: '', typeId: null, serial: '', condition: 'good', purchaseDate: null, cost: '' })}
            >
              Add asset
            </Button>
          </Group>
        }
      >
        Assets
      </SectionTitle>
      <Group gap="sm" wrap="wrap">
        <SegmentedControl
          value={status}
          onChange={(v) => setFilters({ status: v })}
          aria-label="Which assets"
          data={STATUSES.map((s) => ({ value: s, label: s === 'all' ? 'All' : STATUS_LABEL[s] }))}
        />
        <Select
          aria-label="Holder's branch"
          placeholder="All branches"
          clearable
          searchable
          value={f.branchId || null}
          onChange={(v) => setFilters({ branchId: v ?? '' })}
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          w={180}
        />
        <Select
          aria-label="Holder's department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
          data={(units.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
          w={200}
        />
        <Select
          aria-label="Holder's level"
          placeholder="All levels"
          clearable
          searchable
          value={f.jobLevel || null}
          onChange={(v) => setFilters({ jobLevel: v ?? '' })}
          data={q.data?.levels ?? (f.jobLevel ? [f.jobLevel] : [])}
          w={160}
        />
        <TextInput
          placeholder="Search tag, name or serial"
          aria-label="Search assets"
          leftSection={<IconSearch {...ICON} />}
          data-list-search
          aria-keyshortcuts="/"
          value={searchInput}
          onChange={(e) => setSearchInput(e.currentTarget.value)}
          w={260}
        />
      </Group>
      <DataTable
        rows={q.data?.assets ?? []}
        rowKey={(a) => a.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        onRowClick={(a) => setDetail(a)}
        rowLabel={(a) => `Open ${a.name} (${a.tag})`}
        emptyTitle={filtered ? 'No assets match these filters' : 'No assets recorded'}
        emptyHint={filtered ? 'Clear the filters or pick All.' : 'Add laptops, phones and ID cards to track who holds them.'}
        columns={[
          {
            key: 'tag',
            header: 'Asset',
            render: (a) => (
              <div>
                <Text size="sm" fw={500}>
                  {a.name}
                </Text>
                <Text size="xs" c="dimmed" ff="monospace">
                  {a.tag}
                  {a.serial ? `, ${a.serial}` : ''}
                </Text>
              </div>
            ),
          },
          { key: 'type', header: 'Type', render: (a) => a.type_name ?? '—' },
          {
            key: 'status',
            header: 'Status',
            render: (a) => <StatusPill tone={STATUS_TONE[a.status] ?? 'neutral'}>{STATUS_LABEL[a.status] ?? a.status}</StatusPill>,
          },
          {
            key: 'holder',
            header: 'Held by',
            render: (a) =>
              a.employee_name ? (
                <div>
                  <Text size="sm">{a.employee_name}</Text>
                  <Text size="xs" c="dimmed">
                    {[a.department_name ?? a.branch_name, `since ${fmtAd(a.assigned_on)}`].filter(Boolean).join(', ')}
                  </Text>
                </div>
              ) : (
                <Text size="sm" c="dimmed">
                  —
                </Text>
              ),
          },
          {
            key: 'cond',
            header: 'Condition',
            render: (a) => (
              <Text size="sm" tt="capitalize">
                {a.condition}
              </Text>
            ),
          },
          { key: 'cost', header: 'Cost', align: 'right', render: (a) => <span className="num">{a.cost ? fmtMoney(a.cost) : '—'}</span> },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (a) =>
              a.status === 'assigned' ? (
                <Button
                  size="xs"
                  variant="default"
                  onClick={() => setRet({ asset: a, condition: a.condition, treatment: 'returned', on: todayNpt(), notes: '' })}
                >
                  Record return
                </Button>
              ) : a.status === 'available' ? (
                <Button size="xs" variant="default" onClick={() => setAssign({ asset: a, employeeId: null, on: todayNpt(), notes: '' })}>
                  Hand over
                </Button>
              ) : null,
          },
        ]}
      />

      <Modal opened={!!create} onClose={() => setCreate(null)} title="Add asset" centered size="lg">
        {create ? (
          <Stack>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput
                label="Asset tag"
                placeholder="LT-001"
                value={create.tag ?? ''}
                onChange={(e) => setCreate({ ...create, tag: e.currentTarget.value })}
                required
              />
              <TextInput
                label="Name"
                placeholder="ThinkPad T14"
                value={create.name ?? ''}
                onChange={(e) => setCreate({ ...create, name: e.currentTarget.value })}
                required
              />
              <AssetTypeField
                value={create.typeId}
                onChange={(v) => setCreate((c) => c && { ...c, typeId: v })}
                types={types.data?.types}
                onAdded={() => types.reload()}
              />
              <TextInput
                label="Serial number"
                value={create.serial ?? ''}
                onChange={(e) => setCreate({ ...create, serial: e.currentTarget.value })}
              />
              <Select
                label="Condition"
                value={create.condition ?? 'good'}
                allowDeselect={false}
                onChange={(v) => v && setCreate({ ...create, condition: v })}
                data={CONDITIONS.filter((c) => c.value !== 'lost')}
              />
              <DateField
                label="Purchased"
                value={create.purchaseDate ?? null}
                onChange={(v) => setCreate({ ...create, purchaseDate: v })}
              />
              <TextInput
                label="Cost (NPR)"
                value={create.cost ?? ''}
                onChange={(e) => setCreate({ ...create, cost: e.currentTarget.value.replace(/[^\d.]/g, '') })}
              />
            </SimpleGrid>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setCreate(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                disabled={!create.tag?.trim() || !create.name?.trim()}
                onClick={() =>
                  run(
                    () =>
                      lifecycle.createAsset({
                        tag: create.tag.trim(),
                        name: create.name.trim(),
                        typeId: create.typeId ?? null,
                        serial: create.serial?.trim() || null,
                        condition: create.condition ?? 'good',
                        purchaseDate: create.purchaseDate ?? null,
                        cost: create.cost ? Number(create.cost).toFixed(2) : null,
                      }),
                    'Asset added.',
                    () => setCreate(null),
                  )
                }
              >
                Add asset
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Drawer
        opened={!!detail}
        onClose={() => setDetail(null)}
        size="lg"
        title={
          detail ? (
            <div>
              <Text fw={600}>{detail.name}</Text>
              <Text size="xs" c="dimmed" ff="monospace">
                {detail.tag}
              </Text>
            </div>
          ) : (
            'Asset'
          )
        }
      >
        {detail ? (
          <AssetDetail
            key={detail.id}
            asset={detail}
            types={types.data?.types}
            onTypesChanged={() => types.reload()}
            onClose={() => setDetail(null)}
            onChanged={() => q.reload()}
          />
        ) : null}
      </Drawer>

      <Modal opened={!!assign} onClose={() => setAssign(null)} title={assign ? `Hand over ${assign.asset.name}` : ''} centered>
        {assign ? (
          <Stack>
            <EmployeePicker value={assign.employeeId} onChange={(id) => setAssign({ ...assign, employeeId: id })} required />
            <DateField label="Handed over on" value={assign.on} onChange={(v) => setAssign({ ...assign, on: v })} />
            <Textarea
              label="Notes"
              value={assign.notes}
              onChange={(e) => setAssign({ ...assign, notes: e.currentTarget.value })}
              autosize
              minRows={1}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAssign(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                disabled={!assign.employeeId}
                onClick={() =>
                  run(
                    () =>
                      lifecycle.assignAsset(assign.asset.id, {
                        employeeId: assign.employeeId,
                        ...(assign.on ? { assignedOn: assign.on } : {}),
                        notes: assign.notes || null,
                      }),
                    'Asset handed over.',
                    () => setAssign(null),
                  )
                }
              >
                Hand over
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal opened={!!ret} onClose={() => setRet(null)} title={ret ? `Return of ${ret.asset.name}` : ''} centered>
        {ret ? (
          <Stack>
            <Text size="sm" c="dimmed">
              From {ret.asset.employee_name}. Personal use: they keep it and the asset is marked given away. Disposed, or a condition of
              Lost: the asset is retired.
            </Text>
            <SegmentedControl
              aria-label="Return treatment"
              value={ret.treatment}
              onChange={(v) => setRet({ ...ret, treatment: v })}
              data={TREATMENTS}
              fullWidth
            />
            <Select
              label="Condition on return"
              value={ret.condition}
              allowDeselect={false}
              onChange={(v) => v && setRet({ ...ret, condition: v })}
              data={CONDITIONS}
            />
            <DateField label="Returned on" value={ret.on} onChange={(v) => setRet({ ...ret, on: v })} />
            <Textarea
              label="Notes"
              value={ret.notes}
              onChange={(e) => setRet({ ...ret, notes: e.currentTarget.value })}
              autosize
              minRows={1}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRet(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                onClick={() =>
                  run(
                    () =>
                      lifecycle.returnAsset(ret.asset.id, {
                        condition: ret.condition,
                        treatment: ret.treatment,
                        ...(ret.on ? { returnedOn: ret.on } : {}),
                        notes: ret.notes || null,
                      }),
                    'Return recorded.',
                    () => setRet(null),
                  )
                }
              >
                Record return
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <AssetImport
        opened={importing}
        onClose={() => setImporting(false)}
        onLoaded={() => {
          void q.reload();
          void types.reload();
        }}
      />
    </Stack>
  );
}
