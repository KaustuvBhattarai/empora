import { Alert, Button, FileInput, Group, Modal, Select, Stack, Text, TextInput, Textarea } from '@mantine/core';
import { IconBuilding, IconCheck, IconDownload, IconFileUpload, IconLayoutGrid } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi, settings as settingsApi } from '../../api';
import { adToBs } from '../../lib/bs-calendar';
import { bsMonthLabel, fmtAd, todayNpt } from '../../lib/format';
import { changedClosings, fmtDays, importProblems, invalidClosings } from '../../lib/leaveBalances';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { BsMonthPicker } from '../BsDatePicker';
import { DataTable } from '../DataTable';

// The grid's figures, as RigoHR names them. EoM = BoY + Accrual − Taken + Adjusted − Lapsed − Encashed − CFwd.
const FIGURES = [
  ['boy', 'BoY'],
  ['accrual', 'Accrual'],
  ['taken', 'Taken'],
  ['adjusted', 'Adjusted'],
  ['lapsed', 'Lapsed'],
  ['encashed', 'Encashed'],
  ['carried', 'CFwd'],
  ['eom', 'EoM'],
];

function lastMonth() {
  const t = adToBs(todayNpt());
  return t.month === 1 ? { year: t.year - 1, month: 12 } : { year: t.year, month: t.month - 1 };
}

/**
 * Balances as of a month end (LV-6), as RigoHR's Leave Adjustment: one leave type and an ended BS month, every
 * employee's figures for the leave year to its last day, and a New EoM (closing balance) with a reason. The
 * difference is posted on the month's last day, so the next month opens with it. The same rule loads balances from
 * a file (the cut-over from Rigo), checked first.
 */
