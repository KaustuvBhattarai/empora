import { Button, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconPlus, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ledger } from '../../api/ledger';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtMoney } from '../../lib/format';
import { KIND_LABEL, deductedOf, loanState } from '../../lib/loans';
import { useQuery } from '../../lib/useQuery';
import { LoanChange, LoanDetail } from './loans/LoanDetail';
import { LoanForm } from './loans/LoanForm';
import { LoanHeads } from './loans/LoanHeads';
import { LoanImport } from './loans/LoanImport';

const VIEWS = [
  { value: 'running', label: 'Running' },
  { value: 'history', label: 'History' },
  { value: 'heads', label: 'Heads' },
];
const KINDS = [{ value: '', label: 'All heads' }, ...Object.entries(KIND_LABEL).map(([value, label]) => ({ value, label }))];

/**
 * Loans and advances as Rigo keeps them (PS-10): every loan or advance with its head, monthly deduction, deducted,
 * remaining and remaining months; the payment schedule of each; Rigo's heads; and the load of Rigo's register.
 * ?kind= (advance, loan, general_advance) opens one kind of head: Rigo's Loan Deduction and Advance Deduction.
 */
export default function LoansPage() {
  const [params, setParams] = useSearchParams();
  const view = VIEWS.some((v) => v.value === params.get('view')) ? params.get('view') : 'running';
  const kind = KIND_LABEL[params.get('kind')] ? params.get('kind') : '';
  const [employeeId, setEmployeeId] = useState(params.get('employeeId'));
  const setParam = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  const schemes = useQuery(() => ledger.schemes(), []);
  const q = useQuery(
    () =>
      view === 'heads'
        ? Promise.resolve(null)
        : ledger.loans({ employeeId: employeeId ?? undefined, schemeKind: kind || undefined, status: view }),
    [employeeId, kind, view],
  );
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [detail, setDetail] = useState(null);
  const [change, setChange] = useState(null);
  const reload = async () => {
    await Promise.all([q.reload(), schemes.reload()]);
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Loans & advances"
        subtitle="Each head is deducted on its own payslip line after statutory deductions (Labour Act, section 38)."
        actions={
          <>
            <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => setImporting(true)}>
              Load from Rigo
            </Button>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAdding(true)}>
              Add loan or advance
            </Button>
          </>
        }
      />
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <SegmentedControl value={view} onChange={(v) => setParam('view', v === 'running' ? null : v)} data={VIEWS} />
        {view === 'heads' ? null : (
          <Group gap="sm" align="flex-end">
            <Select label="Head type" data={KINDS} value={kind} onChange={(v) => setParam('kind', v)} allowDeselect={false} w={190} />
            <EmployeePicker value={employeeId} onChange={setEmployeeId} status="all" w={240} />
          </Group>
        )}
      </Group>
      {view === 'heads' ? (
        <LoanHeads schemes={schemes.data?.schemes} loading={schemes.loading} error={schemes.error} onChanged={reload} />
      ) : (
        <DataTable
          rows={q.data?.loans ?? []}
          rowKey={(l) => l.id}
          loading={q.loading}
          error={q.error}
          emptyTitle={view === 'history' ? 'No closed loans or advances' : 'No running loans or advances'}
          emptyHint="When you lend money or pay salary in advance, add it here and the instalments come off payroll on its own line."
          onRowClick={(l) => setDetail(l.id)}
          columns={[
            {
              key: 'emp_code',
              header: 'Employee',
              render: (l) => (
                <>
                  <Text size="sm" fw={500}>
                    {l.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {l.emp_code}
                  </Text>
                </>
              ),
            },
            {
              key: 'scheme',
              header: 'Head',
              render: (l) => (
                <>
                  <Text size="sm">{l.scheme_name ?? 'Loan instalment'}</Text>
                  <Text size="xs" c="dimmed">
                    {l.scheme_kind ? KIND_LABEL[l.scheme_kind] : l.kind === 'advance' ? 'Advance (shared line)' : 'Loan (shared line)'}
                  </Text>
                </>
              ),
            },
            { key: 'principal', header: 'Amount', align: 'right', render: (l) => <span className="num">{fmtMoney(l.principal)}</span> },
            {
              key: 'emi',
              header: 'Monthly deduction',
              align: 'right',
              render: (l) => (l.schedule_mode === 'month_wise' ? 'Month-wise' : <span className="num">{fmtMoney(l.emi)}</span>),
            },
            { key: 'deducted', header: 'Deducted', align: 'right', render: (l) => <span className="num">{fmtMoney(deductedOf(l))}</span> },
            { key: 'remaining', header: 'Remaining', align: 'right', render: (l) => <span className="num">{fmtMoney(l.remaining)}</span> },
            {
              key: 'months',
              header: 'Remaining months',
              align: 'right',
              render: (l) => <span className="num">{l.remaining_months}</span>,
            },
            { key: 'start', header: 'Starts', nowrap: true, render: (l) => l.start_label },
            {
              key: 'status',
              header: 'Status',
              render: (l) => {
                const s = loanState(l);
                return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
              },
            },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (l) =>
                l.status === 'closed' ? null : (
                  <Group gap={4} justify="flex-end" wrap="nowrap" onClick={(e) => e.stopPropagation()}>
                    <Button size="xs" variant="default" onClick={() => setChange({ loan: l, action: 'emi' })}>
                      {l.schedule_mode === 'month_wise' ? 'Change months' : 'Change'}
                    </Button>
                    <Button
                      size="xs"
                      variant="default"
                      onClick={() => setChange({ loan: l, action: l.status === 'paused' ? 'active' : 'paused' })}
                    >
                      {l.status === 'paused' ? 'Resume' : 'Pause'}
                    </Button>
                    <Button size="xs" variant="default" color="red" onClick={() => setChange({ loan: l, action: 'closed' })}>
                      Close
                    </Button>
                  </Group>
                ),
            },
          ]}
        />
      )}
      <LoanForm opened={adding} onClose={() => setAdding(false)} onSaved={reload} schemes={schemes.data?.schemes} employeeId={employeeId} />
      <LoanImport opened={importing} onClose={() => setImporting(false)} onLoaded={reload} />
      <LoanDetail loanId={detail} onClose={() => setDetail(null)} />
      <LoanChange change={change} onClose={() => setChange(null)} onSaved={reload} />
    </Stack>
  );
}
