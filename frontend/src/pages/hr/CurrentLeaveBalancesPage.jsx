import { Anchor, Button, Group, Pagination, Select, Stack, Table, Text, UnstyledButton } from '@mantine/core';
import { IconFileDownload } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi, settings as settingsApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { Drawer } from '@/components/Panel';
import { safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { leaveYearOf, leaveYearOptions, plainDays } from './leaveBalances';

/**
 * Leave & Time › Current Leave Balances (RigoHR): employees down the page, one column per leave type, plain numbers.
 * The number is the balance after booked leave (what an employee can still take); a number opens the employee's
 * year summary (last year, added, carried, adjusted, taken, encashed, lapsed, current, pending) for a leave year of
 * your choice, and the leave log with a running balance. Adjust opens the leave adjustment page for that person
 * and type.
 */
export default function CurrentLeaveBalancesPage() {
  const [branchId, setBranchId] = useState(null);
  const [orgUnitId, setOrgUnitId] = useState(null);
  const [asOf, setAsOf] = useState(null);
  const [open, setOpen] = useState(null); // { row, typeId }
  const [downloading, setDownloading] = useState(false);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const query = useMemo(
    () => ({ ...(branchId ? { branchId } : {}), ...(orgUnitId ? { orgUnitId } : {}), ...(asOf ? { asOf } : {}) }),
    [branchId, orgUnitId, asOf],
  );
  const grid = useQuery(() => leaveApi.balanceGrid(query), [query]);
  const types = grid.data?.types ?? [];
  const rows = grid.data?.rows ?? [];
  const download = async () => {
    setDownloading(true);
    try {
      await leaveApi.balanceGridCsv(query, `current-leave-balances-${todayNpt()}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setDownloading(false);
    }
  };
  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));

  return (
    <Stack gap="md">
      <PageHeader
        title="Current leave balances"
        subtitle="Each employee's leave by type, after leave already booked. Pick a number for the year summary and the leave log."
        actions={
          <>
            <Button variant="default" component={Link} to="/leave/balances">
              Adjust balances
            </Button>
            <Button variant="default" leftSection={<IconFileDownload size={16} stroke={1.6} />} loading={downloading} onClick={download}>
              Download
            </Button>
          </>
        }
      />
      <Group gap="xs" wrap="wrap" align="flex-end" className="hj-filter-bar">
        <Select
          label="Branch"
          placeholder="All branches"
          data={branchOpts}
          value={branchId}
          onChange={setBranchId}
          clearable
          searchable
          w={200}
        />
        <Select
          label="Department"
          placeholder="All departments"
          data={unitOpts}
          value={orgUnitId}
          onChange={setOrgUnitId}
          clearable
          searchable
          w={220}
        />
        <DateField label="As of" value={asOf} onChange={setAsOf} clearable w={170} />
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employee_id}
        loading={grid.loading}
        error={grid.error}
        onRetry={grid.reload}
        emptyTitle="No employees"
        emptyHint="Change the branch, the department or the date."
        minWidth={420 + types.length * 110}
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            minWidth: 200,
            render: (r) => (
              <>
                <Text size="sm">{r.name_en}</Text>
                <Text size="xs" c="dimmed" className="num">
                  {r.emp_code}
                </Text>
              </>
            ),
          },
          {
            key: 'place',
            header: 'Branch / Department',
            hideOnMobile: true,
            render: (r) => (
              <>
                <Text size="sm">{r.branch || '-'}</Text>
                <Text size="xs" c="dimmed">
                  {r.department}
                </Text>
              </>
            ),
          },
          ...types.map((t) => ({
            key: t.code,
            header: t.name,
            align: 'right',
            nowrap: true,
            render: (r) => (
              <UnstyledButton
                style={{ textAlign: 'right' }}
                onClick={() => setOpen({ row: r, typeId: t.id })}
                aria-label={`${t.name} balance of ${r.name_en}: ${plainDays(r[`c_${t.code}`])}`}
              >
                <Text size="sm" className="num" fw={500}>
                  {plainDays(r[`c_${t.code}`])}
                </Text>
                {r[`pending_${t.code}`] ? (
                  <Text size="xs" c="dimmed" className="num">
                    {plainDays(r[`pending_${t.code}`])} pending
                  </Text>
                ) : null}
              </UnstyledButton>
            ),
          })),
        ]}
      />
      <BalanceSheet open={open} onClose={() => setOpen(null)} />
    </Stack>
  );
}

/** One employee's year summary and the leave log with a running balance. */
function BalanceSheet({ open, onClose }) {
  const row = open?.row;
  const [typeId, setTypeId] = useState(null);
  const [year, setYear] = useState(null);
  const [page, setPage] = useState(1);
  const [seen, setSeen] = useState(null);
  // The employee's own current leave year, as the server works it out (an anniversary company has one per person).
  const [currentYear, setCurrentYear] = useState(null);
  // A new employee (or number) opened resets the choices.
  if (open && seen !== open) {
    setSeen(open);
    setTypeId(open.typeId);
    setYear(null);
    setCurrentYear(null);
    setPage(1);
  }
  const bs = safeAdToBs(todayNpt());
  const yearNow = currentYear ?? leaveYearOf(bs);
  const yearValue = year ?? yearNow;
  // Without a year chosen the server answers with the person's current leave year, and says which it is.
  const summary = useQuery(() => leaveApi.balanceYear(row.employee_id, year ?? undefined), [row?.employee_id, year], { enabled: !!row });
  useEffect(() => {
    if (year === null && summary.data?.employeeId === row?.employee_id) setCurrentYear(summary.data.leaveYear);
  }, [summary.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const log = useQuery(() => leaveApi.ledgerPage(row.employee_id, typeId, yearValue, page), [row?.employee_id, typeId, yearValue, page], {
    enabled: !!row && !!typeId && (year !== null || currentYear !== null),
  });
  const typeOpts = (summary.data?.types ?? []).map((t) => ({ value: t.leaveTypeId, label: t.name }));
  const lines = log.data?.ledger ?? [];
  const pages = Math.max(1, Math.ceil((log.data?.total ?? 0) / (log.data?.pageSize ?? 100)));
  const num = (v) => (
    <Table.Td className="num" style={{ textAlign: 'right' }}>
      {plainDays(v)}
    </Table.Td>
  );

  return (
    <Drawer opened={!!row} onClose={onClose} size="xl" title={<Text fw={600}>{row ? `${row.name_en} · leave` : ''}</Text>}>
      {row ? (
        <Stack gap="md">
          <Group gap="sm" align="flex-end" wrap="wrap">
            <Select
              label="Leave year"
              data={leaveYearOptions(yearNow)}
              value={String(yearValue)}
              onChange={(v) => {
                setYear(Number(v));
                setPage(1);
              }}
              allowDeselect={false}
              w={170}
            />
            {summary.data?.mode === 'anniversary' ? (
              <Text size="xs" c="dimmed" pb={8}>
                From the joining date: {summary.data.label}
              </Text>
            ) : null}
            <Anchor component={Link} to={`/leave/balances?employee=${row.employee_id}${typeId ? `&type=${typeId}` : ''}`} size="sm" pb={6}>
              Adjust this balance
            </Anchor>
          </Group>
          <div>
            <SectionTitle hint="From the leave ledger. Pending days are held by requests waiting for approval.">Year summary</SectionTitle>
            {summary.data?.types?.length ? (
              <div style={{ overflowX: 'auto' }}>
                <Table withRowBorders miw={760}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Leave</Table.Th>
                      {['Last year', 'Added', 'Carried', 'Adjusted', 'Taken', 'Encashed', 'Lapsed', 'Current', 'Pending'].map((h) => (
                        <Table.Th key={h} style={{ textAlign: 'right' }}>
                          {h}
                        </Table.Th>
                      ))}
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {summary.data.types.map((t) => (
                      <Table.Tr key={t.leaveTypeId} onClick={() => setTypeId(t.leaveTypeId)} style={{ cursor: 'pointer' }}>
                        <Table.Td>
                          <Text size="sm" fw={t.leaveTypeId === typeId ? 600 : 400}>
                            {t.name}
                          </Text>
                        </Table.Td>
                        {num(t.lastYear)}
                        {num(t.added)}
                        {num(t.carryForward)}
                        {num(t.adjusted)}
                        {num(t.taken)}
                        {num(t.encashed)}
                        {num(t.lapsed)}
                        {num(summary.data.leaveYear === yearNow ? t.current : t.closing)}
                        {num(t.pending)}
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </div>
            ) : (
              <EmptyState compact title="No leave in this year" hint="Pick another leave year." />
            )}
          </div>
          <div>
            <SectionTitle hint="Oldest first. The balance runs from the first entry, so the last line is the balance after booked leave.">
              Leave log
            </SectionTitle>
            <Select
              label="Leave type"
              data={typeOpts}
              value={typeId}
              onChange={(v) => {
                setTypeId(v);
                setPage(1);
              }}
              w={260}
              mb="sm"
            />
            {lines.length ? (
              <div style={{ overflowX: 'auto' }}>
                <Table withRowBorders miw={560}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Date</Table.Th>
                      <Table.Th>Entry</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Days</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Balance</Table.Th>
                      <Table.Th>Note</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {lines.map((l) => (
                      <Table.Tr key={l.id}>
                        <Table.Td className="num">{String(l.effective_date)}</Table.Td>
                        <Table.Td>{String(l.reason).replace(/_/g, ' ')}</Table.Td>
                        <Table.Td className="num" style={{ textAlign: 'right' }}>
                          {Number(l.delta_days) > 0 ? '+' : ''}
                          {plainDays(l.delta_days)}
                        </Table.Td>
                        <Table.Td className="num" style={{ textAlign: 'right' }}>
                          {plainDays(l.balance)}
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm" c="dimmed">
                            {l.note ?? ''}
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </div>
            ) : (
              <EmptyState compact title="No entries" hint="Nothing was posted for this type in this leave year." />
            )}
            {pages > 1 ? <Pagination mt="sm" value={page} onChange={setPage} total={pages} size="sm" /> : null}
          </div>
        </Stack>
      ) : null}
    </Drawer>
  );
}
