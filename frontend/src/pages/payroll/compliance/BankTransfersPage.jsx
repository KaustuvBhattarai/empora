import { Button, Group, Modal, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { DateField } from '../../../components/BsDatePicker';
import { DataTable } from '../../../components/DataTable';
import { PageHeader } from '../../../components/PageHeader';
import { StatusPill } from '../../../components/StatusBadge';
import { fmtDateShort, fmtMoney, fmtTime, nptDateOf } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

const TONE = { processing: 'info', success: 'success', failed: 'danger', partial: 'warning' };
const when = (iso) => (iso ? `${fmtDateShort(nptDateOf(iso))}, ${fmtTime(iso)}` : '');

/**
 * Rigo's Fund Transfer History: every bank transfer batch (the bank files made from locked pay runs, and from approved
 * expense claims paid outside payroll), with its category, type, amount, who made it and when, and its status as a dot
 * and a word. No bank is connected yet, so HR records the bank's answer here.
 */
export default function BankTransfersPage() {
  const [category, setCategory] = useState(null);
  const [status, setStatus] = useState(null);
  const [from, setFrom] = useState(null);
  const [to, setTo] = useState(null);
  const [editing, setEditing] = useState(null);
  const [paying, setPaying] = useState(false);
  const params = { category: category ?? undefined, status: status ?? undefined, from: from ?? undefined, to: to ?? undefined };
  const q = useQuery(() => compliance.bankHistory(params), [category, status, from, to]);
  return (
    <Stack>
      <PageHeader
        title="Bank transfers"
        subtitle="Each bank file made from a locked pay run, or from expense claims, is a transfer batch. Record what the bank reports, so everyone sees which batches went through."
        actions={
          <Button variant="default" onClick={() => setPaying(true)}>
            Pay expense claims by bank
          </Button>
        }
      />
      <Group align="flex-end" wrap="wrap">
        <Select
          label="Category"
          placeholder="All"
          data={q.data?.categories ?? []}
          value={category}
          onChange={setCategory}
          clearable
          w={180}
        />
        <Select label="Status" placeholder="All" data={q.data?.statuses ?? []} value={status} onChange={setStatus} clearable w={180} />
        <DateField label="Made from" value={from} onChange={setFrom} w={170} />
        <DateField label="Made to" value={to} onChange={setTo} w={170} />
        {from || to ? (
          <Button
            variant="subtle"
            onClick={() => {
              setFrom(null);
              setTo(null);
            }}
          >
            Any date
          </Button>
        ) : null}
      </Group>
      <DataTable
        rows={q.data?.files ?? []}
        rowKey={(f) => f.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No bank transfers yet"
        emptyHint="Make a bank file from a locked pay run's Salary sheet step, or from expense claims; it appears here."
        columns={[
          { key: 'createdAt', header: 'Made', render: (f) => when(f.createdAt) },
          { key: 'categoryLabel', header: 'Category' },
          { key: 'type', header: 'Type' },
          { key: 'run', header: 'Pay run' },
          { key: 'bank', header: 'Bank' },
          { key: 'rows', header: 'People', align: 'right', render: (f) => f.rows ?? '–' },
          {
            key: 'amount',
            header: 'Amount',
            align: 'right',
            render: (f) => <span className="num">{f.amount === null ? '–' : fmtMoney(f.amount)}</span>,
          },
          { key: 'createdBy', header: 'Made by', render: (f) => f.createdBy ?? '' },
          {
            key: 'status',
            header: 'Status',
            render: (f) => (
              <Stack gap={2}>
                <StatusPill tone={TONE[f.status]}>{f.statusLabel}</StatusPill>
                {f.statusBy ? (
                  <Text size="xs" c="dimmed">
                    {f.statusBy}, {when(f.statusAt)}
                    {f.statusNote ? `: ${f.statusNote}` : ''}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (f) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Button size="compact-xs" variant="subtle" onClick={() => setEditing({ ...f, note: f.statusNote })}>
                  Record status
                </Button>
                <Button
                  size="compact-xs"
                  variant="subtle"
                  leftSection={<IconDownload size={14} stroke={1.6} />}
                  onClick={() => compliance.bankFile(f.id, f.filename).catch((e) => toast.err(e))}
                >
                  File
                </Button>
              </Group>
            ),
          },
        ]}
      />
      <ExpenseBatchModal
        opened={paying}
        onClose={() => setPaying(false)}
        onMade={() => {
          void q.reload();
        }}
      />
      <StatusModal
        file={editing}
        statuses={q.data?.statuses ?? []}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          void q.reload();
        }}
      />
    </Stack>
  );
}

/**
 * Approved expense claims waiting to be paid, by bank. Making a bank's file pays its claims outside payroll, so no pay
 * run pays them again; the file downloads at once and is kept in the history.
 */
function ExpenseBatchModal({ opened, onClose, onMade }) {
  const q = useQuery(() => compliance.expenseTransfer(), [opened], { enabled: opened });
  const [busy, setBusy] = useState(null);
  const d = q.data;
  const make = async (bank) => {
    setBusy(bank);
    try {
      const f = await compliance.makeExpenseBankFile(bank);
      toast.ok(`${f.claims} ${f.claims === 1 ? 'claim' : 'claims'} paid by ${f.filename}.`);
      await compliance.bankFile(f.id, f.filename).catch((e) => toast.err(e));
      onMade();
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Pay expense claims by bank" size="lg">
      <Stack>
        <Text size="sm" c="dimmed">
          Approved claims waiting to be paid, one row per person. Making a bank&apos;s file pays its claims outside payroll, so the next pay
          run leaves them out. Claims a pay run being prepared already holds are paid by that run.
        </Text>
        <DataTable
          rows={d?.banks ?? []}
          rowKey={(b) => b.bank}
          loading={q.loading}
          error={q.error}
          emptyTitle="No claims to pay by bank"
          emptyHint="Approved claims of people with a bank account on file appear here."
          columns={[
            { key: 'bank', header: 'Bank' },
            { key: 'count', header: 'People', align: 'right' },
            { key: 'amount', header: 'Amount', align: 'right', render: (b) => <span className="num">{fmtMoney(b.amount)}</span> },
            {
              key: 'act',
              header: '',
              align: 'right',
              render: (b) => (
                <Button
                  size="compact-xs"
                  variant="subtle"
                  leftSection={<IconDownload size={14} stroke={1.6} />}
                  loading={busy === b.bank}
                  disabled={busy !== null && busy !== b.bank}
                  onClick={() => make(b.bank)}
                >
                  Make bank file
                </Button>
              ),
            },
          ]}
        />
        {d && d.cash.count > 0 ? (
          <Text size="sm" c="dimmed">
            {d.cash.count} {d.cash.count === 1 ? 'person has' : 'people have'} no bank account on file ({fmtMoney(d.cash.amount)}): pay them
            by cash from Claims review.
          </Text>
        ) : null}
        {d && d.own > 0 ? (
          <Text size="sm" c="dimmed">
            Your own {d.own === 1 ? 'claim is' : 'claims are'} left out: another HR user pays {d.own === 1 ? 'it' : 'them'}.
          </Text>
        ) : null}
      </Stack>
    </Modal>
  );
}

function StatusModal({ file, statuses, onClose, onSaved }) {
  const [status, setStatus] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [seen, setSeen] = useState(null);
  if (file && seen !== file.id) {
    setSeen(file.id);
    setStatus(file.status);
    setNote(file.note ?? '');
  }
  const needsNote = status === 'failed' || status === 'partial';
  const save = async () => {
    setBusy(true);
    try {
      await compliance.setBankStatus(file.id, { status, note: note.trim() || null });
      toast.ok('Status recorded.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!file} onClose={onClose} title="Record the bank's answer">
      {file ? (
        <Stack>
          <Text size="sm" c="dimmed">
            {file.bank}, {file.run}: {file.rows ?? '–'} people, {file.amount === null ? '–' : fmtMoney(file.amount)}. The change is kept in
            the audit log.
          </Text>
          <Select label="Status" data={statuses} value={status} onChange={(v) => v && setStatus(v)} allowDeselect={false} />
          <Textarea
            label="Note"
            description={needsNote ? 'Say what the bank reported.' : 'Optional.'}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
            maxLength={500}
            autosize
            minRows={2}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={needsNote && !note.trim()} onClick={save}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}
