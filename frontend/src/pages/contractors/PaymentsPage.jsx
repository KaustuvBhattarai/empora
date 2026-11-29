import { Button, Group, SegmentedControl, Stack, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconClockHour4, IconDownload, IconPlus, IconSearch } from '@tabler/icons-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { contractors as api } from '../../api/contractors';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { PAYMENT_COLUMNS } from './OverviewPage';
import { AttendanceBillDrawer, ICON, npr, PaymentDrawer, PaymentStatus } from './shared';

const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'draft', label: 'Drafts' },
  { value: 'pending', label: 'Waiting' },
  { value: 'approved', label: 'To pay' },
  { value: 'paid', label: 'Paid' },
];

/** Every contractor payment, newest first, with its status. */
export default function ContractorPaymentsPage() {
  const nav = useNavigate();
  const [f, setFilters] = useUrlFilters({ status: 'all', q: '' });
  const [q, setQ] = useState(f.q);
  const [debounced] = useDebouncedValue(q, 250);
  const status = FILTERS.some((x) => x.value === f.status) ? f.status : 'all';
  const list = useQuery(
    () => api.payments({ ...(status === 'all' ? {} : { status }), ...(debounced.trim() ? { q: debounced.trim() } : {}) }),
    [status, debounced],
  );
  const [adding, setAdding] = useState(null); // 'bill' | 'attendance'
  const bankList = () => api.downloadBankList().catch((e) => toast.err(e, 'Download failed'));
  const rows = list.data?.payments ?? [];

  return (
    <Stack gap="lg">
      <PageHeader
        title="Contractor payments"
        subtitle="Bills from labour suppliers and individual contractors. VAT and TDS come from the approved tax rules."
        actions={
          <Group gap="xs">
            <Button variant="default" leftSection={<IconDownload {...ICON} />} onClick={bankList}>
              Bank list
            </Button>
            <Button variant="default" leftSection={<IconClockHour4 {...ICON} />} onClick={() => setAdding('attendance')}>
              From attendance
            </Button>
            <Button leftSection={<IconPlus {...ICON} />} onClick={() => setAdding('bill')}>
              New bill
            </Button>
          </Group>
        }
      />
      <Group justify="space-between" wrap="wrap" gap="sm">
        <SegmentedControl size="xs" value={status} onChange={(v) => setFilters({ status: v })} data={FILTERS} aria-label="Show payments" />
        <TextInput
          size="xs"
          w={260}
          leftSection={<IconSearch size={14} stroke={1.6} />}
          data-list-search
          aria-keyshortcuts="/"
          placeholder="Contractor or bill number"
          aria-label="Search payments"
          value={q}
          onChange={(e) => {
            setQ(e.currentTarget.value);
            setFilters({ q: e.currentTarget.value });
          }}
        />
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        rowHref={(r) => `/contractors/payments/${r.id}`}
        rowLabel={(r) => `Open payment ${r.invoiceNo ?? ''}`}
        emptyTitle={status === 'all' && !debounced ? 'No contractor payments yet' : 'No payments match'}
        emptyHint={status === 'all' && !debounced ? 'Enter a contractor’s bill with New bill.' : undefined}
        columns={[
          ...PAYMENT_COLUMNS.slice(0, 4),
          { key: 'vat', header: 'VAT', align: 'right', render: (r) => npr(r.vat) },
          { key: 'tds', header: 'TDS', align: 'right', render: (r) => npr(r.tds) },
          PAYMENT_COLUMNS[4],
          { key: 'status', header: 'Status', render: (r) => <PaymentStatus status={r.status} size="sm" /> },
          { key: 'when', header: 'Paid on', render: (r) => (r.paidOn ? fmtAd(r.paidOn) : '—') },
        ]}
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
