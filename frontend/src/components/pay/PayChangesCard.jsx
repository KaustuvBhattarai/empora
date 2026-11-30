import { Anchor, Card, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { fmtAd } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { DataTable } from '../DataTable';
import { StatusPill } from '../StatusBadge';
import { changeLink, changeText, changeTone } from './payChanges';

/**
 * Pay changes of the run's period (Rigo's "Pay Change" step): salaries reviewed, new joins and separations, Approved
 * and Pending. Pending ones stop the calculation until they are decided (or HR overrides the pre-flight with a reason).
 */
export function PayChangesCard({ runId, refreshKey }) {
  const nav = useNavigate();
  const q = useQuery(() => payApi.payEvents(runId), [runId, refreshKey]);
  const [tab, setTab] = useState('approved');
  const approved = q.data?.approved ?? [];
  const pending = q.data?.pending ?? [];
  const rows = tab === 'pending' ? pending : approved;
  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Stack gap={2}>
            <Text fw={600}>Pay changes</Text>
            <Text size="sm" c="dimmed">
              Salary reviews, new joins and separations in this period. Pending ones must be decided before calculating.
            </Text>
          </Stack>
          <SegmentedControl
            value={tab}
            onChange={setTab}
            data={[
              { value: 'approved', label: `Approved (${approved.length})` },
              { value: 'pending', label: `Pending (${pending.length})` },
            ]}
          />
        </Group>
        <DataTable
          rows={rows}
          rowKey={(r) => `${r.employeeId}-${r.event}-${r.effectiveDate ?? ''}-${r.requestId ?? r.exitId ?? ''}`}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle={tab === 'pending' ? 'Nothing waiting' : 'No pay changes this period'}
          columns={[
            {
              key: 'employee',
              header: 'Employee',
              render: (r) => (
                <Stack gap={0}>
                  <Text size="sm">{r.name}</Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </Stack>
              ),
            },
            { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—' },
            { key: 'department', header: 'Department', render: (r) => r.department ?? '—' },
            { key: 'event', header: 'Event', render: (r) => r.event },
            { key: 'effective', header: 'Effective', render: (r) => fmtAd(r.effectiveDate) },
            {
              key: 'change',
              header: 'Change',
              render: (r) => (
                <Text size="sm" c={r.changes?.length ? undefined : 'dimmed'}>
                  {changeText(r.changes) || '—'}
                </Text>
              ),
            },
            {
              key: 'status',
              header: 'Status',
              render: (r) =>
                changeLink(r) ? (
                  <Anchor size="sm" onClick={() => nav(changeLink(r))}>
                    <StatusPill tone={changeTone(r.status)}>{r.status === 'pending' ? 'Pending' : 'Approved'}</StatusPill>
                  </Anchor>
                ) : (
                  <StatusPill tone={changeTone(r.status)}>{r.status === 'pending' ? 'Pending' : 'Approved'}</StatusPill>
                ),
            },
          ]}
        />
      </Stack>
    </Card>
  );
}
