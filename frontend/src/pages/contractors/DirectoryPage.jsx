import {
  Button,
  Divider,
  Drawer,
  Group,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { contractors as cApi } from '../../api/contractors';
import { LICENCE_STATE, workforce } from '../../api/workforce';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ICON, kindLabel } from './shared';

const blank = (v) => (typeof v === 'string' && v.trim() === '' ? null : v);
const TEXT = [
  ['pan', 'PAN'],
  ['contactName', 'Contact person'],
  ['phone', 'Phone'],
  ['email', 'E-mail'],
  ['address', 'Address'],
];

function draftOf(r, kind) {
  return {
    id: r?.id,
    kind: r?.kind ?? kind,
    code: r?.code ?? '',
    name: r?.name ?? '',
    pan: r?.pan ?? '',
    vatRegistered: r?.vat_registered ?? false,
    vatNo: r?.vat_no ?? '',
    tdsCategory: r?.tds_category ?? null,
    licenceNo: r?.licence_no ?? '',
    licenceValidFrom: r?.licence_valid_from ?? null,
    licenceValidTo: r?.licence_valid_to ?? null,
    contactName: r?.contact_name ?? '',
    phone: r?.phone ?? '',
    email: r?.email ?? '',
    address: r?.address ?? '',
    bankName: r?.bank_name ?? '',
    bankBranch: r?.bank_branch ?? '',
    bankAccountName: r?.bank_account_name ?? '',
    bankAccount: '',
    bankLast4: r?.bank_account_last4 ?? null,
    status: r?.status ?? 'active',
    note: r?.note ?? '',
  };
}

