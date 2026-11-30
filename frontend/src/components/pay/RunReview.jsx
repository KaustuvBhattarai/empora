import { Anchor, Button, Group, Paper, ScrollArea, SegmentedControl, Stack, Table, Text } from '@mantine/core';
import { IconAlertTriangle, IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { compliance } from '../../api/compliance';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { PayrollReportFilters } from '../../pages/payroll/compliance/PayrollReportFilters';
import { EmptyState } from '../EmptyState';
import { StatStrip } from '../Kpi';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';
import { REVIEW_VIEWS, calcRows, reviewParams, varianceText } from './runReview';

const ICON = { size: 16, stroke: 1.6 };
const money = (v) => fmtMoney(v, { currency: false });

/** Rigo's Pay Calculation for one payslip: month days, unpaid and paid days, then each head worked out. */
function Calculation({ runId, slipId, onClose }) {
  const q = useQuery(() => (slipId ? payApi.runCalculation(runId, slipId) : Promise.resolve(null)), [runId, slipId]);
  const c = q.data;
  return (
    <Drawer opened={!!slipId} onClose={onClose} title={c ? `Calculation: ${c.name} (${c.empCode})` : 'Calculation'} size="xl">
      {c ? (
        <Stack gap="md">
          <Group gap="xl">
            <Text size="sm">Days in month: {c.monthDays}</Text>
            <Text size="sm">Unpaid days: {c.unpaidDays}</Text>
            {Number(c.penaltyDays) ? <Text size="sm">Late penalty days: {c.penaltyDays}</Text> : null}
            <Text size="sm">Paid days: {c.paidDays}</Text>
          </Group>
          <ScrollArea type="auto">
            <Table miw={720}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Head</Table.Th>
                  {['Full', 'Unpaid deduction', 'Penalty', 'Adjustment', 'Arrears', 'Net'].map((h) => (
                    <Table.Th key={h} ta="right">
                      {h}
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {calcRows(c.heads).map((h) => (
                  <Table.Tr key={`${h.type}:${h.code}`}>
                    <Table.Td>
                      {h.name}
                      {h.type === 'deduction' ? (
                        <Text span size="xs" c="dimmed">
                          {' '}
                          (deduction)
                        </Text>
                      ) : null}
                    </Table.Td>
                    {['full', 'unpaid', 'penalty', 'adjustment', 'arrears', 'net'].map((k) => (
                      <Table.Td key={k} ta="right" className="num" fw={k === 'net' ? 600 : undefined}>
                        {money(h[k])}
                      </Table.Td>
                    ))}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
          <Group gap="xl">
            <Text size="sm">Gross: {money(c.gross)}</Text>
            <Text size="sm">Deductions: {money(c.totalDeductions)}</Text>
            <Text size="sm" fw={600}>
              Net: {money(c.net)}
            </Text>
          </Group>
          {c.flags.length ? (
            <Group gap={6}>
              {c.flags.map((f) => (
                <StatusPill key={f.code} tone="warning">
                  {f.text}
                </StatusPill>
              ))}
            </Group>
          ) : null}
          <Anchor href={`/me/payslips/${c.id}`} target="_blank" size="sm">
            Open the payslip
          </Anchor>
        </Stack>
      ) : null}
    </Drawer>
  );
}

/** Rigo's Warnings list: each flag in words, with who has it; picking one filters the table to them. */
function Warnings({ opened, onClose, warnings, onPick }) {
  return (
    <Drawer opened={opened} onClose={onClose} title="Warnings" size="lg">
      {warnings.length ? (
        <Stack gap="md">
          {warnings.map((w) => (
            <Stack key={w.code} gap={4}>
              <Group justify="space-between">
                <Text fw={600} size="sm">
                  {w.text}
                </Text>
                <Button size="compact-xs" variant="subtle" onClick={() => onPick(w.code)}>
                  Show these {w.count}
                </Button>
              </Group>
              <Text size="xs" c="dimmed">
                {w.people.map((p) => `${p.name} (${p.empCode})`).join(', ')}
              </Text>
            </Stack>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          Nothing to check in these payslips.
        </Text>
      )}
    </Drawer>
  );
}

/**
 * The Calculate & review table (PP-7; Rigo: Salary Processing step 6): the shared payroll filter row, the Total, Regular,
 * Adjustments, Arrears and Structure views, flags in words, a Warnings list, each row's calculation, and a download of
 * the view on screen. Totals follow the filter.
 */
export function RunReview({ runId, varianceRows = [], flaggedOnly = false }) {
  const [filters, setFilters] = useState({ population: 'all' });
  const [view, setView] = useState('total');
  const [flag, setFlag] = useState('');
  const [openWarnings, setOpenWarnings] = useState(false);
  const [slip, setSlip] = useState(null);
  const options = useQuery(() => compliance.filterOptions(), []);
  const params = reviewParams(filters, view, flag);
  const key = JSON.stringify(params);
  const q = useQuery(() => payApi.runReview(runId, params), [runId, key]);
  const d = q.data;
  const rows = (d?.rows ?? []).filter((r) => !flaggedOnly || r.flags.length);
  const isTotal = view === 'total';
  const download = async () => {
    try {
      await payApi.runReviewCsv(runId, params, `pay-run-${view}.csv`);
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters
          uses={['placement', 'group']}
          filters={filters}
          setFilters={(patch) => setFilters((f) => ({ ...f, ...patch }))}
          options={options.data}
        />
        <Group gap="xs">
          <Button variant="default" leftSection={<IconAlertTriangle {...ICON} />} onClick={() => setOpenWarnings(true)} disabled={!d}>
            Warnings{d?.warnings?.length ? ` (${d.warnings.length})` : ''}
          </Button>
          <Button variant="default" leftSection={<IconDownload {...ICON} />} onClick={download} disabled={!d}>
            Download
          </Button>
        </Group>
      </Group>
      <Group justify="space-between" wrap="wrap">
        <SegmentedControl value={view} onChange={setView} data={REVIEW_VIEWS} />
        {flag ? (
          <Button size="xs" variant="subtle" color="gray" onClick={() => setFlag('')}>
            {`Showing: ${d?.warnings?.find((w) => w.code === flag)?.text ?? flag}. Show everyone`}
          </Button>
        ) : null}
      </Group>
      {d ? (
        <StatStrip
          stats={[
            { key: 'n', label: 'Payslips', value: d.totals.count },
            { key: 'gross', label: 'Gross pay', value: fmtMoney(d.totals.gross) },
            { key: 'tds', label: 'TDS', value: fmtMoney(d.totals.tds) },
            { key: 'net', label: 'Net pay', value: fmtMoney(d.totals.net) },
          ]}
        />
      ) : null}
      {q.error ? (
        <EmptyState compact title="The payslips could not be loaded" hint={String(q.error)} />
      ) : d && !rows.length ? (
        <EmptyState
          compact
          title="No payslips in this view"
          hint={
            view === 'adjusted'
              ? 'Nobody has a one-time input in this run.'
              : view === 'arrears'
                ? 'Nobody has arrears in this run.'
                : 'Clear the filters to see everyone.'
          }
        />
      ) : d ? (
        <Paper withBorder style={{ overflow: 'hidden' }}>
          <ScrollArea.Autosize mah="70vh" type="auto">
            <Table stickyHeader miw={900}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Employee</Table.Th>
                  <Table.Th>Branch</Table.Th>
                  <Table.Th ta="right">Paid days</Table.Th>
                  <Table.Th ta="right">Unpaid days</Table.Th>
                  {d.columns.map((c) => (
                    <Table.Th key={c.code} ta="right">
                      {c.name}
                    </Table.Th>
                  ))}
                  {isTotal ? (
                    <>
                      <Table.Th ta="right">Gross</Table.Th>
                      <Table.Th ta="right">Deductions</Table.Th>
                      <Table.Th ta="right">Net</Table.Th>
                      <Table.Th ta="right">vs last run</Table.Th>
                    </>
                  ) : null}
                  <Table.Th>Flags</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((r) => (
                  <Table.Tr key={r.id} onClick={() => setSlip(r.id)} style={{ cursor: 'pointer' }}>
                    <Table.Td>
                      <Text size="sm" fw={500}>
                        {r.name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {[r.empCode, r.designation].filter(Boolean).join(' · ')}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{r.branch ?? '—'}</Text>
                      {r.department ? (
                        <Text size="xs" c="dimmed">
                          {r.department}
                        </Text>
                      ) : null}
                    </Table.Td>
                    <Table.Td ta="right" className="num">
                      {r.paidDays}
                    </Table.Td>
                    <Table.Td ta="right" className="num">
                      {r.unpaidDays}
                    </Table.Td>
                    {d.columns.map((c) => (
                      <Table.Td key={c.code} ta="right" className="num">
                        {Number(r.heads[c.code]) ? money(r.heads[c.code]) : '–'}
                      </Table.Td>
                    ))}
                    {isTotal ? (
                      <>
                        <Table.Td ta="right" className="num">
                          {money(r.gross)}
                        </Table.Td>
                        <Table.Td ta="right" className="num">
                          {money(r.totalDeductions)}
                        </Table.Td>
                        <Table.Td ta="right" className="num" fw={600}>
                          {money(r.net)}
                        </Table.Td>
                        <Table.Td ta="right">
                          <Text size="xs" c="dimmed" className="num">
                            {varianceText(varianceRows.find((x) => x.employeeId === r.employeeId))}
                          </Text>
                        </Table.Td>
                      </>
                    ) : null}
                    <Table.Td>
                      <Group gap={4}>
                        {r.flags.map((f) => (
                          <StatusPill key={f.code} tone="warning" size="sm">
                            {f.text}
                          </StatusPill>
                        ))}
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
              <Table.Tfoot style={{ borderTop: '1px solid var(--hj-line)' }}>
                <Table.Tr>
                  <Table.Th colSpan={4}>Total ({d.totals.count})</Table.Th>
                  {d.columns.map((c) => (
                    <Table.Th key={c.code} ta="right" className="num">
                      {money(d.totals.heads[c.code])}
                    </Table.Th>
                  ))}
                  {isTotal ? (
                    <>
                      <Table.Th ta="right" className="num">
                        {money(d.totals.gross)}
                      </Table.Th>
                      <Table.Th ta="right" className="num">
                        {money(d.totals.totalDeductions)}
                      </Table.Th>
                      <Table.Th ta="right" className="num">
                        {money(d.totals.net)}
                      </Table.Th>
                      <Table.Th />
                    </>
                  ) : null}
                  <Table.Th />
                </Table.Tr>
              </Table.Tfoot>
            </Table>
          </ScrollArea.Autosize>
        </Paper>
      ) : null}
      <Warnings
        opened={openWarnings}
        onClose={() => setOpenWarnings(false)}
        warnings={d?.warnings ?? []}
        onPick={(code) => {
          setFlag(code);
          setOpenWarnings(false);
        }}
      />
      <Calculation runId={runId} slipId={slip} onClose={() => setSlip(null)} />
    </Stack>
  );
}
