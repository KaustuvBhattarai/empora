import { Accordion, Alert, Button, FileButton, Group, NumberInput, Paper, Select, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconDownload, IconLock, IconPlus, IconUpload } from '@tabler/icons-react';
import { adToBs } from '@/lib/bs-calendar';
import { useEffect, useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import { SectionTitle } from '../../components/PageHeader';
import { manualPayDays, MANUAL_DAY_FIELDS } from '../../lib/manualMonth';
import { todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const blank = () => ({ deductedDays: 0, presentDays: 0, paidLeaveDays: 0, unpaidLeaveDays: 0, absentDays: 0, otHours: {} });

/** Add Time Record: one person's month (Rigo's modal), Deducted days first, the optional records folded away. */
function RecordDrawer({ open, period, rows, otTypes, onClose, onSaved }) {
  const [employeeId, setEmployeeId] = useState(null);
  const [v, setV] = useState(blank());
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    setEmployeeId(open.employeeId ?? null);
    setV(open.record ? { ...blank(), ...open.record, otHours: open.record.otHours ?? {} } : blank());
  }, [open]);
  const monthDays = period?.monthDays ?? 30;
  const pay = manualPayDays(monthDays, v.deductedDays);
  const save = async () => {
    setBusy(true);
    try {
      await attendanceTools.saveManualMonth({
        employeeId,
        bsYear: period.bsYear,
        bsMonth: period.bsMonth,
        ...Object.fromEntries(MANUAL_DAY_FIELDS.map((f) => [f.key, Number(v[f.key]) || 0])),
        otHours: Object.fromEntries(Object.entries(v.otHours).filter(([, h]) => Number(h) > 0)),
      });
      toast.ok('Attendance record saved.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={!!open} onClose={onClose} size="md" title={period ? `Attendance records for ${period.name}` : ''}>
      <Stack gap="md">
        <Select
          label="Select employee"
          required
          searchable
          disabled={!!open?.employeeId}
          data={rows.map((r) => ({ value: r.employeeId, label: `${r.name} (${r.empCode})` }))}
          value={employeeId}
          onChange={setEmployeeId}
          nothingFoundMessage="Only employees with ATT Mode Manual are listed"
        />
        <Group justify="space-between" align="baseline">
          <Text fw={600} size="sm">
            Essential records
          </Text>
          <Text size="sm" c="dimmed">
            Month days {monthDays}
          </Text>
        </Group>
        <SimpleGrid cols={2}>
          <NumberInput
            label="Deducted days"
            required
            min={0}
            max={monthDays}
            decimalScale={2}
            step={0.5}
            value={v.deductedDays}
            onChange={(x) => setV({ ...v, deductedDays: x })}
          />
          <NumberInput label="Pay days" value={pay} readOnly variant="filled" />
        </SimpleGrid>
        {otTypes.length ? (
          <SimpleGrid cols={2}>
            {otTypes.map((t) => (
              <NumberInput
                key={t.id}
                label={`${t.name} (hours)`}
                min={0}
                decimalScale={2}
                value={v.otHours[t.id] ?? 0}
                onChange={(x) => setV({ ...v, otHours: { ...v.otHours, [t.id]: x } })}
              />
            ))}
          </SimpleGrid>
        ) : null}
        <Accordion variant="contained">
          <Accordion.Item value="optional">
            <Accordion.Control>Optional records</Accordion.Control>
            <Accordion.Panel>
              <SimpleGrid cols={2}>
                {MANUAL_DAY_FIELDS.filter((f) => !f.required).map((f) => (
                  <NumberInput
                    key={f.key}
                    label={f.label}
                    min={0}
                    max={32}
                    decimalScale={2}
                    step={0.5}
                    value={v[f.key]}
                    onChange={(x) => setV({ ...v, [f.key]: x })}
                  />
                ))}
              </SimpleGrid>
            </Accordion.Panel>
          </Accordion.Item>
        </Accordion>
        <Alert variant="light" color="gray">
          Pay days will be saved as {pay} of {monthDays} month days. Data validation is not checked for optional records.
        </Alert>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabled={!employeeId || v.deductedDays === '' || Number(v.deductedDays) > monthDays}
            onClick={() => void save()}
          >
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * Upload attendance › Monthly days (Rigo's Manual Attendance Record, AT-21): month-level days for the people whose ATT
 * Mode is Manual. The pay run counts their Deducted days as the month's loss of pay, whatever the punches say.
 */
export function ManualMonthPanel({ otTypes = [] }) {
  const now = adToBs(todayNpt());
  const [month, setMonth] = useState({ year: now.year, month: now.month });
  const q = useQuery(() => attendanceTools.manualMonth({ bsYear: month.year, bsMonth: month.month }), [month.year, month.month]);
  const [open, setOpen] = useState(null);
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState(false);
  const period = q.data?.period;
  const rows = q.data?.rows ?? [];
  const locked = !!period?.locked;

  const pick = async (f) => {
    if (!f) return;
    const csv = await f.text();
    setBusy(true);
    try {
      const r = await attendanceTools.checkManualMonth(month.year, month.month, csv, f.name);
      setCheck({ ...r, csv, filename: f.name });
    } catch (e) {
      toast.err(e, 'Could not read the file');
    } finally {
      setBusy(false);
    }
  };
  const importNow = async () => {
    setBusy(true);
    try {
      const r = await attendanceTools.importManualMonth(month.year, month.month, check.csv, check.filename);
      toast.ok(`${r.saved} attendance record(s) saved for ${r.period.name}.`);
      setCheck(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not uploaded');
    } finally {
      setBusy(false);
    }
  };

  const day = (key) => (r) => <span className="num">{r.record ? (r.record[key] ?? 0) : '—'}</span>;
  return (
    <Stack gap="md">
      <SectionTitle
        hint="Month-level days for employees whose ATT Mode is Manual in their attendance rules. Payroll deducts their Deducted days instead of reading punches."
        actions={
          <Group gap="xs" align="flex-end">
            <BsMonthPicker value={month} onChange={setMonth} />
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => attendanceTools.manualMonthTemplate().catch((e) => toast.err(e))}
            >
              Template
            </Button>
            <FileButton onChange={(f) => void pick(f)} accept=".csv,text/csv">
              {(props) => (
                <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} disabled={locked} loading={busy} {...props}>
                  Upload
                </Button>
              )}
            </FileButton>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} disabled={locked || !rows.length} onClick={() => setOpen({})}>
              Add Time Record
            </Button>
          </Group>
        }
      >
        Monthly days{period ? `, ${period.name}` : ''}
      </SectionTitle>
      {locked ? (
        <Alert variant="light" color="gray" icon={<IconLock size={16} stroke={1.6} />}>
          This month&apos;s payroll is locked; its records can no longer change.
        </Alert>
      ) : null}
      {check ? (
        <Paper withBorder p="md">
          <Stack gap="sm">
            <Text size="sm">
              {check.filename}: {check.valid} row(s) ready{check.invalid ? `, ${check.invalid} with problems` : ''}.
            </Text>
            {check.errors?.length ? <Alert color="red">{check.errors[0]}</Alert> : null}
            {check.rows
              .filter((r) => r.errors.length)
              .slice(0, 20)
              .map((r) => (
                <Text key={r.line} size="sm" c="red">
                  Line {r.line} {r.empCode}: {r.errors.join('; ')}
                </Text>
              ))}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setCheck(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!!check.invalid || !check.valid} onClick={() => void importNow()}>
                Save {check.valid} record(s)
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={locked ? undefined : (r) => setOpen(r)}
        rowLabel={(r) => `Attendance record of ${r.name}`}
        emptyTitle="Nobody on manual attendance"
        emptyHint="Set ATT Mode to Manual in Attendance rules for the people whose attendance is entered by month."
        columns={[
          {
            key: 'name',
            header: 'Name',
            sticky: true,
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
            sortValue: (r) => r.name,
          },
          { key: 'monthDays', header: 'Month days', align: 'right', render: (r) => <span className="num">{r.monthDays}</span> },
          { key: 'payDays', header: 'Pay days', align: 'right', render: day('payDays') },
          { key: 'present', header: 'Present days', align: 'right', render: day('presentDays') },
          { key: 'paidLeave', header: 'Paid Leave', align: 'right', render: day('paidLeaveDays') },
          { key: 'absent', header: 'Absent', align: 'right', render: day('absentDays') },
          { key: 'unpaid', header: 'Unpaid Leave', align: 'right', render: day('unpaidLeaveDays') },
          { key: 'deducted', header: 'Deducted days', align: 'right', render: day('deductedDays') },
        ]}
      />
      <RecordDrawer
        open={open}
        period={period}
        rows={rows}
        otTypes={otTypes}
        onClose={() => setOpen(null)}
        onSaved={() => void q.reload()}
      />
    </Stack>
  );
}
