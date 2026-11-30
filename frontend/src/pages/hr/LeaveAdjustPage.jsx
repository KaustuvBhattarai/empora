import { Button, Group, NumberInput, Paper, Select, SimpleGrid, Stack, Table, Tabs, Text, Textarea } from '@mantine/core';
import { IconCheck } from '@tabler/icons-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { leave as leaveApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { OpeningBalances } from '../../components/leave/OpeningBalances';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

export default function LeaveAdjustPage() {
  // Opened from the employee record's Leave tab (CH-23): ?employee=…&type=… fill the person and the leave type.
  const [params] = useSearchParams();
  // ?view=openings opens the opening balances imported at go-live (AD-3).
  const [view, setView] = useState(params.get('view') === 'openings' ? 'openings' : 'adjust');
  const [employeeId, setEmployeeId] = useState(params.get('employee'));
  const types = useQuery(() => leaveApi.types(), []);
  const balances = useQuery(() => leaveApi.balances(employeeId), [employeeId], { enabled: !!employeeId });
  const ledger = useQuery(() => leaveApi.ledger(employeeId), [employeeId], { enabled: !!employeeId });
  const [typeId, setTypeId] = useState(params.get('type'));
  const [delta, setDelta] = useState(1);
  const [kind, setKind] = useState('adjustment');
  const [reason, setReason] = useState('');
  const [date, setDate] = useState(todayNpt());
  const [busy, setBusy] = useState(false);
  const post = async () => {
    setBusy(true);
    try {
      const r = await leaveApi.adjust({
        employeeId,
        leaveTypeId: typeId,
        deltaDays: Number(delta),
        reason,
        kind,
        ...(date ? { effectiveDate: date } : {}),
      });
      toast.ok(
        r.pending
          ? 'Sent to another HR user to approve; the balance changes once approved.'
          : `Adjustment posted. New balance is ${r.balance.toFixed(2)} days.`,
      );
      setReason('');
      await Promise.all([balances.reload(), ledger.reload()]);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const balanceRows = balances.data?.balances ?? [];
  const header = (
    <>
      <PageHeader
        title="Leave adjustments"
        subtitle="Credit or debit leave days. Every change is recorded in the ledger; balances are never edited directly."
      />
      <Tabs value={view} onChange={(v) => setView(v ?? 'adjust')}>
        <Tabs.List>
          <Tabs.Tab value="adjust">Adjustments</Tabs.Tab>
          <Tabs.Tab value="openings">Opening balances</Tabs.Tab>
        </Tabs.List>
      </Tabs>
    </>
  );
  if (view === 'openings') {
    return (
      <Stack gap="lg">
        {header}
        <OpeningBalances types={types.data?.types ?? []} />
      </Stack>
    );
  }
  return (
    <Stack gap="lg">
      {header}
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Paper withBorder p="lg">
          <SectionTitle>New adjustment</SectionTitle>
          <Stack>
            <EmployeePicker value={employeeId} onChange={setEmployeeId} required />
            <Select
              label="Leave type"
              value={typeId}
              onChange={setTypeId}
              data={(types.data?.types ?? []).map((lt) => ({ value: lt.id, label: `${lt.name_en} (${lt.code})` }))}
              required
            />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <NumberInput
                label="Days"
                description="Positive to credit, negative to debit"
                value={delta}
                onChange={setDelta}
                decimalScale={2}
              />
              <Select
                label="Kind"
                value={kind}
                onChange={(v) => v && setKind(v)}
                allowDeselect={false}
                data={[
                  { value: 'adjustment', label: 'Adjustment' },
                  { value: 'allocation', label: 'Allocation' },
                  { value: 'carry_forward', label: 'Carry forward' },
                ]}
              />
            </SimpleGrid>
            <DateField label="Effective date" value={date} onChange={setDate} />
            <Textarea
              label="Reason"
              description="At least 3 characters; shown in the employee's ledger"
              required
              value={reason}
              onChange={(e) => setReason(e.currentTarget.value)}
              autosize
              minRows={2}
            />
            <Group justify="flex-end">
              <Button
                leftSection={<IconCheck size={16} stroke={1.6} />}
                loading={busy}
                disabled={!employeeId || !typeId || !Number(delta) || reason.trim().length < 3}
                onClick={post}
              >
                Post adjustment
              </Button>
            </Group>
          </Stack>
        </Paper>
        <Paper withBorder p="lg">
          <SectionTitle hint={employeeId ? 'Current balance and what is available after pending requests.' : undefined}>
            Balances
          </SectionTitle>
          {!employeeId ? (
            <EmptyState compact title="No employee selected" hint="Pick an employee to see their balances and ledger." />
          ) : balanceRows.length === 0 && !balances.loading ? (
            <EmptyState compact title="No balances yet" hint="Post an allocation to give this employee leave." />
          ) : (
            <Table withRowBorders>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Leave</Table.Th>
                  <Table.Th style={{ textAlign: 'right' }}>Balance</Table.Th>
                  <Table.Th style={{ textAlign: 'right' }}>Available</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {balanceRows.map((b) => (
                  <Table.Tr key={b.leaveTypeId}>
                    <Table.Td>
                      <Text size="sm" fw={500} ff="monospace">
                        {b.code}
                      </Text>
                    </Table.Td>
                    <Table.Td style={{ textAlign: 'right' }} className="num">
                      <Text size="sm" fw={500}>
                        {b.balance.toFixed(2)}
                      </Text>
                    </Table.Td>
                    <Table.Td style={{ textAlign: 'right' }} className="num">
                      <Text size="sm" c="dimmed">
                        {b.available.toFixed(2)}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Paper>
      </SimpleGrid>
      {employeeId ? (
        <div>
          <SectionTitle hint="Every credit and debit for this employee, newest first.">Ledger</SectionTitle>
          <DataTable
            rows={ledger.data?.ledger ?? []}
            rowKey={(r) => String(r.id)}
            loading={ledger.loading}
            error={ledger.error}
            emptyTitle="No ledger entries yet"
            emptyHint="Entries appear here when leave is allocated, taken or adjusted."
            columns={[
              {
                key: 'effective_date',
                header: 'Date',
                render: (r) => (
                  <Text size="sm" className="num">
                    {fmtAd(String(r.effective_date))}
                  </Text>
                ),
              },
              {
                key: 'code',
                header: 'Leave',
                render: (r) => (
                  <Text size="sm" ff="monospace">
                    {String(r.code)}
                  </Text>
                ),
              },
              {
                key: 'delta_days',
                header: 'Days',
                align: 'right',
                render: (r) => {
                  const v = Number(r.delta_days);
                  return (
                    <Text size="sm" fw={500} className="num" c={v < 0 ? 'red' : v > 0 ? 'green' : 'inherit'}>
                      {v > 0 ? '+' : ''}
                      {String(v)}
                    </Text>
                  );
                },
              },
              { key: 'reason', header: 'Reason', render: (r) => <Text size="sm">{String(r.reason ?? '')}</Text> },
              {
                key: 'note',
                header: 'Note',
                render: (r) => (
                  <Text size="sm" c="dimmed">
                    {String(r.note ?? '')}
                  </Text>
                ),
              },
            ]}
          />
        </div>
      ) : null}
    </Stack>
  );
}
