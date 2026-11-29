import { Button, Select, Stack, Tabs, Text } from '@mantine/core';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ot as otApi, regularisation as regApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtDateShort, fmtTime, minutesToHm } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';

const STATUS_OPTS = [
  { value: 'pending', label: 'Pending' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
];

const nameCell = (r) => (
  <>
    <Text size="sm" fw={500}>
      {r.name_en}
    </Text>
    <Text size="xs" c="dimmed">
      {r.emp_code}
    </Text>
  </>
);

function kindLabel(r) {
  const KIND = {
    wfh: 'Work from home',
    missed_punch: 'Missed punch',
    on_duty: 'On duty elsewhere',
    half_day: 'Half day',
    shift_change: 'Shift change',
  };
  const base = KIND[r.kind] ?? r.kind.replace(/_/g, ' ');
  if (!r.punch_time) return base;
  const dir = r.punch_direction?.toLowerCase() === 'in' ? 'clock-in' : r.punch_direction ? 'clock-out' : '';
  return `${base}, ${dir ? `${dir} ` : ''}at ${fmtTime(r.punch_time)}`;
}

/**
 * Time Requests: every attendance correction and overtime request across the company, by status. Leave requests have
 * their own page (Leave & Time › Leave Requests, /leave/history). Decisions are made from the Approvals inbox.
 */
export default function TimeRequestsPage() {
  const nav = useNavigate();
  const [status, setStatus] = useState('pending');
  const regs = useQuery(() => regApi.list({ scope: 'all', status }), [status]);
  const ots = useQuery(() => otApi.requests({ scope: 'all', status }), [status]);
  const statusWord = status ? `${STATUS_OPTS.find((s) => s.value === status)?.label.toLowerCase() ?? status} ` : '';
  return (
    <Stack gap="md">
      <PageHeader
        title="Time requests"
        subtitle="Every attendance correction and overtime request across the company. Decisions are made from the Approvals inbox so each one is signed."
        actions={
          <>
            <Select
              value={status}
              onChange={setStatus}
              data={STATUS_OPTS}
              clearable
              placeholder="Any status"
              w={160}
              aria-label="Filter by status"
            />
            <Button variant="default" onClick={() => nav('/approvals')}>
              Open approvals
            </Button>
          </>
        }
      />
      <Tabs defaultValue="reg">
        <Tabs.List>
          <Tabs.Tab value="reg">
            Attendance corrections{' '}
            <Text span c="dimmed" size="sm" className="num">
              {regs.data?.requests.length ?? 0}
            </Text>
          </Tabs.Tab>
          <Tabs.Tab value="ot">
            Overtime{' '}
            <Text span c="dimmed" size="sm" className="num">
              {ots.data?.requests.length ?? 0}
            </Text>
          </Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="reg" pt="md">
          <DataTable
            rows={regs.data?.requests ?? []}
            rowKey={(r) => r.id}
            loading={regs.loading}
            error={regs.error}
            emptyTitle={`No ${statusWord}attendance corrections`}
            emptyHint="Try another status filter."
            columns={[
              { key: 'emp', header: 'Employee', render: nameCell },
              { key: 'date', header: 'Date', render: (r) => fmtDateShort(r.local_date) },
              { key: 'kind', header: 'Correction', render: kindLabel },
              {
                key: 'reason',
                header: 'Reason',
                render: (r) => (
                  <Text size="sm" c="dimmed" lineClamp={2} maw={320}>
                    {r.reason}
                  </Text>
                ),
              },
              { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
            ]}
          />
        </Tabs.Panel>
        <Tabs.Panel value="ot" pt="md">
          <DataTable
            rows={ots.data?.requests ?? []}
            rowKey={(r) => r.id}
            loading={ots.loading}
            error={ots.error}
            emptyTitle={`No ${statusWord}overtime requests`}
            emptyHint="Try another status filter."
            columns={[
              { key: 'emp', header: 'Employee', render: nameCell },
              { key: 'date', header: 'Date', render: (r) => fmtDateShort(r.local_date) },
              {
                key: 'req',
                header: 'Requested',
                align: 'right',
                render: (r) => <span className="num">{minutesToHm(r.requested_min)}</span>,
              },
              {
                key: 'apr',
                header: 'Approved',
                align: 'right',
                render: (r) => <span className="num">{r.approved_min === null ? '—' : minutesToHm(r.approved_min)}</span>,
              },
              { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
            ]}
          />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
