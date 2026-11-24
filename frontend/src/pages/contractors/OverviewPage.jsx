import { Button, Stack } from '@mantine/core';
import { IconClockHour4, IconDownload, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { contractors as api } from '../../api/contractors';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { bsMonthLabel, fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { AttendanceBillDrawer, ICON, contractorLabel, npr, PaymentDrawer } from './shared';

export const PAYMENT_COLUMNS = [
  { key: 'contractor', header: 'Payee', render: (r) => contractorLabel(r.contractor) },
  { key: 'source', header: 'From', render: (r) => (r.source === 'attendance' ? 'Attendance' : 'Bill') },
  { key: 'period', header: 'Work period', render: (r) => `${fmtAd(r.from)} – ${fmtAd(r.to)}` },
  { key: 'bill', header: 'Bill', render: (r) => r.invoiceNo ?? '—' },
  { key: 'net', header: 'To pay', align: 'right', render: (r) => npr(r.net) },
];

const payments = (t) => (t ? `${t.count} ${t.count === 1 ? 'payment' : 'payments'}` : null);

/** What contractors are owed: drafts, payments waiting for approval, approved ones to pay, and this month's payments. */
export default function ContractorsOverviewPage() {
  const nav = useNavigate();
  const s = useQuery(() => api.summary(), []);
  const pending = useQuery(() => api.payments({ status: 'pending' }), []);
  const toPay = useQuery(() => api.payments({ status: 'approved' }), []);
  const [adding, setAdding] = useState(null); // 'bill' | 'attendance'
  const d = s.data;
  const month = d ? bsMonthLabel(d.month.bsYear, d.month.bsMonth) : '';
  const bankList = () => api.downloadBankList().catch((e) => toast.err(e, 'Download failed'));
  const link = (status) => `/contractors/payments?status=${status}`;

  return (
    <Stack gap="lg">
      <PageHeader
        title="Contractor payments"
        subtitle="Labour suppliers, individual contractors and the company's own contract workers are paid here, outside payroll. One person prepares a payment; someone else approves it and records it as paid."
        actions={
          <>
            <Button variant="default" leftSection={<IconClockHour4 {...ICON} />} onClick={() => setAdding('attendance')}>
              From attendance
            </Button>
            <Button leftSection={<IconPlus {...ICON} />} onClick={() => setAdding('bill')}>
              New bill
            </Button>
          </>
        }
      />
      <StatStrip
        label="Contractor payments"
        stats={[
          {
            key: 'drafts',
            label: 'Drafts',
            value: d ? d.drafts.count : null,
            hint: d && d.drafts.count ? npr(d.drafts.amount) : null,
            to: link('draft'),
          },
          {
            key: 'pending',
            label: 'Waiting for approval',
            value: d ? npr(d.pending.amount) : null,
            hint: payments(d?.pending),
            tone: 'warning',
            to: link('pending'),
          },
          {
            key: 'toPay',
            label: 'Approved, to pay',
            value: d ? npr(d.toPay.amount) : null,
            hint: payments(d?.toPay),
            to: link('approved'),
          },
          {
            key: 'paid',
            label: `Paid in ${month || 'this month'}`,
            value: d ? npr(d.paidThisMonth.amount) : null,
            hint: payments(d?.paidThisMonth),
            to: link('paid'),
          },
          { key: 'tds', label: `TDS withheld in ${month || 'this month'}`, value: d ? npr(d.tdsThisMonth) : null },
        ]}
      />
      <SectionTitle>Waiting for approval</SectionTitle>
      <DataTable
        rows={pending.data?.payments ?? []}
        rowKey={(r) => r.id}
        loading={pending.loading}
        error={pending.error}
        onRetry={pending.reload}
        rowHref={(r) => `/contractors/payments/${r.id}`}
        rowLabel={(r) => `Open the payment to ${contractorLabel(r.contractor)}`}
        emptyTitle="Nothing waits for approval"
        columns={PAYMENT_COLUMNS}
      />
      <SectionTitle
        actions={
          <Button
            size="xs"
            variant="default"
            leftSection={<IconDownload {...ICON} />}
            onClick={bankList}
            disabled={!toPay.data?.payments?.length}
          >
            Bank list (CSV)
          </Button>
        }
        hint="The bank list has each contractor's account number for the transfer. Record each payment as paid once the bank has sent it."
      >
        Approved, to pay
      </SectionTitle>
      <DataTable
        rows={toPay.data?.payments ?? []}
        rowKey={(r) => r.id}
        loading={toPay.loading}
        error={toPay.error}
        onRetry={toPay.reload}
        rowHref={(r) => `/contractors/payments/${r.id}`}
        rowLabel={(r) => `Open the payment to ${contractorLabel(r.contractor)}`}
        emptyTitle="Nothing approved is waiting to be paid"
        columns={PAYMENT_COLUMNS}
      />
      <PaymentDrawer opened={adding === 'bill'} onClose={() => setAdding(null)} onSaved={(p) => nav(`/contractors/payments/${p.id}`)} />
      <AttendanceBillDrawer
        opened={adding === 'attendance'}
        onClose={() => setAdding(null)}
        onSaved={(p) => nav(`/contractors/payments/${p.id}`)}
      />
    </Stack>
  );
}
