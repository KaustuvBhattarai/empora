import {
  Alert,
  Button,
  Checkbox,
  Group,
  Menu,
  Modal,
  MultiSelect,
  NumberInput,
  Paper,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
} from '@mantine/core';
import { IconDots } from '@tabler/icons-react';
import { useState } from 'react';
import { pay as payApi } from '../../../api/pay';
import { ApprovalChainPreview } from '../../../components/ApprovalChainPreview';
import { BsMonthPicker, DateField } from '../../../components/BsDatePicker';
import { ConfirmDialog } from '../../../components/ConfirmDialog';
import { DataTable } from '../../../components/DataTable';
import { SectionTitle } from '../../../components/PageHeader';
import { StatusPill } from '../../../components/StatusBadge';
import { fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

function thisMonth() {
  const bs = safeAdToBs(todayNpt());
  return { year: bs?.year ?? 2083, month: bs?.month ?? 1 };
}

const STATE = { enabled: { tone: 'success', label: 'Active' }, disabled: { tone: 'neutral', label: 'Disabled' } };

function money(v) {
  return v == null ? '—' : <span className="num">{fmtMoney(v)}</span>;
}

/** Row actions as Rigo has them: Add Pay, History and Disable; Delete for a head assigned alone and never paid. */
function Actions({ row, onRevise, onHistory, onDisable, onRemove }) {
  const items = [];
  if (row.canRevise) items.push(['revise', row.amount == null ? 'Edit pay' : 'Add pay', () => onRevise(row)]);
  if (row.amount != null || row.state === 'disabled') items.push(['history', 'History', () => onHistory(row)]);
  if (row.canRemove) items.push(['remove', 'Delete', () => onRemove(row)]);
  if (row.canDisable) items.push(['disable', 'Disable', () => onDisable(row)]);
  if (!items.length) return null;
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <Button size="xs" variant="subtle" aria-label={`Actions for ${row.name}`}>
          <IconDots size={16} />
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        {items.map(([k, label, fn]) => (
          <Menu.Item key={k} onClick={fn} c={k === 'disable' || k === 'remove' ? 'red' : undefined}>
            {label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}

function HeadTable({ kind, rows, loading, actions }) {
  const income = kind === 'income';
  const columns = [
    {
      key: 'name',
      header: income ? 'Income name' : 'Deduction name',
      render: (r) => (
        <Text size="sm" fw={500}>
          {r.name}
        </Text>
      ),
    },
    { key: 'type', header: 'Type', render: (r) => r.type },
    income
      ? { key: 'source', header: 'Source', render: (r) => r.source }
      : { key: 'start', header: 'Start date', render: (r) => (r.from ? fmtAd(r.from) : '—') },
    income
      ? { key: 'rate', header: 'Rate', render: (r) => r.rate ?? '—' }
      : { key: 'end', header: 'End date', render: (r) => (r.to ? fmtAd(r.to) : '—') },
    { key: 'amount', header: 'Amount', align: 'right', render: (r) => money(r.amount) },
    {
      key: 'state',
      header: 'State',
      render: (r) => <StatusPill tone={STATE[r.state].tone}>{STATE[r.state].label}</StatusPill>,
    },
    { key: 'actions', header: '', align: 'right', render: (r) => <Actions row={r} {...actions} /> },
  ];
  return (
    <DataTable
      rows={rows}
      rowKey={(r) => r.code}
      loading={loading}
      columns={columns}
      emptyTitle={income ? 'No incomes' : 'No deductions'}
      emptyHint={income ? 'Set a salary in Employee salaries, or assign an income.' : 'Assign a deduction to this employee.'}
    />
  );
}

/** Rigo's Add Pay: Pay Review for a head with an amount (event reason and note needed), Initial Pay otherwise. */
function ReviseSheet({ employeeId, row, reasons, onClose, onSaved }) {
  const review = row?.amount != null;
  const [amount, setAmount] = useState('');
  const [from, setFrom] = useState(todayNpt());
  const [reason, setReason] = useState(null);
  const [note, setNote] = useState('');
  const [until, setUntil] = useState(null);
  const [busy, setBusy] = useState(false);
  const deduction = row?.kind === 'deduction' && row?.line;
  const save = async () => {
    if (amount === '' || amount == null) return toast.err('Enter the new amount.');
    if (review && (!reason || !note.trim())) return toast.err('A pay review needs its event reason and a note.');
    setBusy(true);
    try {
      const r = await payApi.revise(employeeId, {
        code: row.code,
        amount: Number(amount).toFixed(2),
        from,
        reasonCode: reason,
        note: note.trim() || null,
        ...(until ? { untilBsYear: until.year, untilBsMonth: until.month } : {}),
      });
      toast.ok(r.pending ? 'Sent for approval. The change applies once another HR user approves it.' : `${row.name} updated.`);
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!row} onClose={onClose} title={row ? `${review ? 'Add pay' : 'Edit pay'}: ${row.name}` : ''} centered size="lg">
      {row ? (
        <Stack>
          <Group grow>
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">
                Current amount
              </Text>
              <Text fw={600}>{row.amount == null ? 'Not set' : fmtMoney(row.amount)}</Text>
            </Paper>
            <NumberInput
              label="New amount (NPR)"
              required
              value={amount}
              onChange={setAmount}
              min={0}
              decimalScale={2}
              thousandSeparator=","
            />
          </Group>
          <Group grow align="flex-start">
            <DateField label="Effective from" value={from} onChange={setFrom} required />
            <Select
              label="Event reason"
              required={review}
              placeholder={review ? 'Choose the reason' : 'Initial pay'}
              data={reasons.map((r) => ({ value: r.code, label: r.name }))}
              value={reason}
              onChange={setReason}
              clearable={!review}
              searchable
            />
          </Group>
          {deduction ? (
            <Stack gap={4}>
              <Checkbox
                label="Stops after a month"
                checked={!!until}
                onChange={(e) => setUntil(e.currentTarget.checked ? thisMonth() : null)}
              />
              {until ? <BsMonthPicker label="Last month deducted" value={until} onChange={setUntil} /> : null}
            </Stack>
          ) : null}
          <Textarea label="Note" required={review} autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <ApprovalChainPreview objectType="profile_change" employeeId={employeeId} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function DisableSheet({ employeeId, row, reasons, onClose, onSaved }) {
  const [month, setMonth] = useState(thisMonth);
  const [reason, setReason] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await payApi.disable(employeeId, {
        code: row.code,
        fromBsYear: month.year,
        fromBsMonth: month.month,
        reasonCode: reason,
        note: note.trim() || null,
      });
      toast.ok(r.pending ? 'Sent for approval.' : `${row.name} disabled.`);
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!row} onClose={onClose} title={row ? `Disable ${row.name}` : ''} centered>
      {row ? (
        <Stack>
          <Text size="sm">
            Nothing is paid or deducted for this head from the month you choose. A disabled head cannot be turned back on.
          </Text>
          <BsMonthPicker label="Disabled from" value={month} onChange={setMonth} />
          <Select
            label="Event reason"
            data={reasons.map((r) => ({ value: r.code, label: r.name }))}
            value={reason}
            onChange={setReason}
            clearable
            searchable
          />
          <Textarea label="Note" autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button color="red" onClick={save} loading={busy}>
              Disable
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function HistoryModal({ employeeId, row, onClose }) {
  const q = useQuery(() => (row ? payApi.history(employeeId, row.code) : Promise.resolve(null)), [employeeId, row?.code]);
  return (
    <Modal
      opened={!!row}
      onClose={onClose}
      title={row ? `${row.kind === 'income' ? 'Income' : 'Deduction'} change history: ${row.name}` : ''}
      centered
      size="lg"
    >
      <DataTable
        rows={q.data?.history ?? []}
        rowKey={(r) => `${r.date}-${r.after}`}
        loading={q.loading}
        error={q.error}
        emptyTitle="No changes yet"
        columns={[
          { key: 'date', header: 'Date', render: (r) => (r.date ? fmtAd(r.date) : '—') },
          { key: 'reason', header: 'Event reason', render: (r) => r.reason ?? '—' },
          { key: 'before', header: 'Before', align: 'right', render: (r) => money(r.before) },
          {
            key: 'after',
            header: 'After',
            align: 'right',
            render: (r) => (r.after === 'Disabled' ? 'Disabled' : money(r.after)),
          },
          { key: 'note', header: 'Note', render: (r) => r.note ?? '' },
        ]}
      />
    </Modal>
  );
}

/** Rigo's Assign Income or Assign Deduction: a checklist of "<Head> - <Method>", given with no amount. */
function SimilarPicker({ value, onChange, check }) {
  const opts = useQuery(() => payApi.similarOptions(), []);
  return (
    <Stack gap="xs">
      <Group grow align="flex-end">
        <MultiSelect
          label="Status"
          placeholder="All"
          data={(opts.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name }))}
          value={value.categoryIds}
          onChange={(v) => onChange({ ...value, categoryIds: v })}
          clearable
        />
        <MultiSelect
          label="Level"
          placeholder="All"
          data={opts.data?.levels ?? []}
          value={value.levels}
          onChange={(v) => onChange({ ...value, levels: v })}
          clearable
          searchable
        />
      </Group>
      {check ? (
        <Paper withBorder radius="md" p="sm">
          <Text size="sm" fw={500}>
            {check.count === 0
              ? 'Nobody else in this group is without these heads.'
              : `${check.count} ${check.count === 1 ? 'employee' : 'employees'} will get ${check.count === 1 ? 'it' : 'them'}`}
            {check.skipped ? ` · ${check.skipped} already ${check.skipped === 1 ? 'has' : 'have'} them` : ''}
          </Text>
          {check.people.length ? (
            <Text size="xs" c="dimmed" mt={4}>
              {check.people
                .slice(0, 30)
                .map((x) => `${x.name} (${x.empCode})`)
                .join(', ')}
              {check.people.length > 30 ? ` and ${check.people.length - 30} more` : ''}
            </Text>
          ) : null}
        </Paper>
      ) : null}
    </Stack>
  );
}

function AssignSheet({ employeeId, kind, heads, onClose, onSaved }) {
  const [picked, setPicked] = useState([]);
  const [month, setMonth] = useState(thisMonth);
  const [busy, setBusy] = useState(false);
  const [similar, setSimilar] = useState(false);
  const [group, setGroup] = useState({ categoryIds: [], levels: [] });
  const [check, setCheck] = useState(null);
  const list = (heads ?? []).filter((h) => h.kind === kind);
  const bulkBody = (dryRun) => ({
    codes: picked,
    categoryIds: group.categoryIds,
    levels: group.levels,
    include: [employeeId],
    fromBsYear: month.year,
    fromBsMonth: month.month,
    dryRun,
  });
  const runCheck = async () => {
    if (!picked.length) return toast.err('Choose at least one head.');
    try {
      setCheck(await payApi.assignBulk(bulkBody(true)));
    } catch (e) {
      toast.err(e);
    }
  };
  const save = async () => {
    if (!picked.length) return toast.err('Choose at least one head.');
    setBusy(true);
    try {
      if (similar) {
        const r = await payApi.assignBulk(bulkBody(false));
        toast.ok(`Assigned to ${r.assigned} ${r.assigned === 1 ? 'employee' : 'employees'}. Set each amount with Edit pay.`);
      } else {
        await payApi.assign(employeeId, { codes: picked, fromBsYear: month.year, fromBsMonth: month.month });
        toast.ok('Assigned. Set each amount with Edit pay.');
      }
      setPicked([]);
      setCheck(null);
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!kind} onClose={onClose} title={kind === 'income' ? 'Assign income' : 'Assign deduction'} centered>
      <Stack>
        {list.length ? (
          <Checkbox.Group
            value={picked}
            onChange={(v) => {
              setPicked(v);
              setCheck(null);
            }}
          >
            <Stack gap="xs">
              {list.map((h) => (
                <Checkbox key={h.code} value={h.code} label={`${h.name} - ${h.method}`} />
              ))}
            </Stack>
          </Checkbox.Group>
        ) : (
          <Text size="sm" c="dimmed">
            Every {kind} head is already given to this employee.
          </Text>
        )}
        <BsMonthPicker
          label="From"
          value={month}
          onChange={(v) => {
            setMonth(v);
            setCheck(null);
          }}
        />
        <Switch
          label={`Assign this ${kind} to similar other employees, too`}
          checked={similar}
          onChange={(e) => {
            setSimilar(e.currentTarget.checked);
            setCheck(null);
          }}
        />
        {similar ? (
          <SimilarPicker
            value={group}
            onChange={(v) => {
              setGroup(v);
              setCheck(null);
            }}
            check={check}
          />
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          {similar ? (
            <Button variant="default" onClick={() => void runCheck()} disabled={!list.length}>
              Check
            </Button>
          ) : null}
          <Button onClick={save} loading={busy} disabled={!list.length || (similar && !check)}>
            Assign
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Rigo's Pay & Benefits on the employee record: Incomes and Deductions, each head with its own actions. */
export function EmployeePay({ employeeId }) {
  const q = useQuery(() => payApi.employee(employeeId), [employeeId]);
  const [revise, setRevise] = useState(null);
  const [disable, setDisable] = useState(null);
  const [history, setHistory] = useState(null);
  const [remove, setRemove] = useState(null);
  const [assign, setAssign] = useState(null);
  const d = q.data;
  const reasons = d?.reasons ?? [];
  const actions = { onRevise: setRevise, onHistory: setHistory, onDisable: setDisable, onRemove: setRemove };
  const doRemove = async () => {
    try {
      await payApi.remove(employeeId, remove.code);
      toast.ok(`${remove.name} removed.`);
      void q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setRemove(null);
    }
  };
  return (
    <Stack gap="lg">
      {q.error ? <Alert color="red">{String(q.error.message ?? q.error)}</Alert> : null}
      {d && !d.assignment ? (
        <Alert color="gray" title="No salary yet">
          Set this employee's salary in Employee salaries first; heads can then be changed here one at a time.
        </Alert>
      ) : null}
      <div>
        <SectionTitle
          hint={d?.assignment ? `${d.assignment.structure ?? 'Salary structure'}, in force from ${fmtAd(d.assignment.from)}` : undefined}
          actions={
            <Button size="xs" variant="default" onClick={() => setAssign('income')} disabled={!d}>
              Assign income
            </Button>
          }
        >
          Incomes
        </SectionTitle>
        <HeadTable kind="income" rows={d?.incomes ?? []} loading={q.loading} actions={actions} />
      </div>
      <div>
        <SectionTitle
          actions={
            <Button size="xs" variant="default" onClick={() => setAssign('deduction')} disabled={!d}>
              Assign deduction
            </Button>
          }
        >
          Deductions
        </SectionTitle>
        <HeadTable kind="deduction" rows={d?.deductions ?? []} loading={q.loading} actions={actions} />
      </div>
      <ReviseSheet employeeId={employeeId} row={revise} reasons={reasons} onClose={() => setRevise(null)} onSaved={() => void q.reload()} />
      <DisableSheet
        employeeId={employeeId}
        row={disable}
        reasons={reasons}
        onClose={() => setDisable(null)}
        onSaved={() => void q.reload()}
      />
      <HistoryModal employeeId={employeeId} row={history} onClose={() => setHistory(null)} />
      <AssignSheet
        employeeId={employeeId}
        kind={assign}
        heads={d?.assignable}
        onClose={() => setAssign(null)}
        onSaved={() => void q.reload()}
      />
      <ConfirmDialog
        opened={!!remove}
        title={remove ? `Delete ${remove.name}?` : ''}
        message="This head was never given an amount; it is removed from this employee."
        confirmLabel="Delete"
        color="red"
        onConfirm={doRemove}
        onClose={() => setRemove(null)}
      />
    </Stack>
  );
}
