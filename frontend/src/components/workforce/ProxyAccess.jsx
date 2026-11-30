import { Button, Checkbox, Group, Stack, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useState } from 'react';
import { people as peopleApi } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { fmtDateShort } from '../../lib/format';
import { PROXY_SCOPES, PROXY_STATE, removable, scopeWords } from '../../lib/proxies';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { ConfirmDialog } from '../ConfirmDialog';
import { DataTable } from '../DataTable';
import { EmployeePicker } from '../EmployeePicker';
import { SectionTitle } from '../PageHeader';
import { StatusPill } from '../StatusBadge';

const EMPTY = { proxyEmployeeId: null, scopes: ['leave', 'attendance', 'overtime'], fromDate: '', toDate: '' };

function AddProxyDrawer({ opened, employeeId, onClose, onSaved }) {
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const close = () => {
    setF(EMPTY);
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      await peopleApi.addProxy(employeeId, {
        proxyEmployeeId: f.proxyEmployeeId,
        scopes: f.scopes,
        ...(f.fromDate ? { fromDate: f.fromDate } : {}),
        ...(f.toDate ? { toDate: f.toDate } : {}),
      });
      toast.ok('Added. They can file requests for this person from My team.');
      setF(EMPTY);
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const badDates = f.fromDate && f.toDate && f.toDate < f.fromDate;
  return (
    <Drawer opened={opened} onClose={close} position="right" size="md" title="Add someone who can file requests">
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          A colleague, such as a time-office clerk, who files requests for this person from My team. The requests go to this person&apos;s
          own approvers, and the colleague never approves what they filed.
        </Text>
        <EmployeePicker label="Employee" required value={f.proxyEmployeeId} onChange={set('proxyEmployeeId')} />
        <Checkbox.Group label="Can file" required value={f.scopes} onChange={set('scopes')}>
          <Stack gap={6} mt={6}>
            {PROXY_SCOPES.map((s) => (
              <Checkbox key={s.value} value={s.value} label={s.label} />
            ))}
          </Stack>
        </Checkbox.Group>
        <DateField label="From" description="Today when left empty" value={f.fromDate} onChange={(v) => set('fromDate')(v || '')} />
        <DateField
          label="Until"
          description="No end when left empty"
          value={f.toDate}
          onChange={(v) => set('toDate')(v || '')}
          error={badDates ? 'Before the start date' : null}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!f.proxyEmployeeId || !f.scopes.length || badDates}>
            Add
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * Rigo's Access Authority (CH-15), on the Workforce tab beside shop-floor access: the colleagues who can file requests
 * for this person (employee, job title, what they may file, dates, added on, added by), with Add and Remove. HR only.
 */
export function ProxyAccess({ employeeId }) {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  const q = useQuery(() => (hr ? peopleApi.proxies(employeeId) : Promise.resolve({ proxies: [] })), [employeeId, hr]);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState(null);
  if (!hr) return null;
  const rows = q.data?.proxies ?? [];
  const remove = async () => {
    try {
      await peopleApi.removeProxy(employeeId, removing.id);
      toast.ok('Removed. They can no longer file requests for this person.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      <SectionTitle
        hint="Colleagues who file leave, attendance corrections or overtime for this person, for example a time-office clerk."
        actions={
          <Button size="xs" variant="light" onClick={() => setAdding(true)}>
            Add
          </Button>
        }
      >
        Can file requests for this person
      </SectionTitle>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nobody files requests for this person"
        emptyHint="They file their own, and their manager and HR can file for them."
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.name_en}</Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code}
                </Text>
              </Stack>
            ),
          },
          { key: 'designation', header: 'Job title', render: (r) => r.designation || '—' },
          { key: 'scopes', header: 'Can file', render: (r) => scopeWords(r.scopes) },
          {
            key: 'dates',
            header: 'Dates',
            render: (r) => (
              <span className="num">{r.to ? `${fmtDateShort(r.from)} to ${fmtDateShort(r.to)}` : `From ${fmtDateShort(r.from)}`}</span>
            ),
          },
          { key: 'added', header: 'Added on', render: (r) => <span className="num">{fmtDateShort(r.added_at)}</span> },
          { key: 'by', header: 'Added by', render: (r) => r.added_by_name || '—' },
          {
            key: 'state',
            header: 'Status',
            render: (r) => <StatusPill tone={PROXY_STATE[r.state]?.tone}>{PROXY_STATE[r.state]?.label ?? r.state}</StatusPill>,
          },
          {
            key: 'remove',
            render: (r) =>
              removable(r) ? (
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => setRemoving(r)}>
                  Remove
                </Button>
              ) : null,
          },
        ]}
      />
      <AddProxyDrawer
        opened={adding}
        employeeId={employeeId}
        onClose={() => setAdding(false)}
        onSaved={() => {
          setAdding(false);
          q.reload();
        }}
      />
      <ConfirmDialog
        opened={!!removing}
        title="Remove access"
        message={
          removing ? `${removing.name_en} can no longer file requests for this person, from now. What they already filed stays.` : ''
        }
        confirmLabel="Remove"
        onConfirm={remove}
        onClose={() => setRemoving(null)}
      />
    </Stack>
  );
}
