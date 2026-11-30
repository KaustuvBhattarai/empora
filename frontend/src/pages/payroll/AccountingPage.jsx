import { Button, FileButton, Group, Modal, SegmentedControl, Select, Stack, Text, TextInput, Textarea } from '@mantine/core';
import { IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ledger } from '../../api/ledger';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const VIEWS = [
  { value: 'accounts', label: 'Accounts' },
  { value: 'mapping', label: 'Association' },
  { value: 'codes', label: 'Employee ledger codes' },
];
const SIDE = { debit: 'Debit', credit: 'Credit', either: 'Debit or credit' };

/**
 * Rigo's Voucher Setting (PS-11): the voucher's accounts (Pay, Deduction, Net Pay, and the level of detail of each),
 * the account of every pay head (Association), and each employee's ledger code.
 */
export default function AccountingPage() {
  const [params, setParams] = useSearchParams();
  const view = VIEWS.some((v) => v.value === params.get('view')) ? params.get('view') : 'accounts';
  return (
    <Stack gap="lg">
      <PageHeader title="Voucher setting" />
      <SegmentedControl
        value={view}
        onChange={(v) => setParams(v === 'accounts' ? {} : { view: v }, { replace: true })}
        data={VIEWS}
        style={{ alignSelf: 'flex-start' }}
      />
      {view === 'accounts' ? <Accounts /> : view === 'mapping' ? <Mapping /> : <LedgerCodes />}
    </Stack>
  );
}

