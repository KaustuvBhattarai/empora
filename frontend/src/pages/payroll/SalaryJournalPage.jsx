import { Anchor, Button, Group, Select, Stack, Text } from '@mantine/core';
import { IconAlertTriangle, IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { settings as settingsApi } from '../../api';
import { ledger } from '../../api/ledger';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const POPULATION = [
  { value: 'active', label: 'Active Employees' },
  { value: 'retired', label: 'Retired Employees' },
  { value: 'all', label: 'All Employees' },
];

function lastMonth() {
  const bs = safeAdToBs(todayNpt());
  if (!bs) return { year: 2083, month: 1 };
  return bs.month === 1 ? { year: bs.year - 1, month: 12 } : { year: bs.year, month: bs.month - 1 };
}

/**
 * Rigo's Salary Journal (PR-5): the accounting voucher of a month's locked pay, each pay head on its account by the
 * voucher setting (PS-11). Debits are positive, credits negative; the download is refused while a head with an amount
 * has no account.
 */
export default function SalaryJournalPage() {
  const [period, setPeriod] = useState(lastMonth);
  const [branchId, setBranchId] = useState(null);
  const [employeeId, setEmployeeId] = useState(null);
  const [population, setPopulation] = useState('active');
  const branches = useQuery(() => settingsApi.branches(), []);
  const query = {
    bsYear: period.year,
    bsMonth: period.month,
    branchId: branchId ?? undefined,
    employeeId: employeeId ?? undefined,
    population,
  };
  const q = useQuery(() => ledger.journal(query), [period.year, period.month, branchId, employeeId, population]);
  const j = q.data;
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      await ledger.journalCsv(query, `salary-journal-${period.year}-${String(period.month).padStart(2, '0')}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const diff = Number(j?.totals?.difference ?? 0);
  return (
    <Stack gap="lg">
      <PageHeader
        title="Salary journal"
        actions={
          <Button
            leftSection={<IconDownload size={16} stroke={1.6} />}
            loading={busy}
            disabled={!j?.lines?.length || j.unmapped.length > 0}
            onClick={download}
          >
            Download
          </Button>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <BsMonthPicker label="Payroll period" value={period} onChange={setPeriod} />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          value={branchId}
          onChange={setBranchId}
          w={200}
        />
        <EmployeePicker value={employeeId} onChange={setEmployeeId} status="all" w={240} />
        <Select
          label="Employees"
          data={POPULATION}
          value={population}
          onChange={(v) => v && setPopulation(v)}
          allowDeselect={false}
          w={190}
        />
      </Group>
      {j ? (
        <StatStrip
          label="Journal totals"
          stats={[
            { key: 'debits', label: 'Debits', value: fmtMoney(j.totals.debits) },
            { key: 'credits', label: 'Credits', value: fmtMoney(j.totals.credits) },
            {
              key: 'difference',
              label: 'Difference',
              value: fmtMoney(j.totals.difference),
              tone: diff === 0 ? 'success' : 'danger',
              help: 'Debits less credits. It is 0 when every head with an amount has an account.',
            },
            { key: 'employees', label: 'Employees', value: j.employees },
          ]}
        />
      ) : null}
      {j?.unmapped?.length ? (
        <Group gap={6} wrap="wrap">
          <span className="hj-note">
            <IconAlertTriangle size={14} stroke={1.6} />
            Not mapped: {j.unmapped.map((u) => `${u.name} (${fmtMoney(u.amount)})`).join(', ')}.
          </span>
          <Anchor component={Link} to="/payroll/accounting?view=mapping" size="xs">
            Associate them with an account
          </Anchor>
        </Group>
      ) : null}
      <DataTable
        rows={j?.lines ?? []}
        rowKey={(r) => `${r.accountCode}-${r.groupedBy}-${r.employeeId ?? r.groupCode}-${r.name}`}
        loading={q.loading}
        error={q.error?.status === 409 || q.error?.status === 400 ? null : q.error}
        emptyTitle="No locked pay for this month"
        emptyHint={q.error?.message ?? 'The journal is made from locked pay runs. Lock the month’s run, then come back.'}
        caption={j ? `${j.period.label}, ${j.lines.length} lines` : undefined}
        columns={[
          { key: 'groupedBy', header: 'Grouped by', render: (r) => r.groupedBy },
          { key: 'groupCode', header: 'Group code', render: (r) => <span className="num">{r.groupCode}</span> },
          { key: 'accountName', header: 'Account name', render: (r) => r.accountName },
          { key: 'accountCode', header: 'Account code', render: (r) => <span className="num">{r.accountCode}</span> },
          { key: 'name', header: 'Name', render: (r) => r.name },
          { key: 'employeeLedgerCode', header: 'Employee ledger code', render: (r) => r.employeeLedgerCode || '—' },
          { key: 'amount', header: 'Amount', align: 'right', render: (r) => <span className="num">{fmtMoney(r.amount)}</span> },
          { key: 'description', header: 'Description', render: (r) => r.description },
        ]}
      />
      <Text size="xs" c="dimmed">
        Positive amounts are debits, negative are credits. Net-pay lines show the bank account’s last 4 digits here; the download has it in
        full.
      </Text>
    </Stack>
  );
}
