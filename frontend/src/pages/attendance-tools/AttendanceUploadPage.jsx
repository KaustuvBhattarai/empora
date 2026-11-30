import { Alert, Badge, Button, FileButton, Group, Paper, Stack, Tabs, Text, TextInput } from '@mantine/core';
import { IconDownload, IconFileUpload, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { attendanceTools } from '../../api/attendanceTools';
import { download } from '../../api/client';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { fmtDateShort, relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { HistoryImportPanel } from './HistoryImportPanel';
import { ManualMonthPanel } from './ManualMonthPanel';

/**
 * HR: Upload attendance. Punches: attendance from a spreadsheet (for example when a device was offline). Monthly days:
 * the month-level record of the people on manual attendance (AT-21). History: RigoHR's past attendance, one day code per
 * person per day, loaded as imported results.
 */
export default function AttendanceUploadPage() {
  const [f, setF] = useUrlFilters({ tab: 'punches' });
  return (
    <Stack gap="lg">
      <Tabs value={f.tab} onChange={(v) => v && setF({ tab: v })}>
        <Tabs.List>
          <Tabs.Tab value="punches">Punches</Tabs.Tab>
          <Tabs.Tab value="monthly">Monthly days</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
        </Tabs.List>
      </Tabs>
      {f.tab === 'monthly' ? <ManualMonthPanel /> : f.tab === 'history' ? <HistoryImportPanel /> : <PunchUpload />}
    </Stack>
  );
}

/**
 * Punches from a spreadsheet. Every row is checked first; nothing is saved until all rows are clean. Re-uploading the
 * same rows adds nothing.
 */
function PunchUpload() {
  const [file, setFile] = useState(null);
  const [check, setCheck] = useState(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  // Which preview rows to show (the numbers on the strip set it). Kept on the page, not in the URL: it belongs to the
  // file just checked, which a link cannot carry.
  const [show, setShow] = useState('');
  const history = useQuery(() => attendanceTools.uploads(), []);
  // Hand-entered attendance past the daily limits, waiting for a second HR user (SEC-C-03).
  const waiting = useQuery(() => attendanceTools.changeRequests('pending'), []);
  const [withdraw, setWithdraw] = useState(null);
  const limits = waiting.data?.limits;

  const pick = async (f) => {
    if (!f) return;
    if (f.size > 900_000) {
      toast.err(new Error('The file is too large. Upload at most 2,000 rows at a time.'));
      return;
    }
    const csv = await f.text();
    setFile({ name: f.name, csv });
    setCheck(null);
    setShow('');
    setBusy(true);
    try {
      setCheck(await attendanceTools.checkUpload(csv));
    } catch (e) {
      toast.err(e, 'Could not read the file');
    } finally {
      setBusy(false);
    }
  };
  const importNow = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await attendanceTools.importUpload(file.csv, reason.trim(), file.name);
      if (r.pending) toast.info(r.message, 'Waiting for a second approval');
      else
        toast.ok(
          `${r.punches} punch(es) added for ${r.days} day(s)${r.duplicates ? `; ${r.duplicates} were already there` : ''}.`,
          'Attendance uploaded',
        );
      setFile(null);
      setCheck(null);
      setReason('');
      await Promise.all([history.reload(), waiting.reload()]);
    } catch (e) {
      toast.err(e, 'Not uploaded');
    } finally {
      setBusy(false);
    }
  };

  const rows = check?.rows ?? [];
  const shown = show === 'ok' ? rows.filter((r) => !r.errors.length) : show === 'bad' ? rows.filter((r) => r.errors.length > 0) : rows;
  const pickRows = (key) => ({ onClick: () => setShow(show === key ? '' : key), active: show === key });
  return (
    <Stack gap="xl">
      <Paper withBorder radius="lg" p="lg">
        <SectionTitle
          hint="One row per person per day: emp_code, date_bs (YYYY-MM-DD in Bikram Sambat), in_time and out_time (24-hour HH:MM) and a note. An out time earlier than the in time is read as the next morning."
          actions={
            <Button
              size="xs"
              variant="default"
              leftSection={<IconDownload size={14} stroke={1.6} />}
              onClick={() => download('/attendance-tools/upload/template', 'attendance-upload-template.csv').catch((e) => toast.err(e))}
            >
              Template
            </Button>
          }
        >
          Upload attendance
        </SectionTitle>
        <Group gap="sm">
          <FileButton accept=".csv,text/csv" onChange={(f) => void pick(f)}>
            {(props) => (
              <Button
                {...props}
                leftSection={<IconFileUpload size={16} stroke={1.6} />}
                loading={busy && !check}
                variant={file ? 'default' : 'filled'}
              >
                {file ? 'Choose another file' : 'Choose CSV file'}
              </Button>
            )}
          </FileButton>
          {file ? (
            <Text size="sm" c="dimmed">
              {file.name}
            </Text>
          ) : null}
        </Group>
      </Paper>

      {check ? (
        <Stack gap="md">
          {check.errors.length ? (
            <Alert color="red" variant="light" title="The file cannot be read">
              {check.errors.join(' ')}
            </Alert>
          ) : null}
          {rows.length ? (
            <>
              <StatStrip
                stats={[
                  {
                    key: 'rows',
                    label: 'Rows',
                    value: rows.length,
                    help: 'Rows read from the file. Shows every row.',
                    onClick: () => setShow(''),
                  },
                  { key: 'ok', label: 'Ready', value: check.valid, help: 'Rows that passed every check.', ...pickRows('ok') },
                  {
                    key: 'bad',
                    label: 'With errors',
                    value: check.invalid,
                    help: 'Rows that must be fixed in the file before anything can be saved.',
                    ...pickRows('bad'),
                    ...(check.invalid ? { tone: 'bad' } : {}),
                  },
                ]}
              />
              {check.invalid ? (
                <Alert color="orange" variant="light">
                  Fix the rows marked in red in your file and choose it again. Nothing has been saved yet.
                </Alert>
              ) : (
                <Paper withBorder radius="lg" p="md">
                  <Group align="flex-end" gap="sm">
                    <TextInput
                      label="Reason"
                      description="Saved with every punch for the audit trail"
                      placeholder="For example: front door device offline"
                      value={reason}
                      onChange={(e) => setReason(e.currentTarget.value)}
                      style={{ flex: 1, minWidth: 240 }}
                    />
                    <Button
                      leftSection={<IconUpload size={16} stroke={1.6} />}
                      disabled={reason.trim().length < 5}
                      loading={busy}
                      onClick={importNow}
                    >
                      Add {check.valid} row(s)
                    </Button>
                  </Group>
                </Paper>
              )}
              <DataTable
                rows={shown}
                rowKey={(r) => String(r.line)}
                highlight={(r) => r.errors.length > 0}
                maxHeight={480}
                columns={[
                  {
                    key: 'line',
                    header: 'Row',
                    width: 60,
                    render: (r) => (
                      <Text size="sm" c="dimmed" className="num">
                        {r.line}
                      </Text>
                    ),
                  },
                  {
                    key: 'emp',
                    header: 'Employee',
                    render: (r) => (
                      <div>
                        <Text size="sm" fw={500}>
                          {r.name ?? r.empCode}
                        </Text>
                        {r.name ? (
                          <Text size="xs" c="dimmed">
                            {r.empCode}
                          </Text>
                        ) : null}
                      </div>
                    ),
                  },
                  {
                    key: 'date',
                    header: 'Date',
                    render: (r) =>
                      r.date ? (
                        fmtDateShort(r.date)
                      ) : (
                        <Text size="sm" c="dimmed">
                          {r.dateBs ?? '—'}
                        </Text>
                      ),
                  },
                  { key: 'in', header: 'In', render: (r) => <span className="num">{r.inTime ?? '—'}</span> },
                  {
                    key: 'out',
                    header: 'Out',
                    render: (r) => (
                      <Group gap={4}>
                        <span className="num">{r.outTime ?? '—'}</span>
                        {r.overnight ? (
                          <Badge size="xs" variant="light">
                            next day
                          </Badge>
                        ) : null}
                      </Group>
                    ),
                  },
                  {
                    key: 'note',
                    header: 'Note',
                    render: (r) => (
                      <Text size="sm" c="dimmed" lineClamp={1}>
                        {r.note ?? ''}
                      </Text>
                    ),
                  },
                  {
                    key: 'err',
                    header: 'Check',
                    render: (r) =>
                      r.errors.length ? (
                        <Text size="sm" c="red">
                          {r.errors.join(' ')}
                        </Text>
                      ) : (
                        <Badge color="teal" variant="light" size="sm">
                          OK
                        </Badge>
                      ),
                  },
                ]}
              />
            </>
          ) : null}
        </Stack>
      ) : null}

      {(waiting.data?.requests ?? []).length ? (
        <Stack gap="sm">
          <SectionTitle hint="Attendance entered by hand beyond the daily limits. A different HR user approves it in Approvals; nothing changes until then.">
            Waiting for a second approval
          </SectionTitle>
          <DataTable
            rows={waiting.data.requests}
            rowKey={(r) => r.id}
            columns={[
              { key: 'when', header: 'When', render: (r) => relativeTime(r.created_at) },
              {
                key: 'what',
                header: 'Change',
                render: (r) =>
                  r.kind === 'upload'
                    ? `Upload${r.filename ? ` ${r.filename}` : ''}: ${r.rows} rows, ${r.employees} people, ${r.days} dates`
                    : `Manual ${r.punch?.direction === 'in' ? 'clock-in' : 'clock-out'} at ${r.punch?.time} on ${fmtDateShort(r.punch?.localDate)}`,
              },
              {
                key: 'reason',
                header: 'Reason',
                render: (r) => (
                  <Text size="sm" lineClamp={1}>
                    {r.reason}
                  </Text>
                ),
              },
              { key: 'by', header: 'Entered by', render: (r) => r.requested_by_name ?? '—' },
              {
                key: 'act',
                header: '',
                align: 'right',
                render: (r) =>
                  r.mine ? (
                    <Button size="xs" variant="subtle" color="red" onClick={() => setWithdraw(r)}>
                      Withdraw
                    </Button>
                  ) : (
                    <Button size="xs" variant="light" component={Link} to="/approvals">
                      Review
                    </Button>
                  ),
              },
            ]}
          />
        </Stack>
      ) : null}
      {limits?.enabled ? (
        <Text size="xs" c="dimmed">
          What one person enters by hand in a day (uploads and manual punches together) applies at once up to {limits.rows} rows,{' '}
          {limits.employees} people and {limits.days} dates; anything beyond waits for a second HR user. An administrator sets these limits
          under Attendance rules.
        </Text>
      ) : null}
      <ConfirmDialog
        opened={!!withdraw}
        title="Withdraw this change?"
        message="It will not be applied, and it leaves the approvers' inbox."
        confirmLabel="Withdraw"
        onClose={() => setWithdraw(null)}
        onConfirm={async () => {
          try {
            await attendanceTools.cancelChangeRequest(withdraw.id);
            toast.ok('Change withdrawn.');
            setWithdraw(null);
            await waiting.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />

      <Stack gap="sm">
        <SectionTitle>Earlier uploads</SectionTitle>
        <DataTable
          rows={history.data?.uploads ?? []}
          rowKey={(u) => u.id}
          loading={history.loading}
          error={history.error}
          emptyTitle="No uploads yet"
          emptyHint="Uploads you make appear here with who made them and why."
          columns={[
            { key: 'when', header: 'When', render: (u) => relativeTime(u.created_at) },
            { key: 'file', header: 'File', render: (u) => u.filename ?? '—' },
            {
              key: 'reason',
              header: 'Reason',
              render: (u) => (
                <Text size="sm" lineClamp={1}>
                  {u.reason}
                </Text>
              ),
            },
            { key: 'rows', header: 'Rows', align: 'right', render: (u) => <span className="num">{u.rows_total}</span> },
            { key: 'punches', header: 'Punches added', align: 'right', render: (u) => <span className="num">{u.punches}</span> },
            { key: 'by', header: 'By', render: (u) => u.uploaded_by_name ?? '—' },
          ]}
        />
      </Stack>
    </Stack>
  );
}
