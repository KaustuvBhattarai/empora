import { Button, FileButton, Group, Modal, NumberInput, SegmentedControl, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { ApiError } from '../../api/client';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const STATE = {
  active: { tone: 'success', label: 'Active' },
  scheduled: { tone: 'info', label: 'Starts later' },
  none: { tone: 'neutral', label: 'None' },
};

function thisMonth() {
  const bs = safeAdToBs(todayNpt());
  return { year: bs?.year ?? 2083, month: bs?.month ?? 1 };
}

/**
 * Payroll > Additional SSF (Rigo: Changes and Approvals > Additional SSF): SSF contributors with their Basic, the 11%
 * SSF, the voluntary additional amount and the total. HR sets or stops an amount from a month; employees ask for one
 * from their tax savings page, and those requests are decided in Approvals.
 */
export default function AdditionalSsfPage() {
  const [has, setHas] = useState('all');
  const q = useQuery(() => payApi.ssfAdditional(has === 'all' ? {} : { has }), [has]);
  const [editing, setEditing] = useState(null);
  const [amount, setAmount] = useState('');
  const [ym, setYm] = useState(thisMonth);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState(null);
  const [csvOpen, setCsvOpen] = useState(false);
  const [csv, setCsv] = useState('');
  const [csvErrors, setCsvErrors] = useState([]);
  const filter = has === 'all' ? {} : { has };

  const download = async () => {
    try {
      await payApi.ssfAdditionalCsv(filter);
    } catch (e) {
      toast.err(e);
    }
  };
  const readFile = async (file) => {
    if (file) setCsv(await file.text());
  };
  const doImport = async () => {
    setBusy(true);
    setCsvErrors([]);
    try {
      const r = await payApi.importSsfAdditional(csv);
      toast.ok(`${r.imported} additional SSF amount${r.imported === 1 ? '' : 's'} imported.`);
      setCsvOpen(false);
      setCsv('');
      await q.reload();
    } catch (e) {
      const d = e instanceof ApiError ? e.details : undefined;
      if (d?.errors?.length) setCsvErrors(d.errors);
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const open = (row) => {
    setEditing(row);
    setAmount(row.additional && Number(row.additional) > 0 ? Number(row.additional) : '');
    setYm(thisMonth());
    setNote(row.note ?? '');
  };
  const save = async () => {
    setBusy(true);
    try {
      await payApi.setSsfAdditional({
        employeeId: editing.employeeId,
        amount: String(amount || 0),
        fromBsYear: ym.year,
        fromBsMonth: ym.month,
        note: note.trim() || null,
      });
      toast.ok(`Additional SSF for ${editing.name} saved from ${bsMonthLabel(ym.year, ym.month)}.`);
      setEditing(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Additional SSF"
        subtitle="Voluntary SSF on top of the 11% of Basic. It is deducted on its own payslip line from the month it starts and counts as a retirement contribution for tax. Employees ask for it from Tax savings; their requests wait in Approvals."
        actions={
          <Group gap="xs">
            <SegmentedControl
              value={has}
              onChange={setHas}
              data={[
                { value: 'all', label: 'All' },
                { value: 'yes', label: 'Has additional' },
                { value: 'no', label: 'Has not' },
              ]}
            />
            <Button variant="default" onClick={download}>
              Download
            </Button>
            <Button
              variant="default"
              onClick={() => {
                setCsvErrors([]);
                setCsvOpen(true);
              }}
            >
              Import
            </Button>
          </Group>
        }
      />
      <DataTable
        rows={q.data?.rows ?? []}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No SSF contributors"
        emptyHint="Employees on the SSF scheme appear here."
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—' },
          { key: 'basic', header: 'Basic', align: 'right', render: (r) => fmtMoney(r.basic, { currency: false }) },
          { key: 'ssf', header: 'SSF 11%', align: 'right', render: (r) => fmtMoney(r.ssf, { currency: false }) },
          { key: 'additional', header: 'Additional', align: 'right', render: (r) => fmtMoney(r.additional, { currency: false }) },
          { key: 'total', header: 'Total SSF', align: 'right', render: (r) => fmtMoney(r.total, { currency: false }) },
          { key: 'from', header: 'From', render: (r) => r.from?.label ?? '—' },
          {
            key: 'state',
            header: 'State',
            render: (r) => <StatusPill tone={(STATE[r.state] ?? STATE.none).tone}>{(STATE[r.state] ?? STATE.none).label}</StatusPill>,
          },
          {
            key: 'actions',
            header: '',
            render: (r) => (
              <Group gap="xs" justify="flex-end" wrap="nowrap">
                <Button size="xs" variant="default" onClick={() => open(r)}>
                  {r.id ? 'Edit' : 'Add'}
                </Button>
                {r.id ? (
                  <Button size="xs" variant="subtle" color="red" onClick={() => setStopping(r)}>
                    Stop
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ]}
      />

      <Modal opened={!!editing} onClose={() => setEditing(null)} title={editing ? `Additional SSF: ${editing.name}` : ''} centered>
        <Stack>
          <NumberInput
            label="Amount a month (NPR)"
            min={0}
            thousandSeparator=","
            value={amount}
            onChange={setAmount}
            description="0 stops it from the month below."
          />
          <BsMonthPicker label="From" value={ym} onChange={setYm} />
          <TextInput label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} maxLength={500} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setEditing(null)} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={csvOpen} onClose={() => setCsvOpen(false)} title="Import additional SSF" size="xl" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Use the downloaded file: change the additional column (and from_bs_year and from_bs_month for the month it starts; blank is this
            month), then import it. 0 stops the amount from that month. Rows that are unchanged are skipped, and nothing is saved if any row
            has an error.
          </Text>
          <Group>
            <FileButton onChange={readFile} accept=".csv,text/csv">
              {(props) => (
                <Button variant="default" {...props}>
                  Choose CSV file
                </Button>
              )}
            </FileButton>
          </Group>
          <Textarea
            value={csv}
            onChange={(e) => setCsv(e.currentTarget.value)}
            autosize
            minRows={8}
            maxRows={18}
            placeholder="emp_code,additional,from_bs_year,from_bs_month,note"
            styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
          />
          {csvErrors.length ? (
            <Stack gap={2}>
              {csvErrors.slice(0, 12).map((x, i) => (
                <Text key={i} size="xs" c="red">
                  Row {x.row}: {x.message}
                </Text>
              ))}
              {csvErrors.length > 12 ? (
                <Text size="xs" c="red">
                  and {csvErrors.length - 12} more
                </Text>
              ) : null}
            </Stack>
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCsvOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} disabled={csv.trim().split('\n').length < 2} onClick={doImport}>
              Import
            </Button>
          </Group>
        </Stack>
      </Modal>

      <ConfirmDialog
        opened={!!stopping}
        title={stopping ? `Stop additional SSF for ${stopping.name}` : 'Stop additional SSF'}
        message="It stops from this month: pay runs from this month on deduct only the 11%. Months already paid are not changed."
        confirmLabel="Stop"
        onConfirm={async () => {
          try {
            await payApi.stopSsfAdditional(stopping.id);
            toast.ok('Additional SSF stopped.');
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setStopping(null)}
      />
    </Stack>
  );
}