export function MonthEndBalances({ switcher }) {
  const [month, setMonth] = useState(lastMonth);
  const [typeId, setTypeId] = useState(null);
  const [branchId, setBranchId] = useState(null);
  const [orgUnitId, setOrgUnitId] = useState(null);
  const [edits, setEdits] = useState({});
  const [saving, setSaving] = useState(false);
  const [reason, setReason] = useState('');
  const [importing, setImporting] = useState(false);
  const types = useQuery(() => leaveApi.types(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const typeOpts = (types.data?.types ?? [])
    .filter((t) => t.paid !== false && (t.event_days === null || t.event_days === undefined))
    .map((t) => ({ value: t.id, label: `${t.name_en} (${t.code})` }));
  const type = typeId ?? typeOpts[0]?.value ?? null;
  const query = {
    typeId: type,
    bsYear: month.year,
    bsMonth: month.month,
    ...(branchId ? { branchId } : {}),
    ...(orgUnitId ? { orgUnitId } : {}),
  };
  const grid = useQuery(() => leaveApi.monthEnd(query), [type, month.year, month.month, branchId, orgUnitId], {
    enabled: Boolean(type),
  });
  const rows = grid.data?.rows ?? [];
  const changes = changedClosings(rows, edits);
  const invalid = invalidClosings(edits);
  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const pick = (fn) => (v) => {
    fn(v);
    setEdits({});
  };
  const save = async () => {
    try {
      const r = await leaveApi.setClosingBalances({ typeId: type, bsYear: month.year, bsMonth: month.month, reason, rows: changes });
      toast.ok(`${r.posted} ${r.posted === 1 ? 'balance' : 'balances'} set as of ${fmtAd(r.asOf)}.`);
      setSaving(false);
      setReason('');
      setEdits({});
      await grid.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const label = bsMonthLabel(month.year, month.month);
  return (
    <Stack gap="md">
      {switcher}
      <Group gap="xs" wrap="wrap" align="flex-end">
        <Select
          label="Leave type"
          data={typeOpts}
          value={type}
          onChange={pick((v) => v && setTypeId(v))}
          allowDeselect={false}
          searchable
          style={{ flex: '1 1 200px', minWidth: 180 }}
        />
        <BsMonthPicker label="Month" value={month} onChange={pick(setMonth)} />
        <Select
          label="Branch"
          placeholder="All branches"
          data={branchOpts}
          value={branchId}
          onChange={pick(setBranchId)}
          leftSection={<IconBuilding size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 150px', minWidth: 140 }}
        />
        <Select
          label="Department"
          placeholder="All departments"
          data={unitOpts}
          value={orgUnitId}
          onChange={pick(setOrgUnitId)}
          leftSection={<IconLayoutGrid size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 160px', minWidth: 150 }}
        />
        <Group gap="xs" ml="auto">
          <Button variant="default" leftSection={<IconFileUpload size={16} stroke={1.6} />} onClick={() => setImporting(true)}>
            Import
          </Button>
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            disabled={!type || rows.length === 0}
            onClick={() => leaveApi.monthEndCsv(query, `${grid.data?.filename ?? 'leave-month-end'}.csv`).catch(toast.err)}
          >
            Download
          </Button>
          <Button
            leftSection={<IconCheck size={16} stroke={1.6} />}
            disabled={changes.length === 0 || invalid.length > 0}
            onClick={() => setSaving(true)}
          >
            Save closing balances
          </Button>
        </Group>
      </Group>
      <Text size="sm" c="dimmed">
        Figures of the leave year {grid.data?.month?.fiscalYear ?? ''} to the last day of {label}: BoY is the balance the year opened with
        (carried forward included), Accrual what was accrued or allotted, Taken the leave taken net of cancellations, and EoM the balance on
        the last day. Type a New EoM to set an employee&apos;s closing balance: the difference is posted on{' '}
        {grid.data ? fmtAd(grid.data.month.end) : 'the month end'}, so the next month opens with it. A leave year closed by the year-end
        keeps what it carried.
      </Text>
      {invalid.length > 0 ? (
        <Alert variant="light" color="red">
          A New EoM must be a number of days with up to three decimals.
        </Alert>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.employeeId}
        loading={grid.loading}
        error={grid.error}
        onRetry={grid.reload}
        emptyTitle={type ? 'No employees in this month' : 'Choose a leave type'}
        emptyHint="Employees who worked during the month and whom the leave type applies to are listed."
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.nameEn}</Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </Stack>
            ),
          },
          { key: 'branch', header: 'Branch', minWidth: 120, hideOnMobile: true, render: (r) => r.branch ?? '—' },
          { key: 'dept', header: 'Department', minWidth: 120, hideOnMobile: true, render: (r) => r.department ?? '—' },
          ...FIGURES.map(([key, header]) => ({
            key,
            header,
            align: 'right',
            nowrap: true,
            render: (r) => (
              <span className="num" style={key === 'eom' ? { fontWeight: 600 } : undefined}>
                {fmtDays(r[key])}
              </span>
            ),
          })),
          {
            key: 'new',
            header: 'New EoM',
            minWidth: 110,
            render: (r) =>
              r.closed || r.self ? (
                <Text size="xs" c="dimmed">
                  {r.closed ? 'Year closed' : 'Your own'}
                </Text>
              ) : (
                <TextInput
                  size="xs"
                  aria-label={`New closing balance for ${r.nameEn}`}
                  inputMode="decimal"
                  value={edits[r.employeeId] ?? ''}
                  placeholder={fmtDays(r.eom)}
                  error={invalid.includes(r.employeeId) || undefined}
                  onChange={(e) => {
                    const v = e.currentTarget.value;
                    setEdits((x) => ({ ...x, [r.employeeId]: v }));
                  }}
                  w={96}
                />
              ),
          },
        ]}
      />
      <Modal opened={saving} onClose={() => setSaving(false)} title={<Text fw={600}>Save closing balances?</Text>} centered>
        <Stack>
          <Text size="sm">
            {changes.length} {changes.length === 1 ? 'balance is' : 'balances are'} set as of the last day of {label}. Each difference is
            posted to the leave ledger and recorded in the audit log with the reason.
          </Text>
          <Textarea
            label="Reason"
            description="At least 3 characters; shown in each employee's ledger"
            required
            autosize
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
          />
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setSaving(false)}>
              Cancel
            </Button>
            <Button disabled={reason.trim().length < 3} onClick={save}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ImportBalances
        opened={importing}
        onClose={() => setImporting(false)}
        onDone={() => {
          setImporting(false);
          grid.reload();
        }}
      />
    </Stack>
  );
}

/** The balances file: check it (nothing is posted), then import every row or none. */
function ImportBalances({ opened, onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [reason, setReason] = useState('');
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (dry) => {
    setBusy(true);
    try {
      const r = await leaveApi.importBalances(file, dry, reason.trim());
      if (dry) {
        setCheck(r);
      } else {
        toast.ok(`${r.posted} ${r.posted === 1 ? 'balance' : 'balances'} posted; ${r.unchanged} already right.`);
        setFile(null);
        setCheck(null);
        onDone();
      }
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const problems = importProblems(check);
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>Import leave balances</Text>} centered size="lg">
      <Stack>
        <Text size="sm" c="dimmed">
          An .xlsx or .csv file with a header row: Employee code, Leave type (its code), As of (a BS date such as 2083-07-30, or AD),
          Balance (or Change) and Reason. A balance sets the balance on that date; a change adds days. Check the file first: nothing is
          posted unless every row is right.
        </Text>
        <FileInput
          label="File"
          placeholder="Choose an .xlsx or .csv file"
          accept=".xlsx,.csv"
          value={file}
          onChange={(f) => {
            setFile(f);
            setCheck(null);
          }}
        />
        <TextInput
          label="Reason for rows without one"
          placeholder="Opening balances from RigoHR"
          value={reason}
          onChange={(e) => {
            setReason(e.currentTarget.value);
            setCheck(null);
          }}
        />
        {check ? (
          check.ok ? (
            <Alert variant="light" color="teal">
              {check.count} {check.count === 1 ? 'row' : 'rows'} ready.{' '}
              {check.totals.map((t) => `${t.code}: ${fmtDays(t.before)} → ${fmtDays(t.after)} days`).join('; ')}
            </Alert>
          ) : (
            <Stack gap={2}>
              <Text size="sm" fw={500}>
                {check.errors} of {check.count} rows have problems
              </Text>
              {problems.slice(0, 15).map((p) => (
                <Text key={p.row} size="xs" c="red">
                  Row {p.row}: {p.text}
                </Text>
              ))}
              {problems.length > 15 ? (
                <Text size="xs" c="dimmed">
                  and {problems.length - 15} more
                </Text>
              ) : null}
            </Stack>
          )
        ) : null}
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="default" disabled={!file} loading={busy && !check} onClick={() => run(true)}>
            Check file
          </Button>
          <Button disabled={!check?.ok} loading={busy && Boolean(check)} onClick={() => run(false)}>
            Import
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
