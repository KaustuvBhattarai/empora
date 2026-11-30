import { Anchor, Card, Group, SegmentedControl, Stack, Table, Text } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { dualDate, fmtAd } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { DataTable } from '../DataTable';
import { Drawer } from '../Panel';
import { cutoffText, overtimeLabel, requestDates } from './runLists';

const PERSON = [
  {
    key: 'empCode',
    header: 'Employee',
    render: (r) => (
      <Stack gap={0}>
        <Text size="sm" fw={500}>
          {r.name}
        </Text>
        <Text size="xs" c="dimmed">
          {r.empCode}
        </Text>
      </Stack>
    ),
  },
  { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—' },
];
const num = (k, header) => ({ key: k, header, align: 'right', render: (r) => <span className="num">{r[k]}</span> });

/** One employee's unpaid days, day by day (BS date with the AD date muted); the days add up to Total. */
function DaysSheet({ runId, employee, onClose }) {
  const q = useQuery(
    () => (employee ? payApi.runAbsenceDays(runId, employee.employeeId) : Promise.resolve(null)),
    [runId, employee?.employeeId],
  );
  const d = q.data;
  return (
    <Drawer opened={!!employee} onClose={onClose} title={employee ? `${employee.name} · unpaid days` : ''} size="md">
      {d ? (
        <Stack gap="sm">
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Event</Table.Th>
                <Table.Th ta="right">Days</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {d.days.map((x, i) => {
                const dd = x.date ? dualDate(x.date) : null;
                return (
                  <Table.Tr key={i}>
                    <Table.Td>
                      {dd ? (
                        <Stack gap={0}>
                          <Text size="sm">{dd.bsLong}</Text>
                          <Text size="xs" c="dimmed">
                            {dd.ad}
                          </Text>
                        </Stack>
                      ) : (
                        <Text size="sm" c="dimmed">
                          This month
                        </Text>
                      )}
                    </Table.Td>
                    <Table.Td>{x.event}</Table.Td>
                    <Table.Td ta="right" className="num">
                      {x.days}
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th colSpan={2}>Total</Table.Th>
                <Table.Th ta="right" className="num">
                  {d.total}
                </Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        </Stack>
      ) : null}
    </Drawer>
  );
}

/**
 * Rigo's Leave & Absence and Allowance & OT steps inside Pre-flight (PP-9): the cut-off line, the unpaid days per
 * employee (Settled / Pending, a row opens its days) and the overtime (To be paid / Posted / Waiting approval).
 */
export function RunAttendanceLists({ runId, refreshKey }) {
  const [absState, setAbsState] = useState('settled');
  const [otState, setOtState] = useState('to_pay');
  const [open, setOpen] = useState(null);
  const abs = useQuery(() => payApi.runAbsence(runId, absState), [runId, absState, refreshKey]);
  const ot = useQuery(() => payApi.runOvertime(runId, otState), [runId, otState, refreshKey]);
  const a = abs.data;
  const o = ot.data;
  return (
    <Stack gap="md">
      {a?.cutoff ? (
        <Text size="sm" c="dimmed">
          {cutoffText(a.cutoff, fmtAd)}
        </Text>
      ) : null}
      <Card withBorder padding="md">
        <Stack gap="sm">
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Stack gap={2}>
              <Text fw={600}>Unpaid days</Text>
              <Text size="sm" c="dimmed">
                Absences, unpaid leave and late penalties this run deducts. Pending requests change these days once decided.
              </Text>
            </Stack>
            <SegmentedControl
              value={absState}
              onChange={setAbsState}
              data={[
                { value: 'settled', label: `Settled${a?.counts?.settled !== undefined ? ` · ${a.counts.settled}` : ''}` },
                { value: 'pending', label: `Pending${a?.counts?.pending !== undefined ? ` · ${a.counts.pending}` : ''}` },
              ]}
            />
          </Group>
          {absState === 'settled' ? (
            <DataTable
              rows={a?.state === 'settled' ? a.rows : []}
              rowKey={(r) => r.employeeId}
              loading={abs.loading}
              onRowClick={(r) => setOpen(r)}
              emptyTitle="No unpaid days"
              emptyHint="Nobody has absences, unpaid leave or penalties in this period."
              columns={[
                ...PERSON,
                num('absent', 'Absent'),
                num('unpaidLeave', 'Unpaid leave'),
                num('penalty', 'Penalty'),
                num('total', 'Total'),
              ]}
            />
          ) : (
            <DataTable
              rows={a?.state === 'pending' ? a.rows : []}
              rowKey={(r) => r.employeeId}
              loading={abs.loading}
              emptyTitle="Nothing pending"
              emptyHint="No leave, time corrections or hand-entered attendance waiting in this period."
              columns={[
                ...PERSON,
                {
                  key: 'requests',
                  header: 'Waiting',
                  render: (r) => (
                    <Stack gap={2}>
                      {r.requests.map((x) => (
                        <Anchor key={x.id} component={Link} to={x.link} size="sm">
                          {`${x.what}, ${requestDates(x, fmtAd)}`}
                        </Anchor>
                      ))}
                    </Stack>
                  ),
                },
              ]}
            />
          )}
        </Stack>
      </Card>
      <Card withBorder padding="md">
        <Stack gap="sm">
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Stack gap={2}>
              <Text fw={600}>Overtime</Text>
              <Text size="sm" c="dimmed">
                Approved hours are paid by the calculation and marked posted when the run is locked.
              </Text>
            </Stack>
            <SegmentedControl
              value={otState}
              onChange={setOtState}
              data={['to_pay', 'posted', 'waiting'].map((k) => ({ value: k, label: overtimeLabel(k, o?.counts?.[k]) }))}
            />
          </Group>
          <DataTable
            rows={o?.state === otState ? o.rows : []}
            rowKey={(r) => r.employeeId}
            loading={ot.loading}
            emptyTitle="No overtime here"
            emptyHint={
              otState === 'to_pay' && o?.locked
                ? 'The run is locked; its overtime is under Posted.'
                : 'Nothing in this list for the period.'
            }
            columns={[...PERSON, num('slips', 'Days'), num('hours', 'Hours')]}
          />
        </Stack>
      </Card>
      <DaysSheet runId={runId} employee={open} onClose={() => setOpen(null)} />
    </Stack>
  );
}
