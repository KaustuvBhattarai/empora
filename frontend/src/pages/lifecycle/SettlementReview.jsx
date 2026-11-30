import {
  ActionIcon,
  Alert,
  Anchor,
  Button,
  Group,
  List,
  Modal,
  NumberInput,
  Paper,
  ScrollArea,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core';
import { IconCash, IconFileText, IconPencil, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { lifecycle } from '../../api/lifecycle';
import { DateField } from '../../components/BsDatePicker';
import { StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd, fmtMoney } from '../../lib/format';
import { decision, leaveDaysError, loanSplit, moneyText, reviewStatus, runStatus, SETTLEMENT_STEPS } from '../../lib/settlementReview';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const money = (v) => fmtMoney(v, { currency: false });

function Step({ n, title, hint, children, actions }) {
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-start" mb="xs" wrap="nowrap">
        <div>
          <Text fw={600} size="sm">
            {n}. {title}
          </Text>
          {hint ? (
            <Text size="xs" c="dimmed">
              {hint}
            </Text>
          ) : null}
        </div>
        {actions}
      </Group>
      {children}
    </Paper>
  );
}

function Grid({ head, rows, empty }) {
  if (!rows.length)
    return (
      <Text size="sm" c="dimmed">
        {empty}
      </Text>
    );
  return (
    <ScrollArea type="auto">
      <Table fz="sm" verticalSpacing={6} miw={head.length * 96}>
        <Table.Thead>
          <Table.Tr>
            {head.map(([h, right]) => (
              <Table.Th key={h} ta={right ? 'right' : 'left'} style={{ whiteSpace: 'nowrap' }}>
                {h}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.key}>
              {r.cells.map((c, i) => (
                <Table.Td key={i} ta={head[i]?.[1] ? 'right' : 'left'} className={head[i]?.[1] ? 'num' : undefined}>
                  {c}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </ScrollArea>
  );
}

/** RigoHR's adjust dialog: the final value next to the default, with a note; Restore goes back to the default. */
function EditDecision({ edit, onClose, onSave }) {
  const [v, setV] = useState(() => edit?.value ?? {});
  if (!edit) return null;
  const set = (k) => (x) => setV((cur) => ({ ...cur, [k]: x }));
  const { kind, row } = edit;
  const split = kind === 'loan' ? loanSplit(row, v.payroll, v.outside) : null;
  const err = kind === 'leave' ? leaveDaysError(row, v.days) : split?.error;
  return (
    <Modal opened onClose={onClose} title={kind === 'leave' ? row.name : kind === 'loan' ? row.description : row.name} size="md">
      <Stack>
        {kind === 'leave' ? (
          <>
            <Text size="sm" c="dimmed">
              Balance {row.balance} days; the leave rules allow {row.defaultDays} on leaving.
            </Text>
            <NumberInput label="Days to pay" min={0} decimalScale={3} value={v.days ?? ''} onChange={set('days')} error={err} />
          </>
        ) : null}
        {kind === 'loan' ? (
          <>
            <Text size="sm" c="dimmed">
              Outstanding {money(row.outstanding)}.
            </Text>
            <NumberInput label="Deduct from the settlement" min={0} decimalScale={2} value={v.payroll ?? ''} onChange={set('payroll')} />
            <NumberInput
              label="Recovered outside payroll"
              min={0}
              decimalScale={2}
              value={v.outside ?? ''}
              onChange={set('outside')}
              error={err}
            />
            <DateField label="Received on" value={v.receivedOn ?? null} onChange={set('receivedOn')} clearable />
            {!err ? (
              <Text size="xs" c="dimmed">
                Left outstanding after the exit: {money(split.left)}
              </Text>
            ) : null}
          </>
        ) : null}
        {kind === 'head' ? (
          <>
            <Text size="sm" c="dimmed">
              Default {row.default ? money(row.default) : '—'}, calculated{' '}
              {row.calculated ? money(row.calculated) : 'when the run is calculated'}.
            </Text>
            <NumberInput label="Final amount" min={0} decimalScale={2} value={v.amount ?? ''} onChange={set('amount')} />
          </>
        ) : null}
        <TextInput
          label="Note"
          placeholder="Why it changed"
          value={v.note ?? ''}
          onChange={(e) => set('note')(e.currentTarget.value)}
          maxLength={500}
        />
        <Group justify="space-between">
          <Button
            variant="subtle"
            color="gray"
            onClick={() => onSave(decision(kind, row, kind === 'loan' ? { payroll: null, outside: null } : {}))}
          >
            Restore default
          </Button>
          <Button disabled={!!err} onClick={() => onSave(decision(kind, row, v))}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function ItemList({ kind, items, canEdit, onAdd, onDelete, empty }) {
  const [v, setV] = useState({ description: '', amount: '', note: '' });
  const ok = v.description.trim() && moneyText(v.amount);
  return (
    <Stack gap="xs">
      <Grid
        head={[['Item'], ['Amount', true], ['Note'], ['']]}
        empty={empty}
        rows={items.map((i) => ({
          key: i.id,
          cells: [
            i.description,
            money(i.amount),
            i.note ?? '',
            canEdit ? (
              <ActionIcon variant="subtle" color="gray" aria-label="Remove" onClick={() => onDelete(i.id)}>
                <IconTrash {...ICON} />
              </ActionIcon>
            ) : null,
          ],
        }))}
      />
      {canEdit ? (
        <Group align="flex-end" gap="xs" wrap="wrap">
          <TextInput
            label="Description"
            value={v.description}
            onChange={(e) => setV({ ...v, description: e.currentTarget.value })}
            maxLength={200}
            w={200}
          />
          <NumberInput label="Amount" min={0} decimalScale={2} value={v.amount} onChange={(x) => setV({ ...v, amount: x })} w={130} />
          <TextInput label="Note" value={v.note} onChange={(e) => setV({ ...v, note: e.currentTarget.value })} maxLength={500} w={180} />
          <Button
            variant="default"
            leftSection={<IconPlus {...ICON} />}
            disabled={!ok}
            onClick={async () => {
              if (await onAdd({ kind, description: v.description.trim(), amount: moneyText(v.amount), note: v.note.trim() || null }))
                setV({ description: '', amount: '', note: '' });
            }}
          >
            Add
          </Button>
        </Group>
      ) : null}
    </Stack>
  );
}

/** The exit drawer's Final settlement section: RigoHR's Cashable Leaves, Loans & Advances, Pay Calculation and Approval. */
export function SettlementReview({ exitId, status, onChanged }) {
  const q = useQuery(() => lifecycle.settlement(exitId), [exitId]);
  const [edit, setEdit] = useState(null);
  const s = q.data?.settlement;
  if (!s) return null;
  const canEdit = s.status === 'open';
  const run = runStatus(s);
  const done = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      await q.reload();
      onChanged?.();
      return true;
    } catch (e) {
      toast.err(e);
      return false;
    }
  };
  const save = (body) => done(() => lifecycle.saveSettlement(exitId, body), 'Settlement saved.').then((ok) => ok && setEdit(null));
  const editBtn = (kind, row, value) =>
    canEdit ? (
      <ActionIcon variant="subtle" color="gray" aria-label="Change" onClick={() => setEdit({ kind, row, value })}>
        <IconPencil {...ICON} />
      </ActionIcon>
    ) : null;
  const [leaveStep, loanStep, payStep, approvalStep] = SETTLEMENT_STEPS;
  return (
    <Stack gap="sm">
      <Group justify="space-between" wrap="wrap">
        <Group gap="xs">
          <IconCash {...ICON} />
          <Text fw={600} size="sm">
            Final settlement
          </Text>
          <StatusPill tone={reviewStatus(s).tone}>{reviewStatus(s).label}</StatusPill>
        </Group>
        <Button
          variant="default"
          size="xs"
          leftSection={<IconFileText {...ICON} />}
          onClick={() => window.open(lifecycle.settlementStatementUrl(exitId), '_blank', 'noopener')}
        >
          Statement
        </Button>
      </Group>
      {status?.steps?.length && !s.run?.locked ? (
        <List size="sm" spacing={4}>
          {status.steps.map((t) => (
            <List.Item key={t}>{t}</List.Item>
          ))}
        </List>
      ) : null}
      {s.stale ? (
        <Alert color="orange" variant="light">
          The review changed after the settlement run was calculated. Calculate the run again before approving it.
        </Alert>
      ) : null}

      <Step
        n={1}
        title={leaveStep.label}
        hint={`Encashable leave: days × basic ${s.salary ? money(s.salary) : '—'} ÷ ${s.divisor}. Regular is what the year-end limit would pay; the rest is retirement encashment.`}
      >
        <Grid
          head={[
            ['Leave'],
            ['Balance', true],
            ['Allowed', true],
            ['Paid days', true],
            ['Regular', true],
            ['Retirement', true],
            ['Amount', true],
            ['Note'],
            [''],
          ]}
          empty="No encashable leave."
          rows={s.leave.map((r) => ({
            key: r.leaveTypeId,
            cells: [
              r.name,
              r.balance,
              r.defaultDays,
              r.days,
              r.regular,
              r.retirement,
              money(r.amount),
              r.note ?? '',
              editBtn('leave', r, { days: r.days, note: r.note ?? '' }),
            ],
          }))}
        />
      </Step>

      <Step
        n={2}
        title={loanStep.label}
        hint="Split each loan between the settlement and a recovery outside payroll; the outside part closes the loan at the lock."
      >
        <Stack gap="md">
          <Grid
            head={[['Loan'], ['Outstanding', true], ['From pay', true], ['Outside payroll', true], ['Left', true], ['Note'], ['']]}
            empty="No loans or advances outstanding."
            rows={s.loans.map((r) => ({
              key: r.loanId,
              cells: [
                r.description,
                money(r.outstanding),
                money(r.payroll),
                money(r.outside),
                money(r.left),
                [r.note, r.receivedOn ? `received ${fmtAd(r.receivedOn)}` : null].filter(Boolean).join(', '),
                editBtn('loan', r, { payroll: r.payroll, outside: r.outside, receivedOn: r.receivedOn, note: r.note ?? '' }),
              ],
            }))}
          />
          <div>
            <Text size="sm" fw={500} mb={4}>
              Other recoveries
            </Text>
            <ItemList
              kind="recovery"
              items={s.recoveries}
              canEdit={canEdit}
              empty="None."
              onAdd={(b) => done(() => lifecycle.addSettlementLine(exitId, b), 'Recovery added.')}
              onDelete={(id) => done(() => lifecycle.deleteSettlementLine(exitId, id), 'Removed.')}
            />
          </div>
          <div>
            <Text size="sm" fw={500} mb={4}>
              Payable outside payroll
            </Text>
            <ItemList
              kind="payable"
              items={s.payables}
              canEdit={canEdit}
              empty="None."
              onAdd={(b) => done(() => lifecycle.addSettlementLine(exitId, b), 'Item added.')}
              onDelete={(id) => done(() => lifecycle.deleteSettlementLine(exitId, id), 'Removed.')}
            />
          </div>
        </Stack>
      </Step>

      <Step
        n={3}
        title={payStep.label}
        hint={
          s.run
            ? 'Default is the monthly amount; calculated is what the run worked out; final is what it pays.'
            : 'Calculate the settlement run to see the calculated amounts.'
        }
      >
        <Grid
          head={[['Head'], ['Default', true], ['Calculated', true], ['Final', true], ['Note'], ['']]}
          empty="No pay heads yet."
          rows={s.heads.map((h) => ({
            key: h.code,
            cells: [
              h.name,
              money(h.default),
              money(h.calculated),
              money(h.final),
              h.note ?? '',
              editBtn('head', h, { amount: h.set ?? h.final ?? '', note: h.note ?? '' }),
            ],
          }))}
        />
        {s.run?.net ? (
          <Text size="sm" mt="xs">
            Gross {money(s.run.gross)} · deductions {money(s.run.deductions)} · net <b>{money(s.run.net)}</b>
          </Text>
        ) : null}
      </Step>

      <Step
        n={4}
        title={approvalStep.label}
        hint="Two HR users review, approve and lock the final-settlement run. The exit completes once it is locked."
        actions={<StatusPill tone={run.tone}>{run.label}</StatusPill>}
      >
        <Group gap="lg">
          {s.period ? (
            <Text size="xs" c="dimmed">
              Pay period {bsMonthLabel(s.period.bsYear, s.period.bsMonth)}
            </Text>
          ) : null}
          {s.duesDeadline && !s.run?.locked ? (
            <Text size="xs" c="dimmed">
              Pay by {fmtAd(s.duesDeadline.dueDate)}
            </Text>
          ) : null}
          <Anchor component={Link} to={s.run ? `/payroll/runs/${s.run.id}` : '/payroll'} size="sm">
            {s.run ? 'Open the settlement run' : 'Go to payroll'}
          </Anchor>
          {s.run?.payslipId ? (
            <Anchor href={`/me/payslips/${s.run.payslipId}`} target="_blank" rel="noopener" size="sm">
              Settlement payslip
            </Anchor>
          ) : null}
          {s.run?.locked ? (
            <Anchor component={Link} to="/payroll/reports#settlements" size="sm">
              Settlement sheet
            </Anchor>
          ) : null}
        </Group>
      </Step>
      {edit ? (
        <EditDecision
          key={`${edit.kind}-${edit.row.leaveTypeId ?? edit.row.loanId ?? edit.row.code}`}
          edit={edit}
          onClose={() => setEdit(null)}
          onSave={save}
        />
      ) : null}
    </Stack>
  );
}