/** Labour suppliers and individual contractors: who is paid, their PAN, VAT and TDS category, and their bank account. */
export default function ContractorDirectoryPage() {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  const [f, setFilters] = useUrlFilters({ kind: 'all' });
  const q = useQuery(() => workforce.contractors(), []);
  const cats = useQuery(() => (hr ? cApi.tdsCategories() : Promise.resolve(null)), [hr]);
  const [d, setD] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = (q.data?.contractors ?? []).filter((r) => f.kind === 'all' || r.kind === f.kind);
  const set = (k, v) => setD((x) => ({ ...x, [k]: v }));
  const supplier = d?.kind === 'labour_supplier';

  const run = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      setD(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = () => {
    const { id, bankLast4, bankAccount, ...rest } = d;
    const body = Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, blank(v)]));
    if (!body.vatRegistered) body.vatNo = null;
    if (!supplier) Object.assign(body, { licenceNo: null, licenceValidFrom: null, licenceValidTo: null });
    if (bankAccount.trim()) body.bankAccount = bankAccount.replace(/\s/g, '');
    return run(() => (id ? workforce.updateContractor(id, body) : workforce.createContractor(body)), 'Saved.');
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Contractor directory"
        subtitle={
          hr
            ? 'Who the company pays outside payroll. Labour suppliers send workers whose attendance is kept here; individual contractors bill for their own work.'
            : 'Who the company pays outside payroll. HR keeps their tax and bank details.'
        }
        actions={
          hr ? (
            <Group gap="xs">
              <Button variant="default" leftSection={<IconPlus {...ICON} />} onClick={() => setD(draftOf(null, 'individual'))}>
                Individual contractor
              </Button>
              <Button leftSection={<IconPlus {...ICON} />} onClick={() => setD(draftOf(null, 'labour_supplier'))}>
                Labour supplier
              </Button>
            </Group>
          ) : null
        }
      />
      <SegmentedControl
        size="xs"
        w="fit-content"
        value={f.kind}
        onChange={(v) => setFilters({ kind: v })}
        aria-label="Show contractors"
        data={[
          { value: 'all', label: 'All' },
          { value: 'labour_supplier', label: 'Labour suppliers' },
          { value: 'individual', label: 'Individuals' },
        ]}
      />
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={hr ? (r) => setD(draftOf(r)) : undefined}
        rowLabel={(r) => `Edit ${r.name}`}
        emptyTitle="No contractors yet"
        emptyHint={hr ? 'Add a labour supplier or an individual contractor.' : undefined}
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
          { key: 'kind', header: 'Type', render: (r) => kindLabel(r.kind) },
          ...(hr
            ? [
                { key: 'pan', header: 'PAN', render: (r) => r.pan ?? '—' },
                { key: 'vat', header: 'VAT', render: (r) => (r.vat_registered ? 'Registered' : '—') },
                {
                  key: 'bank',
                  header: 'Bank',
                  render: (r) => (r.bank_account_last4 ? `${r.bank_name ?? ''} ···${r.bank_account_last4}` : '—'),
                },
                {
                  key: 'licence',
                  header: 'Licence',
                  render: (r) =>
                    r.kind === 'labour_supplier' ? (
                      <StatusPill tone={LICENCE_STATE[r.licence_state]?.tone} size="sm">
                        {LICENCE_STATE[r.licence_state]?.label}
                      </StatusPill>
                    ) : (
                      '—'
                    ),
                },
              ]
            : []),
          { key: 'workers', header: 'Workers now', align: 'right', render: (r) => (r.kind === 'labour_supplier' ? r.workers : '—') },
          {
            key: 'status',
            header: 'Status',
            render: (r) => (
              <StatusPill tone={r.status === 'active' ? 'success' : 'neutral'}>{r.status === 'active' ? 'Active' : 'Inactive'}</StatusPill>
            ),
          },
          ...(hr
            ? [
                {
                  key: 'actions',
                  render: (r) => (
                    <Button size="compact-xs" variant="subtle" color="red" onClick={() => setDel(r)}>
                      Delete
                    </Button>
                  ),
                },
              ]
            : []),
        ]}
      />
      <Drawer
        opened={!!d}
        onClose={() => setD(null)}
        position="right"
        size="md"
        title={d ? <Text fw={600}>{`${d.id ? 'Edit' : 'New'} ${kindLabel(d.kind).toLowerCase()}`}</Text> : null}
      >
        {d ? (
          <Stack gap="md">
            <SimpleGrid cols={2}>
              <TextInput
                label="Code"
                required
                maxLength={20}
                value={d.code}
                onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
              />
              <Select
                label="Type"
                data={[
                  { value: 'labour_supplier', label: 'Labour supplier' },
                  { value: 'individual', label: 'Individual contractor' },
                ]}
                value={d.kind}
                onChange={(v) => set('kind', v)}
                allowDeselect={false}
              />
            </SimpleGrid>
            <TextInput label="Name" required value={d.name} onChange={(e) => set('name', e.currentTarget.value)} />
            {TEXT.map(([k, l]) => (
              <TextInput key={k} label={l} value={d[k]} onChange={(e) => set(k, e.currentTarget.value)} />
            ))}
            <Divider label="Tax" labelPosition="left" />
            <Switch label="VAT-registered" checked={d.vatRegistered} onChange={(e) => set('vatRegistered', e.currentTarget.checked)} />
            {d.vatRegistered ? (
              <TextInput label="VAT number" description="9 digits" value={d.vatNo} onChange={(e) => set('vatNo', e.currentTarget.value)} />
            ) : null}
            <Select
              label="TDS category"
              description="The approved TDS rule sets each category's rate."
              clearable
              data={(cats.data?.categories ?? []).map((c) => ({ value: c.code, label: `${c.label} (${c.rate}%)` }))}
              value={d.tdsCategory}
              onChange={(v) => set('tdsCategory', v)}
              nothingFoundMessage="No approved TDS rule yet"
            />
            {supplier ? (
              <>
                <Divider label="Labour licence" labelPosition="left" />
                <TextInput label="Licence number" value={d.licenceNo} onChange={(e) => set('licenceNo', e.currentTarget.value)} />
                <SimpleGrid cols={2}>
                  <DateField label="Valid from" value={d.licenceValidFrom} onChange={(v) => set('licenceValidFrom', v)} />
                  <DateField label="Valid to" value={d.licenceValidTo} onChange={(v) => set('licenceValidTo', v)} />
                </SimpleGrid>
              </>
            ) : null}
            <Divider label="Bank account" labelPosition="left" />
            <SimpleGrid cols={2}>
              <TextInput label="Bank" value={d.bankName} onChange={(e) => set('bankName', e.currentTarget.value)} />
              <TextInput label="Branch" value={d.bankBranch} onChange={(e) => set('bankBranch', e.currentTarget.value)} />
            </SimpleGrid>
            <TextInput label="Account name" value={d.bankAccountName} onChange={(e) => set('bankAccountName', e.currentTarget.value)} />
            <TextInput
              label="Account number"
              autoComplete="off"
              placeholder={d.bankLast4 ? `On file, ending ${d.bankLast4}. Type a new one to replace it.` : undefined}
              description="Stored encrypted; only its last 4 digits are shown."
              value={d.bankAccount}
              onChange={(e) => set('bankAccount', e.currentTarget.value)}
            />
            <Switch
              label="Active"
              checked={d.status === 'active'}
              onChange={(e) => set('status', e.currentTarget.checked ? 'active' : 'inactive')}
            />
            <Textarea label="Note" autosize minRows={2} value={d.note} onChange={(e) => set('note', e.currentTarget.value)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setD(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <ConfirmDialog
        opened={!!del}
        title="Delete contractor"
        message={del ? `Delete ${del.name}? A contractor with workers, rates or payments cannot be deleted; make it inactive instead.` : ''}
        confirmLabel="Delete"
        onClose={() => setDel(null)}
        onConfirm={async () => {
          const r = del;
          setDel(null);
          await run(() => workforce.deleteContractor(r.id), 'Deleted.');
        }}
      />
    </Stack>
  );
}
