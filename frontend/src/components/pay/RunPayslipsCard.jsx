import { Button, Group, Paper, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconDownload, IconMail } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { compliance } from '../../api/compliance';
import { fmtAd, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { PayrollReportFilters } from '../../pages/payroll/compliance/PayrollReportFilters';
import { ConfirmDialog } from '../ConfirmDialog';
import { DataTable } from '../DataTable';
import { StatusPill } from '../StatusBadge';
import { MAIL_STATES, mailParams, mailStateText, mailStateTone, sendText } from './runPayslips';

const ICON = { size: 16, stroke: 1.6 };

/**
 * Rigo's Mail Payslips for a locked run (PP-16): filter by placement and Sent / Not sent / Failed, select, "E-mail
 * selected", "E-mail all" and "Download all". Nothing is e-mailed until HR confirms Send.
 */
export function RunPayslipsCard({ runId, locked, published }) {
  const [filters, setFilters] = useState({});
  const [state, setState] = useState('all');
  const [selected, setSelected] = useState(new Set());
  const [sending, setSending] = useState(null);
  const options = useQuery(() => compliance.filterOptions(), []);
  const params = mailParams(filters, state);
  const q = useQuery(
    () => (locked ? payApi.runPayslipsMail(runId, params) : Promise.resolve(null)),
    [runId, locked, JSON.stringify(params)],
  );
  const d = q.data;
  const rows = d?.rows ?? [];
  const send = async () => {
    const body = sending === 'all' ? { all: true } : { employeeIds: [...selected] };
    try {
      const r = await payApi.emailPayslips(runId, body);
      toast.ok(sendText(r));
      setSelected(new Set());
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not sent');
    }
  };
  const download = async () => {
    try {
      await payApi.runPayslipsFile(runId, mailParams(filters, 'all'));
    } catch (e) {
      toast.err(e);
    }
  };
  if (!locked) return null;
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="sm">
          <div>
            <Text fw={600} size="sm">
              E-mail and download payslips
            </Text>
            <Text size="sm" c="dimmed">
              {published
                ? 'Each e-mail links to the employee’s payslip. Nothing is sent until you press Send.'
                : 'Publish the payslips first: the e-mail links to the payslip.'}
            </Text>
          </div>
          <Group gap="xs">
            <Button variant="default" leftSection={<IconDownload {...ICON} />} onClick={download}>
              Download all
            </Button>
            <Button leftSection={<IconMail {...ICON} />} disabled={!published || !rows.length} onClick={() => setSending('all')}>
              E-mail all
            </Button>
          </Group>
        </Group>
        <PayrollReportFilters
          uses={['placement']}
          filters={filters}
          setFilters={(p) => setFilters((f) => ({ ...f, ...p }))}
          options={options.data}
        />
        <SegmentedControl
          w="fit-content"
          value={state}
          onChange={setState}
          data={MAIL_STATES.map((s) => ({ value: s, label: mailStateText(s, d?.counts) }))}
        />
        <DataTable
          rows={rows}
          rowKey={(r) => r.employeeId}
          loading={q.loading}
          selectable={published}
          selected={selected}
          onSelect={setSelected}
          bulkBar={
            <Button size="compact-sm" leftSection={<IconMail size={14} stroke={1.6} />} onClick={() => setSending('selected')}>
              E-mail selected
            </Button>
          }
          emptyTitle="No payslips here"
          emptyHint="Nothing matches these filters."
          columns={[
            {
              key: 'empCode',
              header: 'Employee',
              render: (r) => (
                <Stack gap={0}>
                  <Text size="sm" fw={500}>
                    {r.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </Stack>
              ),
            },
            { key: 'designation', header: 'Designation', render: (r) => r.designation ?? '—' },
            { key: 'net', header: 'Net pay', align: 'right', render: (r) => <span className="num">{fmtMoney(r.net)}</span> },
            {
              key: 'state',
              header: 'E-mail',
              render: (r) => (
                <Stack gap={0}>
                  <StatusPill tone={mailStateTone(r.state)}>{mailStateText(r.state)}</StatusPill>
                  <Text size="xs" c="dimmed">
                    {r.state === 'sent' ? fmtAd(r.emailedAt) : (r.reason ?? '')}
                  </Text>
                </Stack>
              ),
            },
          ]}
        />
      </Stack>
      <ConfirmDialog
        opened={!!sending}
        title={sending === 'all' ? `E-mail ${rows.length} payslips` : `E-mail ${selected.size} payslips`}
        message="Each employee with an e-mail address gets one message with a link to their payslip. Those without an address stay Not sent."
        confirmLabel="Send"
        color="blue"
        onConfirm={send}
        onClose={() => setSending(null)}
      />
    </Paper>
  );
}
