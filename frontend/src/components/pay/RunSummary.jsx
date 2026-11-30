import { Card, ScrollArea, Stack, Table, Text } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { fmtAd } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { StatStrip } from '../Kpi';
import { Drawer } from '../Panel';
import { plainAmount, plainPercent } from './runSummary';

/** The people behind one count: code, name and designation. */
function PeopleSheet({ count, onClose }) {
  return (
    <Drawer opened={!!count} onClose={onClose} title={count ? `${count.label} · ${count.count}` : ''} size="md">
      {count ? (
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Code</Table.Th>
              <Table.Th>Name</Table.Th>
              <Table.Th>Designation</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {count.people.map((p) => (
              <Table.Tr key={p.employeeId}>
                <Table.Td>{p.empCode}</Table.Td>
                <Table.Td>{p.name}</Table.Td>
                <Table.Td>{p.designation ?? '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      ) : null}
    </Drawer>
  );
}

/**
 * Rigo's Pay Summary at the Approve step (PP-10): each head this month and last month with the change, then the counts;
 * each count opens the people behind it.
 */
export function RunSummary({ runId, refreshKey }) {
  const q = useQuery(() => payApi.runSummary(runId), [runId, refreshKey]);
  const [open, setOpen] = useState(null);
  const s = q.data;
  if (!s) return null;
  return (
    <Stack gap="md">
      <Card withBorder padding="md">
        <Stack gap="sm">
          <Text fw={600}>Pay summary</Text>
          {s.preparedBy ? (
            <Text size="sm" c="dimmed">
              {`Prepared and submitted by ${s.preparedBy}${s.computedAt ? `, calculated ${fmtAd(s.computedAt)}` : ''}`}
            </Text>
          ) : null}
          <ScrollArea type="auto">
            <Table miw={560}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Head</Table.Th>
                  <Table.Th ta="right">{s.thisMonth}</Table.Th>
                  <Table.Th ta="right">{s.lastMonth ?? 'Last month'}</Table.Th>
                  <Table.Th ta="right">Change</Table.Th>
                  <Table.Th ta="right">Change %</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {s.heads.map((h) => {
                  const total = h.kind === 'total';
                  return (
                    <Table.Tr key={`${h.kind}:${h.code ?? h.name}`}>
                      <Table.Td fw={total ? 600 : undefined}>{h.name}</Table.Td>
                      <Table.Td ta="right" className="num" fw={total ? 600 : undefined}>
                        {plainAmount(h.thisMonth)}
                      </Table.Td>
                      <Table.Td ta="right" className="num">
                        {plainAmount(h.lastMonth)}
                      </Table.Td>
                      <Table.Td ta="right" className="num">
                        {h.lastMonth === null ? '' : plainAmount(h.change)}
                      </Table.Td>
                      <Table.Td ta="right" className="num">
                        {plainPercent(h.changePercent)}
                      </Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </Stack>
      </Card>
      <StatStrip
        label="People this month"
        stats={s.counts.map((c) => ({ label: c.label, value: String(c.count), onClick: c.count ? () => setOpen(c) : undefined }))}
      />
      <PeopleSheet count={open} onClose={() => setOpen(null)} />
    </Stack>
  );
}
