import { Alert, Button, FileButton, Group, NumberInput, Paper, Stack, Text, TextInput } from '@mantine/core';
import { IconDownload, IconFileUpload, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { fmtDateShort, relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { historyOptions, historyRows } from '../../lib/historyImport';

const FILE_MAX = 3_000_000;

/**
 * Upload attendance › History: RigoHR's past attendance, one day code per person per day (P, WH, NH, AL, SL, UPL, ABS,
 * halves such as AL/2, hours such as AL(0.183)), loaded as the imported result of those dates. Nothing is calculated
 * from it: no penalty, deduction, leave posting, approval or notice. Future dates and dates of a locked or calculated
 * payroll period are refused; importing a day again replaces that day's imported result.
 */
export function HistoryImportPanel() {
  const [file, setFile] = useState(null);
  const [check, setCheck] = useState(null);
  const [reason, setReason] = useState('');
  const [bsYear, setBsYear] = useState('');
  const [bsMonth, setBsMonth] = useState('');
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState('');
  const batches = useQuery(() => attendanceTools.historyBatches(), []);

  const run = async (csv, opts) => {
    setBusy(true);
    try {
      setCheck(await attendanceTools.checkHistory(csv, opts));
    } catch (e) {
      toast.err(e, 'Could not read the file');
    } finally {
      setBusy(false);
    }
  };
  const pick = async (f) => {
    if (!f) return;
    if (f.size > FILE_MAX) {
      toast.err(new Error('The file is too large. Upload one or two months at a time.'));
      return;
    }
    const csv = await f.text();
    setFile({ name: f.name, csv });
    setShow('');
    await run(csv, { ...historyOptions(bsYear, bsMonth), filename: f.name });
  };
  const importNow = async () => {
    setBusy(true);
    try {
      const r = await attendanceTools.importHistory(file.csv, reason.trim(), { ...historyOptions(bsYear, bsMonth), filename: file.name });
      toast.ok(
        `${r.days} day(s) of ${r.people} people saved${r.replaced ? `; ${r.replaced} replaced the earlier imported result` : ''}.`,
        'Attendance history imported',
      );
      setFile(null);
      setCheck(null);
      setReason('');
      await batches.reload();
    } catch (e) {
      toast.err(e, 'Not imported');
    } finally {
      setBusy(false);
    }
  };

  const rows = check?.rows ?? [];
  const shown = historyRows(rows, show);
  const pickRows = (key) => ({ onClick: () => setShow(show === key ? '' : key), active: show === key });
  return (
    <Stack gap="xl">
      <Paper withBorder radius="lg" p="lg">
        <SectionTitle
          hint="One row per person. The first column is EID, then one column per day headed by its date (BS or AD, YYYY-MM-DD), then the month totals P, Leave, ABS, UPL and DED if you have them. Or use EID, Date, Code with one row per day."
          actions={
            <Button
              size="xs"
              variant="default"
              leftSection={<IconDownload size={14} stroke={1.6} />}
              onClick={() => attendanceTools.historyTemplate().catch((e) => toast.err(e))}
            >
              Template
            </Button>
          }
        >
          Import attendance history
        </SectionTitle>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Day codes: P present, WH weekly off, NH holiday, AL / SL / other leave codes, UPL unpaid leave, ABS absent, TRV travel. A half
            is written AL/2, an hourly leave AL(0.183). This records the past as it was in RigoHR: no penalty, deduction, leave balance
            change, approval or notice follows.
          </Text>
          <Group gap="sm" align="flex-end">
            <NumberInput
              label="BS year"
              description="Only if the headers are 07/01 or day numbers"
              placeholder="2083"
              min={2000}
              max={2200}
              hideControls
              value={bsYear}
              onChange={setBsYear}
              w={190}
            />
            <NumberInput
              label="BS month"
              description="Only for day numbers 1 to 32"
              placeholder="7"
              min={1}
              max={12}
              hideControls
              value={bsMonth}
              onChange={setBsMonth}
              w={190}
            />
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
        </Stack>
      </Paper>

      {check ? (
        <Stack gap="md">
          {check.errors?.length ? (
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
                    label: 'People',
                    value: rows.length,
                    help: 'Rows read from the file. Shows every row.',
                    onClick: () => setShow(''),
                  },
                  { key: 'days', label: 'Days', value: check.days, help: 'Days with a code, across the rows that are ready.' },
                  { key: 'replaces', label: 'Replacing', value: check.replaces, help: 'Days already imported before; they are replaced.' },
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
              {check.warnings?.length ? (
                <Alert color="yellow" variant="light" title="Worth a look (these do not stop the import)">
                  {check.warnings.slice(0, 8).map((w) => (
                    <Text key={w} size="sm">
                      {w}
                    </Text>
                  ))}
                  {check.warnings.length > 8 ? <Text size="sm">and {check.warnings.length - 8} more.</Text> : null}
                </Alert>
              ) : null}
              {check.invalid ? (
                <Alert color="orange" variant="light">
                  Fix the rows with errors in your file and choose it again. Nothing has been saved yet.
                </Alert>
              ) : (
                <Paper withBorder radius="lg" p="md">
                  <Group align="flex-end" gap="sm">
                    <TextInput
                      label="Reason"
                      description="Saved with the import for the audit trail"
                      placeholder="For example: Rigo attendance, Kartik 2083"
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
                      Import {check.days} day(s)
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
                  { key: 'line', header: 'Row', width: 60, render: (r) => <span className="num">{r.line}</span> },
                  {
                    key: 'emp',
                    header: 'Employee',
                    minWidth: 180,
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
                    key: 'range',
                    header: 'Dates',
                    nowrap: true,
                    render: (r) => (r.from ? `${fmtDateShort(r.from)} to ${fmtDateShort(r.to)}` : '—'),
                  },
                  { key: 'days', header: 'Days', align: 'right', render: (r) => <span className="num">{r.days}</span> },
                  { key: 'present', header: 'P', align: 'right', render: (r) => <span className="num">{r.totals.present}</span> },
                  { key: 'leave', header: 'Leave', align: 'right', render: (r) => <span className="num">{r.totals.leave}</span> },
                  { key: 'absent', header: 'ABS', align: 'right', render: (r) => <span className="num">{r.totals.absent}</span> },
                  { key: 'upl', header: 'UPL', align: 'right', render: (r) => <span className="num">{r.totals.upl}</span> },
                  {
                    key: 'check',
                    header: 'Check',
                    minWidth: 220,
                    render: (r) =>
                      r.errors.length ? (
                        <Text size="sm" c="red">
                          {r.errors.join('; ')}
                        </Text>
                      ) : (
                        <Text size="sm" c="dimmed">
                          {r.replaces ? `Ready, replaces ${r.replaces} day(s)` : 'Ready'}
                        </Text>
                      ),
                  },
                ]}
              />
            </>
          ) : null}
        </Stack>
      ) : null}

      <Stack gap="sm">
        <SectionTitle>Earlier imports</SectionTitle>
        <DataTable
          rows={batches.data?.batches ?? []}
          rowKey={(b) => b.id}
          loading={batches.loading}
          error={batches.error}
          emptyTitle="No history imported yet"
          emptyHint="Each file you import appears here with who loaded it and why."
          columns={[
            { key: 'when', header: 'When', render: (b) => relativeTime(b.createdAt) },
            { key: 'file', header: 'File', render: (b) => b.filename ?? '—' },
            { key: 'range', header: 'Dates', nowrap: true, render: (b) => `${fmtDateShort(b.from)} to ${fmtDateShort(b.to)}` },
            { key: 'people', header: 'People', align: 'right', render: (b) => <span className="num">{b.people}</span> },
            { key: 'days', header: 'Days', align: 'right', render: (b) => <span className="num">{b.days}</span> },
            { key: 'replaced', header: 'Replaced', align: 'right', render: (b) => <span className="num">{b.replaced}</span> },
            {
              key: 'reason',
              header: 'Reason',
              render: (b) => (
                <Text size="sm" lineClamp={1}>
                  {b.reason}
                </Text>
              ),
            },
            { key: 'by', header: 'By', render: (b) => b.by ?? '—' },
          ]}
        />
      </Stack>
    </Stack>
  );
}
