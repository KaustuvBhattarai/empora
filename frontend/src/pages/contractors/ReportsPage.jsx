import { Button, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { contractors as api } from '../../api/contractors';
import { workforce } from '../../api/workforce';
import { BsMonthPicker, DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { addDays, bsMonthLabel, fmtAd, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ICON, npr, PaymentStatus } from './shared';

const REPORTS = [
  { value: 'ledger', label: 'Ledger' },
  { value: 'tds', label: 'TDS register' },
  { value: 'cost', label: 'By cost centre' },
];

const money = (key, header) => ({ key, header, align: 'right', nowrap: true, render: (r) => npr(r[key]) });

/** Contractor payment reports: a ledger per payee, the monthly TDS register, and cost by cost centre. */
export default function ContractorReportsPage() {
  const today = todayNpt();
  const bs = safeAdToBs(today) ?? { year: 2083, month: 1 };
  const [f, setFilters] = useUrlFilters({
    report: 'ledger',
    from: addDays(today, -89),
    to: today,
    contractorId: '',
    bsYear: bs.year,
    bsMonth: bs.month,
  });
  const report = REPORTS.some((r) => r.value === f.report) ? f.report : 'ledger';
  const range = { from: f.from, to: f.to, ...(f.contractorId ? { contractorId: f.contractorId } : {}) };
  const month = { bsYear: f.bsYear, bsMonth: f.bsMonth };
  const people = useQuery(() => workforce.contractors(), []);
  const q = useQuery(
    () => (report === 'ledger' ? api.ledger(range) : report === 'tds' ? api.tdsRegister(month) : api.costCentres(range)),
    [report, f.from, f.to, f.contractorId, f.bsYear, f.bsMonth],
  );
  const r = q.data;
  const name = report === 'ledger' ? 'ledger' : report === 'tds' ? 'tds' : 'cost-centres';
  const download = () =>
    (report === 'ledger' ? api.downloadLedger(range, `contractor-${name}.csv`)
      : report === 'tds' ? api.downloadTdsRegister(month, `contractor-${name}.csv`)
        : api.downloadCostCentres(range, `contractor-${name}.csv`)).catch((e) => toast.err(e, 'Download failed'));

  return (
    <Stack gap="lg">
      <PageHeader
        title="Contractor reports"
        subtitle="What each payee was billed and paid, the TDS to deposit each month, and where the cost falls."
        actions={
          <Button variant="default" leftSection={<IconDownload {...ICON} />} onClick={download} disabled={!r}>
            Download CSV
          </Button>
        }
      />
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
        <SegmentedControl size="xs" value={report} onChange={(v) => setFilters({ report: v })} data={REPORTS} aria-label="Report" />
        {report === 'tds' ? (
          <BsMonthPicker value={{ year: f.bsYear, month: f.bsMonth }} onChange={(v) => setFilters({ bsYear: v.year, bsMonth: v.month })} />
        ) : (
          <Group gap="xs" align="flex-end" wrap="wrap">
            <DateField label="From" value={f.from} onChange={(v) => v && setFilters({ from: v })} w={170} />
            <DateField label="To" value={f.to} onChange={(v) => v && setFilters({ to: v })} w={170} />
            <Select
              label="Contractor"
              placeholder="All"
              clearable
              searchable
              w={220}
              data={(people.data?.contractors ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.code})` }))}
              value={f.contractorId || null}
              onChange={(v) => setFilters({ contractorId: v ?? '' })}
            />
          </Group>
        )}
      </Group>
      {report === 'ledger' ? <Ledger q={q} /> : report === 'tds' ? <TdsRegister q={q} month={month} /> : <CostCentres q={q} />}
    </Stack>
  );
}

function Ledger({ q }) {
  const r = q.data;
  return (
    <>
      <Text size="sm" c="dimmed">
        Billed: approved and paid payments whose work period ends in the range. Paid: payments recorded as paid in the range. Approved, not
        paid: as of today.
      </Text>
      <StatStrip
        label="Ledger totals"
        stats={[
          { key: 'billed', label: 'Billed (to pay)', value: r ? npr(r.totals.billed) : null },
          { key: 'tds', label: 'TDS withheld', value: r ? npr(r.totals.tds) : null },
          { key: 'paid', label: 'Paid', value: r ? npr(r.totals.paid) : null },
          { key: 'outstanding', label: 'Approved, not paid', value: r ? npr(r.totals.outstanding) : null },
        ]}
      />
      <DataTable
        rows={r?.rows ?? []}
        minWidth={980}
        rowKey={(x) => x.contractorId ?? 'wage-sheet'}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nothing billed or paid in this range"
        columns={[
          { key: 'name', header: 'Payee', render: (x) => (x.code !== '—' ? `${x.name} (${x.code})` : x.name) },
          { key: 'bills', header: 'Bills', align: 'right', render: (x) => x.bills },
          money('gross', 'Work'),
          money('vat', 'VAT'),
          money('tds', 'TDS'),
          money('billed', 'Billed'),
          money('paid', 'Paid'),
          money('outstanding', 'Not paid'),
        ]}
      />
      {r?.payments ? (
        <>
          <SectionTitle>Payments</SectionTitle>
          <DataTable
            rows={r.payments}
            rowKey={(x) => x.id}
            rowHref={(x) => `/contractors/payments/${x.id}`}
            rowLabel={(x) => `Open payment ${x.invoiceNo ?? ''}`}
            emptyTitle="No payments"
            columns={[
              { key: 'period', header: 'Work period', render: (x) => `${fmtAd(x.from)} – ${fmtAd(x.to)}` },
              { key: 'bill', header: 'Bill', render: (x) => x.invoiceNo ?? '—' },
              money('net', 'To pay'),
              { key: 'status', header: 'Status', render: (x) => <PaymentStatus status={x.status} size="sm" /> },
              { key: 'paid', header: 'Paid on', render: (x) => (x.paidOn ? fmtAd(x.paidOn) : '—') },
            ]}
          />
        </>
      ) : null}
    </>
  );
}

function TdsRegister({ q, month }) {
  const r = q.data;
  return (
    <>
      <Text size="sm" c="dimmed">
        Payments recorded as paid in {bsMonthLabel(month.bsYear, month.bsMonth)} that withheld TDS, with corrections. The total is what is
        deposited with the tax office for the month.
      </Text>
      <StatStrip
        label="TDS totals"
        stats={[
          { key: 'base', label: 'Paid before VAT', value: r ? npr(r.totals.base) : null },
          { key: 'tds', label: 'TDS to deposit', value: r ? npr(r.totals.tds) : null },
          ...(r?.byCategory ?? []).map((c) => ({ key: c.category, label: c.category, value: npr(c.tds), hint: `${c.count} payments` })),
        ]}
      />
      <DataTable
        rows={r?.rows ?? []}
        rowKey={(x) => x.paymentId}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        rowHref={(x) => `/contractors/payments/${x.paymentId}`}
        rowLabel={(x) => `Open the payment to ${x.name}`}
        emptyTitle="No TDS was withheld from payments made this month"
        columns={[
          { key: 'paidOn', header: 'Paid on', render: (x) => fmtAd(x.paidOn) },
          { key: 'name', header: 'Payee', render: (x) => x.name },
          { key: 'pan', header: 'PAN', render: (x) => x.pan ?? '—' },
          { key: 'bill', header: 'Bill', render: (x) => x.invoiceNo ?? '—' },
          { key: 'category', header: 'Category', render: (x) => `${x.category}${x.rate ? ` · ${x.rate}%` : ''}` },
          money('base', 'Before VAT'),
          money('tds', 'TDS'),
        ]}
      />
    </>
  );
}

function CostCentres({ q }) {
  const r = q.data;
  return (
    <>
      <Text size="sm" c="dimmed">
        Approved and paid payments whose work period ends in the range, by the cost centre each worker was placed in. A bill without
        workers, or a worker without a cost centre, is not allocated. VAT is left out.
      </Text>
      <DataTable
        rows={r?.rows ?? []}
        rowKey={(x) => x.costCentreId ?? 'none'}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No approved contractor cost in this range"
        columns={[
          { key: 'name', header: 'Cost centre', render: (x) => (x.code !== '—' ? `${x.name} (${x.code})` : x.name) },
          { key: 'workers', header: 'Workers', align: 'right', render: (x) => x.workers },
          money('amount', 'Cost before VAT'),
        ]}
      />
      {r ? (
        <Text size="sm" ta="right">
          Total <b>{npr(r.totals.amount)}</b>
        </Text>
      ) : null}
    </>
  );
}