function Accounts() {
  const q = useQuery(() => ledger.accounts(), []);
  const [edit, setEdit] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [rigo, setRigo] = useState(false);
  const [busy, setBusy] = useState(false);
  const kinds = q.data?.kinds ?? [];
  const details = q.data?.details ?? [];
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        code: edit.code.trim(),
        name: edit.name.trim(),
        kind: edit.kind,
        detail: edit.detail,
        note: edit.note?.trim() || null,
      };
      if (edit.id) await ledger.updateAccount(edit.id, body);
      else await ledger.createAccount(body);
      toast.ok('Account saved.');
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack>
      <Group justify="flex-end" gap="xs">
        <Button variant="default" onClick={() => setRigo(true)}>
          Apply Rigo’s setting
        </Button>
        <Button onClick={() => setEdit({ code: '', name: '', kind: 'pay', detail: 'employee', note: '' })}>Add account</Button>
      </Group>
      <DataTable
        rows={q.data?.accounts ?? []}
        rowKey={(a) => a.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No accounts"
        emptyHint="Add the accounts the salary voucher posts to, or apply Rigo’s setting."
        columns={[
          { key: 'code', header: 'Account code', render: (a) => <span className="num">{a.code}</span> },
          { key: 'name', header: 'Account name', render: (a) => a.name },
          { key: 'kind', header: 'Type', render: (a) => a.kindLabel },
          { key: 'detail', header: 'Lines', render: (a) => a.detailLabel },
          { key: 'heads', header: 'Pay heads', align: 'right', render: (a) => <span className="num">{a.heads ?? 0}</span> },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (a) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Button size="xs" variant="default" onClick={() => setEdit({ ...a, note: a.note ?? '' })}>
                  Edit
                </Button>
                <Button size="xs" variant="default" color="red" onClick={() => setRemoving(a)}>
                  Remove
                </Button>
              </Group>
            ),
          },
        ]}
      />
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Edit account' : 'Add account'} centered>
        {edit ? (
          <Stack>
            <TextInput
              label="Account code"
              required
              value={edit.code}
              onChange={(e) => setEdit({ ...edit, code: e.currentTarget.value })}
            />
            <TextInput
              label="Account name"
              required
              value={edit.name}
              onChange={(e) => setEdit({ ...edit, name: e.currentTarget.value })}
            />
            <Select
              label="Type"
              data={kinds}
              value={edit.kind}
              onChange={(v) => v && setEdit({ ...edit, kind: v })}
              allowDeselect={false}
            />
            <Select
              label="Lines"
              description="One line per employee, or one for each branch, department, cost centre or the company."
              data={details}
              value={edit.detail}
              onChange={(v) => v && setEdit({ ...edit, detail: v })}
              allowDeselect={false}
            />
            <Textarea
              label="Note"
              value={edit.note}
              onChange={(e) => setEdit({ ...edit, note: e.currentTarget.value })}
              autosize
              minRows={1}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!edit.code.trim() || !edit.name.trim()} onClick={save}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={!!removing}
        title="Remove account"
        message={removing ? `Remove ${removing.code} ${removing.name}? Pay heads still associated with it must be moved first.` : ''}
        confirmLabel="Remove"
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          try {
            await ledger.deleteAccount(removing.id);
            toast.ok('Account removed.');
            setRemoving(null);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <ConfirmDialog
        opened={rigo}
        title="Apply Rigo’s setting"
        message="Adds Rigo’s accounts and associations that are missing. Nothing you have set is changed."
        confirmLabel="Apply"
        color="brand"
        onClose={() => setRigo(false)}
        onConfirm={async () => {
          try {
            const r = await ledger.applyRigoSetting();
            toast.ok(`${r.accounts} accounts and ${r.mappings} associations added.`);
            setRigo(false);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}

function Mapping() {
  const q = useQuery(() => ledger.mappings(), []);
  const [saving, setSaving] = useState(null);
  const accounts = (q.data?.accounts ?? []).map((a) => ({ value: a.id, label: `${a.code} ${a.name}` }));
  const heads = q.data?.heads ?? [];
  const missing = heads.filter((h) => !h.accountId && h.active).length;
  const save = async (head, accountId) => {
    setSaving(head);
    try {
      await ledger.saveMappings([{ head, accountId: accountId ?? null }]);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setSaving(null);
    }
  };
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {missing
          ? `${missing} pay heads have no account. A month whose pay has an amount on one of them cannot be downloaded until it is associated.`
          : 'Every pay head has an account.'}
      </Text>
      <DataTable
        rows={heads}
        rowKey={(h) => h.head}
        loading={q.loading}
        error={q.error}
        emptyTitle="No pay heads"
        columns={[
          {
            key: 'name',
            header: 'Pay head',
            render: (h) => (
              <>
                <Text size="sm">{h.name}</Text>
                <Text size="xs" c="dimmed">
                  {h.head}
                  {h.active ? '' : ' · off'}
                </Text>
              </>
            ),
          },
          { key: 'side', header: 'Side', render: (h) => SIDE[h.side] ?? h.side },
          {
            key: 'account',
            header: 'Account',
            render: (h) => (
              <Select
                aria-label={`Account of ${h.name}`}
                data={accounts}
                value={h.accountId}
                placeholder="Not mapped"
                searchable
                clearable
                disabled={saving === h.head}
                onChange={(v) => save(h.head, v)}
                w={280}
              />
            ),
          },
          {
            key: 'state',
            header: '',
            render: (h) => (h.accountId ? null : <StatusPill tone={h.active ? 'warning' : 'neutral'}>Not mapped</StatusPill>),
          },
        ]}
      />
    </Stack>
  );
}

function LedgerCodes() {
  const [search, setSearch] = useState('');
  const [withCode, setWithCode] = useState('all');
  const [status, setStatus] = useState('active');
  const q = useQuery(() => ledger.ledgerCodes({ q: search.trim() || undefined, withCode, status }), [search, withCode, status]);
  const [drafts, setDrafts] = useState({});
  const [importing, setImporting] = useState(false);
  const [csv, setCsv] = useState('');
  const save = async (e) => {
    const code = drafts[e.employeeId];
    if (code === undefined || code === (e.code ?? '')) return;
    try {
      await ledger.saveLedgerCode({ employeeId: e.employeeId, code: code.trim() || null });
      toast.ok(`Ledger code of ${e.name} saved.`);
      await q.reload();
      setDrafts((d) => {
        const { [e.employeeId]: _gone, ...rest } = d;
        return rest;
      });
    } catch (err) {
      toast.err(err);
    }
  };
  const load = async () => {
    try {
      const r = await ledger.importLedgerCodes(csv);
      toast.ok(`${r.imported} rows read, ${r.changed} codes changed.`);
      setImporting(false);
      setCsv('');
      await q.reload();
    } catch (e) {
      const rows = e.details?.errors;
      toast.err(rows ? rows.map((x) => `Row ${x.row}: ${x.message}`).join('; ') : e);
    }
  };
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group gap="sm" align="flex-end">
          <TextInput label="Search" placeholder="Name or code" value={search} onChange={(e) => setSearch(e.currentTarget.value)} w={220} />
          <Select
            label="Ledger code"
            data={[
              { value: 'all', label: 'All' },
              { value: 'with', label: 'With a code' },
              { value: 'without', label: 'Without a code' },
            ]}
            value={withCode}
            onChange={(v) => v && setWithCode(v)}
            allowDeselect={false}
            w={160}
          />
          <Select
            label="Employees"
            data={[
              { value: 'active', label: 'Active Employees' },
              { value: 'retired', label: 'Retired Employees' },
              { value: 'all', label: 'All Employees' },
            ]}
            value={status}
            onChange={(v) => v && setStatus(v)}
            allowDeselect={false}
            w={180}
          />
        </Group>
        <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => setImporting(true)}>
          Import
        </Button>
      </Group>
      <DataTable
        rows={q.data?.employees ?? []}
        rowKey={(e) => e.employeeId}
        loading={q.loading}
        error={q.error}
        emptyTitle="No employees match"
        pagination
        columns={[
          { key: 'empCode', header: 'Code', render: (e) => <span className="num">{e.empCode}</span> },
          { key: 'name', header: 'Employee', render: (e) => e.name },
          {
            key: 'code',
            header: 'Employee ledger code',
            render: (e) => (
              <TextInput
                aria-label={`Ledger code of ${e.name}`}
                value={drafts[e.employeeId] ?? e.code ?? ''}
                onChange={(ev) => {
                  const v = ev.currentTarget.value;
                  setDrafts((d) => ({ ...d, [e.employeeId]: v }));
                }}
                onBlur={() => save(e)}
                onKeyDown={(ev) => ev.key === 'Enter' && save(e)}
                w={200}
              />
            ),
          },
          {
            key: 'byAccount',
            header: 'For one account',
            render: (e) => {
              const n = Object.keys(e.byAccount ?? {}).length;
              return n ? `${n} account${n === 1 ? '' : 's'}` : '—';
            },
          },
        ]}
      />
      <Modal opened={importing} onClose={() => setImporting(false)} title="Import employee ledger codes" size="lg" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Columns: employee code, ledger code, and optionally account code (a code for that account only). All rows or none.
          </Text>
          <FileButton accept=".csv,text/csv" onChange={(f) => f && f.text().then(setCsv)}>
            {(props) => (
              <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} {...props} style={{ alignSelf: 'flex-start' }}>
                Choose CSV file
              </Button>
            )}
          </FileButton>
          <Textarea
            label="CSV"
            autosize
            minRows={4}
            maxRows={12}
            value={csv}
            onChange={(e) => setCsv(e.currentTarget.value)}
            placeholder={'Employee code,Ledger code\nE001,SL-0001'}
            styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setImporting(false)}>
              Cancel
            </Button>
            <Button disabled={!csv.trim()} onClick={load}>
              Import
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
