import { Alert, Button, Group, Modal, Select, Stack, Table, Text, Textarea, UnstyledButton } from '@mantine/core';
import { IconDownload, IconLockOpen } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { DayDrawer } from '../../components/attendance/DayDrawer';
import { ErrorState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { toneVar } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd } from '../../lib/format';
import { canReopen, cutoffNote, pickRun, statusOf, TOTAL_COLUMNS } from '../../lib/salaryAttendance';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const sticky = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)' };

function Dot({ tone, children }) {
  return (
    <Group gap={6} wrap="nowrap">
      <span aria-hidden style={{ width: 7, height: 7, borderRadius: 4, background: toneVar(tone), flex: 'none' }} />
      <Text size="sm">{children}</Text>
    </Group>
  );
}

/**
 * RigoHR's Salary Attendance (AT-4): a pay run's employees, one code per day, totals P, Leave, ABS, UPL and DED, the
 * days paid and the loss of pay, and Calculated, Locked or Re-opened. Days after the attendance cut-off are marked as
 * carried to the next run. URL: `run` (a pay run id; the newest regular run when none).
 */
export default function SalaryAttendancePage() {
  const [f, setF] = useUrlFilters({ run: '' });
  const runs = useQuery(() => payApi.runs(), []);
  const list = runs.data?.runs ?? [];
  const runId = pickRun(list, f.run);
  const run = list.find((r) => r.id === runId);
  const q = useQuery(() => payApi.attendanceGrid(runId), [runId], { enabled: !!runId });
  const [open, setOpen] = useState(null);
  const [reopen, setReopen] = useState(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const g = q.data;
  const cut = cutoffNote(g?.period);
  const submit = async () => {
    setBusy(true);
    try {
      await payApi.reopenAttendance(runId, reopen.employee_id, reason.trim());
      toast.ok(`${reopen.name_en}'s attendance is re-opened. Calculate the run again after the correction.`);
      setReopen(null);
      setReason('');
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not re-opened');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Salary attendance"
        subtitle="Each person's days as payroll pays them, with the loss of pay."
        actions={
          <Group gap="xs">
            {runId ? (
              <Button component={Link} to={`/payroll/runs/${runId}`} variant="default">
                Open pay run
              </Button>
            ) : null}
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              disabled={!runId}
              onClick={() => payApi.attendanceGridCsv(runId).catch((e) => toast.err(e, 'Download failed'))}
            >
              Download CSV
            </Button>
          </Group>
        }
      />
      <Select
        label="Pay run"
        data={list
          .filter((r) => r.status !== 'cancelled')
          .map((r) => ({ value: r.id, label: `${bsMonthLabel(r.bs_year, r.bs_month)} · ${r.run_type.replace('_', ' ')}` }))}
        value={runId}
        onChange={(v) => setF({ run: v || '' })}
        w={{ base: '100%', sm: 320 }}
        allowDeselect={false}
      />
      {cut ? (
        <Alert color="gray" title={`Checked for absence and unpaid leave until ${fmtAd(cut)}`}>
          Later days are paid as worked and marked as carried; the next regular run deducts any loss of pay on them.
        </Alert>
      ) : null}
      {runs.error || q.error ? (
        <ErrorState error={runs.error || q.error} onRetry={runs.error ? runs.reload : q.reload} />
      ) : !runId && !runs.loading ? (
        <Text c="dimmed">No regular pay run yet.</Text>
      ) : !g ? (
        <Text size="sm" c="dimmed">
          Loading…
        </Text>
      ) : (
        <Table.ScrollContainer minWidth={320 + g.days.length * 52 + TOTAL_COLUMNS.length * 70}>
          <Table withColumnBorders verticalSpacing={4} horizontalSpacing="xs" fz="xs" aria-label="Salary attendance">
            <Table.Thead>
              <Table.Tr>
                <Table.Th style={sticky}>Name</Table.Th>
                <Table.Th>Status</Table.Th>
                {g.days.map((d) => (
                  <Table.Th key={d} ta="center" className="num">
                    {d.slice(8)}
                  </Table.Th>
                ))}
                {TOTAL_COLUMNS.map(([k, h]) => (
                  <Table.Th key={k} ta="right">
                    {h}
                  </Table.Th>
                ))}
                <Table.Th aria-label="Actions" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {g.rows.map((r) => {
                const st = statusOf(r.status);
                return (
                  <Table.Tr key={r.employee_id}>
                    <Table.Td style={sticky}>
                      <Text size="sm" fw={500} lineClamp={1}>
                        {r.name_en}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {r.emp_code}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Dot tone={st.tone}>{st.word}</Dot>
                    </Table.Td>
                    {g.days.map((d) => {
                      const c = r.days[d] ?? {};
                      return (
                        <Table.Td
                          key={d}
                          ta="center"
                          p={0}
                          style={c.carried ? { background: 'var(--mantine-color-default-hover)' } : undefined}
                        >
                          <UnstyledButton
                            onClick={() => setOpen({ person: { id: r.employee_id, name: r.name_en, code: r.emp_code }, date: d })}
                            aria-label={`${r.name_en}, ${d}: ${c.code || 'not calculated'}${c.carried ? ', carried to the next run' : ''}`}
                            w="100%"
                            py={6}
                          >
                            <Text size="xs" className="num" c={c.carried ? 'dimmed' : undefined} style={{ whiteSpace: 'nowrap' }}>
                              {c.code || '·'}
                            </Text>
                          </UnstyledButton>
                        </Table.Td>
                      );
                    })}
                    {TOTAL_COLUMNS.map(([k]) => (
                      <Table.Td key={k} ta="right" className="num">
                        {r[k]}
                      </Table.Td>
                    ))}
                    <Table.Td>
                      {canReopen(run, r) ? (
                        <Button size="compact-xs" variant="subtle" leftSection={<IconLockOpen size={14} />} onClick={() => setReopen(r)}>
                          Re-open
                        </Button>
                      ) : null}
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Text size="xs" c="dimmed">
        P present · ABS absent · WH weekly off · NH holiday · TRV travel · UPL unpaid leave · a leave code for leave · X/2 half a day · DED
        late-arrival penalty days · shaded days are carried to the next run
      </Text>
      <Modal opened={!!reopen} onClose={() => setReopen(null)} title={reopen ? `Re-open ${reopen.name_en}'s attendance` : ''} centered>
        <Stack>
          <Text size="sm">
            Their days in this period are unlocked so an approved time request or a fix can change them. Lock attendance again and calculate
            the run before approving it.
          </Text>
          <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReopen(null)}>
              Cancel
            </Button>
            <Button onClick={submit} loading={busy} disabled={reason.trim().length < 3}>
              Re-open
            </Button>
          </Group>
        </Stack>
      </Modal>
      {open ? <DayDrawer opened onClose={() => setOpen(null)} person={open.person} date={open.date} /> : null}
    </Stack>
  );
}
