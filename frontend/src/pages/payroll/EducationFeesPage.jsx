import { Button, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { EducationFeeSheet } from '../../components/pay/EducationFeeSheet';
import { FEE_STATES, feeState, fyLabel, paymentDateText } from '../../components/pay/educationFee';
import { fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { capHints } from '../../lib/taxCaps';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const money = (v) => fmtMoney(v, { currency: false });

function Person({ r }) {
  return (
    <>
      <Text size="sm" fw={500}>
        {r.name}
      </Text>
      <Text size="xs" c="dimmed">
        {r.empCode}
      </Text>
    </>
  );
}

/**
 * Payroll > Education fees (Rigo: Changes and Approvals > Children Education Fee and Children Education Fee Summary).
 * Entries: fees paid per child with their state; HR's own entries are Assigned and count at once, employees' requests
 * wait in Approvals. Summary: per employee, the year's approved entries, fees paid and the eligible tax deduction.
 */
export default function EducationFeesPage() {
  const bs = safeAdToBs(todayNpt());
  const currentFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const [f, setF] = useUrlFilters({ view: 'entries', fy: String(currentFy), state: '' });
  const fy = Number(f.fy) || currentFy;
  const summary = f.view === 'summary';
  const q = useQuery(
    () => (summary ? payApi.educationFeeSummary(fy) : payApi.educationFees({ fy, ...(f.state ? { state: f.state } : {}) })),
    [summary, fy, f.state],
  );
  const [adding, setAdding] = useState(false);
  const [cancelling, setCancelling] = useState(null);
  const fyOptions = [currentFy - 1, currentFy].map((y) => ({ value: String(y), label: `FY ${fyLabel(y)}` }));
  const hint = capHints({ educationFee: q.data?.rule ?? null }).educationFee;

  const cancel = async () => {
    try {
      await payApi.cancelEducationFee(cancelling.id);
      toast.ok('Entry cancelled. It no longer counts for tax.');
      setCancelling(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Education fees"
        subtitle="Children's education fees deducted from taxable income (Income Tax Act Sch. 1 s.1(16B)). Employees add their own from Tax savings; those requests wait in Approvals. An entry made here is Assigned and counts from the next pay run."
        actions={
          <Group gap="sm">
            <SegmentedControl
              value={summary ? 'summary' : 'entries'}
              onChange={(v) => setF({ view: v })}
              data={[
                { value: 'entries', label: 'Entries' },
                { value: 'summary', label: 'Summary' },
              ]}
            />
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAdding(true)}>
              New entry
            </Button>
          </Group>
        }
      />
      <Group gap="sm">
        <Select data={fyOptions} value={String(fy)} onChange={(v) => v && setF({ fy: v })} allowDeselect={false} w={150} />
        {summary ? (
          <Text size="sm" c="dimmed">
            Eligible: {hint}
          </Text>
        ) : (
          <Select
            placeholder="Any state"
            clearable
            data={Object.entries(FEE_STATES).map(([value, s]) => ({ value, label: s.label }))}
            value={f.state || null}
            onChange={(v) => setF({ state: v ?? '' })}
            w={170}
          />
        )}
      </Group>
      {summary ? (
        <DataTable
          rows={q.data?.rows ?? []}
          rowKey={(r) => r.employeeId}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle="No approved education fees"
          emptyHint="Approved and assigned entries of the year are totalled here."
          columns={[
            { key: 'employee', header: 'Employee', render: (r) => <Person r={r} /> },
            { key: 'fy', header: 'FY', render: (r) => r.fy },
            { key: 'entries', header: 'Entries', align: 'right', render: (r) => r.entries },
            { key: 'paid', header: 'Paid', align: 'right', render: (r) => money(r.paid) },
            { key: 'eligible', header: 'Eligible', align: 'right', render: (r) => money(r.eligible) },
          ]}
        />
      ) : (
        <DataTable
          rows={q.data?.rows ?? []}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle="No education fee entries"
          emptyHint="Entries for the fiscal year appear here."
          columns={[
            { key: 'employee', header: 'Employee', render: (r) => <Person r={r} /> },
            { key: 'paidOn', header: 'Payment date', render: (r) => paymentDateText(r) },
            { key: 'fy', header: 'FY', render: (r) => r.fy },
            {
              key: 'child',
              header: 'Paid for',
              render: (r) => `${r.child.name} (${r.child.relation === 'son' ? 'Son' : 'Daughter'})`,
            },
            { key: 'paid', header: 'Amount', align: 'right', render: (r) => money(r.paid) },
            { key: 'requested', header: 'Requested', render: (r) => r.requestedAt.slice(0, 10) },
            { key: 'reviewed', header: 'Reviewed by', render: (r) => r.reviewedBy ?? '—' },
            {
              key: 'state',
              header: 'State',
              render: (r) => <StatusPill tone={feeState(r.state).tone}>{feeState(r.state).label}</StatusPill>,
            },
            {
              key: 'actions',
              header: '',
              render: (r) =>
                ['request', 'recommended', 'approved', 'assigned'].includes(r.state) ? (
                  <Group justify="flex-end">
                    <Button size="xs" variant="subtle" color="red" onClick={() => setCancelling(r)}>
                      Cancel
                    </Button>
                  </Group>
                ) : null,
            },
          ]}
        />
      )}
      <EducationFeeSheet
        opened={adding}
        onClose={() => setAdding(false)}
        onSaved={q.reload}
        forHr
        fiscalYears={[currentFy - 1, currentFy]}
      />
      <ConfirmDialog
        opened={!!cancelling}
        onClose={() => setCancelling(null)}
        onConfirm={cancel}
        title="Cancel this entry?"
        message={
          cancelling ? `${cancelling.name}: NPR ${money(cancelling.paid)} for ${cancelling.child.name}. It stops counting for tax.` : ''
        }
        confirmLabel="Cancel entry"
      />
    </Stack>
  );
}
