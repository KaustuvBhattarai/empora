import { Alert, Button, FileButton, Group, Modal, NumberInput, Stack, Text, Textarea } from '@mantine/core';
import { IconDownload, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { pay } from '../../api/pay';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const EDITABLE = ['draft', 'preflight_failed', 'computed', 'reviewed'];

function AmountSheet({ row, runId, onClose, onSaved }) {
  const [amount, setAmount] = useState(row?.amount ?? '');
  const [reason, setReason] = useState(row?.reason ?? '');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await pay.setArrears(runId, row.employeeId, { amount: String(amount), reason: reason.trim() });
      toast.ok('Saved. Calculate the run again to pay it.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!row} onClose={onClose} title={row ? `Arrears for ${row.name}` : ''} centered>
      {row ? (
        <Stack>
          <Text size="sm" c="dimmed">
            Calculated {fmtMoney(row.calculated)} for {row.months}.
          </Text>
          <NumberInput label="Amount" value={amount} onChange={setAmount} decimalScale={2} thousandSeparator="," hideControls />
          <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={() => void save()} loading={busy} disabled={amount === '' || reason.trim().length < 3}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * Rigo's Arrear Review: the arrears a regular run pays for approved backdated changes of pay, per employee, with the
 * last change date, arrear days, each affected head and the months. HR may set a different amount with a reason, or
 * restore the calculated one; Import and Download take the same columns.
 */
export default function ArrearReviewPage() {
  const { id } = useParams();
  const q = useQuery(() => pay.arrears(id), [id]);
  const [edit, setEdit] = useState(null);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);
  const d = q.data;
  const editable = d && EDITABLE.includes(d.status);
  const changed = () => {
    setStale(true);
    setEdit(null);
    void q.reload();
  };
  const restore = async (r) => {
    try {
      await pay.setArrears(id, r.employeeId, { amount: null });
      toast.ok('Calculated arrears restored. Calculate the run again to pay them.');
      changed();
    } catch (e) {
      toast.err(e);
    }
  };
  const recalc = async () => {
    setBusy(true);
    try {
      await payApi.compute(id);
      setStale(false);
      toast.ok('Calculated again.');
      void q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const upload = async (file) => {
    if (!file) return;
    try {
      const r = await pay.importArrears(id, await file.text());
      setErrors([]);
      toast.ok(`${r.imported} ${r.imported === 1 ? 'amount' : 'amounts'} set. Calculate the run again to pay them.`);
      changed();
    } catch (e) {
      setErrors(e.details?.errors ?? []);
      toast.err(e);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Arrear review"
        subtitle="Arrears of approved backdated pay changes, paid in this run once."
        actions={
          <Group gap="xs">
            {d ? <StatusBadge status={d.status} /> : null}
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => pay.arrearsCsv(id).catch((e) => toast.err(e))}
            >
              Download
            </Button>
            <FileButton onChange={(f) => void upload(f)} accept=".csv,text/csv">
              {(props) => (
                <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} disabled={!editable} {...props}>
                  Import
                </Button>
              )}
            </FileButton>
          </Group>
        }
      />
      {stale ? (
        <Alert color="yellow" title="Calculate the run again">
          <Group justify="space-between">
            <Text size="sm">The amounts changed; the payslips still show the earlier ones.</Text>
            <Button size="xs" onClick={() => void recalc()} loading={busy}>
              Calculate again
            </Button>
          </Group>
        </Alert>
      ) : null}
      {errors.length ? (
        <Alert color="red" title="The file was not used">
          {errors.map((e) => `Line ${e.line}: ${e.error}`).join(' · ')}
        </Alert>
      ) : null}
      <DataTable
        rows={d?.rows ?? []}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        caption="Arrears"
        emptyTitle="No arrears in this run"
        emptyHint="Backdated pay changes approved after a month locked show here."
        columns={[
          { key: 'emp', header: 'Employee', sortValue: (r) => r.name, render: (r) => `${r.name} (${r.empCode})` },
          { key: 'last', header: 'Last change', render: (r) => (r.lastChange ? fmtAd(r.lastChange) : '—') },
          { key: 'days', header: 'Arrear days', align: 'right', render: (r) => r.days || '—' },
          { key: 'months', header: 'Months', render: (r) => r.months || '—' },
          {
            key: 'heads',
            header: 'Heads',
            render: (r) => r.heads.map((h) => `${h.name} ${fmtMoney(h.amount)}`).join(', ') || '—',
          },
          { key: 'calc', header: 'Calculated', align: 'right', render: (r) => fmtMoney(r.calculated) },
          {
            key: 'amount',
            header: 'Paid in this run',
            align: 'right',
            render: (r) => (
              <div>
                <Text size="sm">{fmtMoney(r.amount)}</Text>
                {r.override ? (
                  <Text size="xs" c="dimmed">
                    Set by HR: {r.reason}
                  </Text>
                ) : null}
              </div>
            ),
          },
          {
            key: 'actions',
            header: '',
            render: (r) =>
              editable ? (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button size="xs" variant="subtle" onClick={() => setEdit(r)}>
                    Edit
                  </Button>
                  {r.override ? (
                    <Button size="xs" variant="subtle" onClick={() => void restore(r)}>
                      Restore calculated
                    </Button>
                  ) : null}
                </Group>
              ) : null,
          },
        ]}
      />
      {d ? (
        <Text size="sm" c="dimmed">
          Total paid as arrears in this run: {fmtMoney(d.total)}
        </Text>
      ) : null}
      <AmountSheet key={edit?.employeeId ?? 'none'} row={edit} runId={id} onClose={() => setEdit(null)} onSaved={changed} />
    </Stack>
  );
}
