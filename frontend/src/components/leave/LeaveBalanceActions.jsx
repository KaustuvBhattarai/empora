import { Anchor, Button, Group, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi } from '../../api';
import { DataTable } from '../DataTable';
import { fmtAd } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';

const REASON = {
  allocation: 'Allocation',
  accrual: 'Accrual',
  usage: 'Leave taken',
  cancellation: 'Cancelled leave',
  carry_forward: 'Carry forward',
  expiry: 'Lapsed',
  encashment: 'Encashed',
  adjustment: 'Adjustment',
  comp_off: 'Comp off',
};

/**
 * Rigo's Profile › Leave › Add Leave Balance and its history (CH-23): per leave type, Adjust opens Leave › Balances with
 * the person and type filled in, and History lists every ledger row with its date, days, note and who posted it.
 */
export function LeaveBalanceActions({ employeeId, balance, canAdjust }) {
  const [open, setOpen] = useState(false);
  return (
    <Group gap={6} justify="flex-end" wrap="nowrap">
      {canAdjust ? (
        <Button size="xs" variant="subtle" component={Link} to={`/leave/balances?employee=${employeeId}&type=${balance.leaveTypeId}`}>
          Adjust
        </Button>
      ) : null}
      <Button size="xs" variant="subtle" color="gray" onClick={() => setOpen(true)}>
        History
      </Button>
      {open ? <LeaveHistoryDrawer employeeId={employeeId} balance={balance} onClose={() => setOpen(false)} /> : null}
    </Group>
  );
}

function LeaveHistoryDrawer({ employeeId, balance, onClose }) {
  const q = useQuery(() => leaveApi.ledger(employeeId, balance.leaveTypeId), [employeeId, balance.leaveTypeId]);
  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={`${balance.nameEn}: history`}>
      <DataTable
        rows={q.data?.ledger ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No entries yet"
        columns={[
          { key: 'date', header: 'Date', render: (r) => fmtAd(r.effective_date) },
          {
            key: 'days',
            header: 'Days',
            align: 'right',
            render: (r) => <span className="num">{Number(r.delta_days) > 0 ? `+${Number(r.delta_days)}` : Number(r.delta_days)}</span>,
          },
          {
            key: 'what',
            header: 'Entry',
            render: (r) => (
              <>
                <Text size="sm">
                  {r.ref_type === 'hr_adjustment' ? `${REASON[r.reason] ?? r.reason} by HR` : (REASON[r.reason] ?? r.reason)}
                </Text>
                {r.note ? (
                  <Text size="xs" c="dimmed" lineClamp={2}>
                    {r.note}
                  </Text>
                ) : null}
              </>
            ),
          },
          { key: 'by', header: 'By', render: (r) => <Text size="sm">{r.posted_by_name ?? '—'}</Text> },
        ]}
      />
      <Text size="sm" mt="md">
        <Anchor component={Link} to="/reports?report=leave">
          Leave balance report
        </Anchor>
      </Text>
    </Drawer>
  );
}
