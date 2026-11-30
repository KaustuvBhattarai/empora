import { ActionIcon, Button, Group, Modal, NumberInput, Paper, SimpleGrid, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { FileUpload } from '../../components/FileUpload';
import { Field } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { Drawer } from '@/components/Panel';
import { fmtAd, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const money = (v) => fmtMoney(v ?? 0, { currency: false });

/** Rigo's Medical Tax Credit register (PR-21): the year's approved medical expenses and the credit worked out from them. */
export function MedicalExpenses({ employeeId, fy }) {
  const q = useQuery(() => payApi.medicalExpenses(fy, employeeId), [fy, employeeId]);
  const [adding, setAdding] = useState(null);
  const [opening, setOpening] = useState(null);
  const [busy, setBusy] = useState(false);
  const c = q.data?.credit;
  const rows = q.data?.expenses ?? [];

  const save = async () => {
    setBusy(true);
    try {
      await payApi.addMedicalExpense({
        employeeId,
        date: adding.date,
        amount: Number(adding.amount).toFixed(2),
        ...(adding.note?.trim() ? { note: adding.note.trim() } : {}),
        ...(adding.file ? { fileId: adding.file.id } : {}),
      });
      toast.ok('Medical expense recorded.');
      setAdding(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id) => {
    try {
      await payApi.deleteMedicalExpense(id);
      toast.ok('Medical expense removed.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const saveOpening = async () => {
    setBusy(true);
    try {
      await payApi.setMedicalCreditOpening({ employeeId, fiscalYearStart: Number(fy), balance: Number(opening).toFixed(2) });
      toast.ok('Opening balance saved.');
      setOpening(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Paper withBorder p="lg">
      <SectionTitle
        hint="Once an expense is recorded, payroll uses these in place of the declared medical cost."
        actions={
          <Group gap="xs">
            <Button variant="default" size="xs" onClick={() => setOpening(Number(c?.opening ?? 0))}>
              Opening balance
            </Button>
            <Button size="xs" leftSection={<IconPlus size={14} stroke={1.6} />} onClick={() => setAdding({ date: todayNpt(), amount: 0 })}>
              Add expense
            </Button>
          </Group>
        }
      >
        Medical expenses
      </SectionTitle>
      {c ? (
        <SimpleGrid cols={{ base: 2, sm: 3, md: 6 }} spacing="md" mt="sm">
          <Field label={`Brought in (${c.openingSource === 'recorded' ? 'recorded' : 'carried forward'})`}>{money(c.opening)}</Field>
          <Field label="Expenses this year">{money(c.expenses)}</Field>
          <Field label={`Credit (${Number(c.rate) * 100}%)`}>{money(c.creditThisYear)}</Field>
          <Field label={`Usable (cap ${money(c.cap)})`}>{money(c.usable)}</Field>
          <Field label="Tax for the year">{c.tax == null ? 'Not calculated yet' : money(c.tax)}</Field>
          <Field label="Carried forward">{money(c.carryForward)}</Field>
        </SimpleGrid>
      ) : null}
      {rows.length ? (
        <Table mt="md">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Date</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
              <Table.Th>Note</Table.Th>
              <Table.Th>Document</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td>{fmtAd(r.date)}</Table.Td>
                <Table.Td ta="right" className="num">
                  {money(r.amount)}
                </Table.Td>
                <Table.Td>{r.note ?? ''}</Table.Td>
                <Table.Td>{r.fileId ? 'Attached' : '—'}</Table.Td>
                <Table.Td ta="right">
                  <ActionIcon variant="subtle" color="gray" aria-label="Remove expense" onClick={() => remove(r.id)}>
                    <IconTrash size={16} stroke={1.6} />
                  </ActionIcon>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      ) : (
        <EmptyState compact title="No medical expenses this year" hint="Add each approved medical bill with its date and amount." />
      )}
      <Drawer opened={!!adding} onClose={() => setAdding(null)} title="Add medical expense" size="md">
        {adding ? (
          <Stack>
            <DateField label="Date" value={adding.date} onChange={(v) => setAdding({ ...adding, date: v })} required />
            <NumberInput
              label="Amount"
              min={0}
              thousandSeparator=","
              value={adding.amount}
              onChange={(v) => setAdding({ ...adding, amount: Number(v) || 0 })}
              required
            />
            <TextInput label="Note" value={adding.note ?? ''} onChange={(e) => setAdding({ ...adding, note: e.currentTarget.value })} />
            <FileUpload
              purpose="tax_proof"
              label="Attach the bill"
              value={adding.file}
              onChange={(f) => setAdding({ ...adding, file: f })}
            />
            <Text size="xs" c="dimmed">
              The fiscal year follows the date.
            </Text>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAdding(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!adding.date || !(adding.amount > 0)} onClick={save}>
                Save expense
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <Modal opened={opening !== null} onClose={() => setOpening(null)} title="Opening balance" centered>
        <Stack>
          <NumberInput
            label="Unused medical tax credit brought into this year"
            description="Replaces the carry-forward worked out from last year."
            min={0}
            thousandSeparator=","
            value={opening ?? 0}
            onChange={(v) => setOpening(Number(v) || 0)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpening(null)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={saveOpening}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
