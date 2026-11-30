import { Anchor, Button, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconDownload, IconPlus, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../api/compliance';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Drawer } from '../../components/Panel';
import { StatusBadge } from '../../components/StatusBadge';
import { KINDS, kindName, policyBody, policyForm, policyValid, renewBody } from '../../lib/insurance';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { PolicyFields } from './PolicyForm';

function PolicyDrawer({ editing, onClose, onSaved }) {
  const { policy, mode, fy, kind } = editing;
  const [f, setF] = useState(() => policyForm(policy, { fy, kind, renewing: mode === 'renew' }));
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      if (mode === 'renew') await compliance.renewPolicy(policy.id, renewBody(f));
      else if (mode === 'edit') await compliance.updatePolicy(policy.id, policyBody(f));
      else await compliance.addPolicy(policyBody(f));
      toast.ok(mode === 'renew' ? 'Policy renewed.' : 'Policy saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const title = mode === 'renew' ? `Renew ${policy.policyNo}` : mode === 'edit' ? 'Edit policy' : 'Add policy';
  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={title}>
      <Stack gap="md">
        {policy ? (
          <Text fw={500}>
            {policy.employee} · {kindName(policy.kind)} · {policy.insurer}
            {mode === 'renew' ? ` · into ${f.fiscalYearStart}/${String(f.fiscalYearStart + 1).slice(-2)}` : ''}
          </Text>
        ) : (
          <EmployeePicker required value={f.employeeId} onChange={(v) => setF((x) => ({ ...x, employeeId: v }))} />
        )}
        <PolicyFields f={f} setF={setF} renewing={mode === 'renew'} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!policyValid(f) || !f.employeeId} onClick={save}>
            {mode === 'renew' ? 'Renew' : 'Save'}
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

const VIEWS = [...KINDS, { value: 'no_renew', label: 'No renew' }];

/** Rigo's Employee Insurance: the year's life, health and housing policies; add, edit, renew, import, download. */
export function InsuranceView({ fy }) {
  const [view, setView] = useState('life');
  const noRenew = view === 'no_renew';
  const q = useQuery(() => compliance.policies(noRenew ? { fy, view } : { fy, kind: view }), [fy, view]);
  const [editing, setEditing] = useState(null);
  const importFile = async (file) => {
    if (!file) return;
    try {
      const r = await compliance.importPolicies(await file.text());
      toast.ok(`${r.imported} policies imported.`);
      q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <Group justify="space-between" wrap="wrap">
        <SegmentedControl data={VIEWS} value={view} onChange={setView} aria-label="Kind" />
        <Group gap="xs">
          <Button component="label" variant="default" leftSection={<IconUpload size={16} stroke={1.6} />}>
            Import
            <input type="file" accept=".csv,text/csv" hidden onChange={(e) => importFile(e.currentTarget.files?.[0])} />
          </Button>
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => compliance.policiesCsv(noRenew ? { fy, view } : { fy, kind: view }).catch((e) => toast.err(e))}
          >
            Download
          </Button>
          <Button
            leftSection={<IconPlus size={16} stroke={1.6} />}
            onClick={() => setEditing({ mode: 'add', fy, kind: noRenew ? 'life' : view })}
          >
            Add policy
          </Button>
        </Group>
      </Group>
      <Text size="sm" c="dimmed">
        {noRenew
          ? 'Last year’s policies that have no renewal this year.'
          : 'Active premiums paid by the employee make up the year’s premium for tax, within the legal limits.'}
      </Text>
      <DataTable
        rows={q.data?.policies ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={noRenew ? 'Nothing waiting for renewal' : 'No policies'}
        emptyHint={noRenew ? 'Every policy of last year is renewed.' : 'Add a policy, or import them from a CSV file.'}
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.employee}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          ...(noRenew ? [{ key: 'kind', header: 'Kind', render: (r) => r.kindName }] : []),
          { key: 'insurer', header: 'Insurer' },
          { key: 'policyNo', header: 'Policy' },
          { key: 'startDate', header: 'Start' },
          { key: 'endDate', header: 'End' },
          { key: 'annualPremium', header: 'Premium', align: 'right', render: (r) => fmtMoney(r.annualPremium, { decimals: 0 }) },
          { key: 'paidBy', header: 'Paid by', render: (r) => (r.paidBy === 'company' ? 'Company' : 'Employee') },
          {
            key: 'document',
            header: 'Document',
            render: (r) =>
              r.hasDocument ? (
                <Anchor size="sm" href={compliance.policyDocumentUrl(r.id)} target="_blank" rel="noopener">
                  Open
                </Anchor>
              ) : (
                '—'
              ),
          },
          { key: 'status', header: 'State', render: (r) => <StatusBadge status={r.status} /> },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'active' ? (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  {noRenew ? null : (
                    <Button size="compact-xs" variant="subtle" onClick={() => setEditing({ mode: 'edit', policy: r })}>
                      Edit
                    </Button>
                  )}
                  <Button size="compact-xs" variant="light" onClick={() => setEditing({ mode: 'renew', policy: r })}>
                    Renew
                  </Button>
                </Group>
              ) : null,
          },
        ]}
      />
      {editing ? (
        <PolicyDrawer
          editing={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            q.reload();
          }}
        />
      ) : null}
    </Stack>
  );
}
