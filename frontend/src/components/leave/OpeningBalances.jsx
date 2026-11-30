import { Alert, Button, FileButton, Group, NumberInput, Select, Stack, Text } from '@mantine/core';
import { IconDownload, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi } from '../../api';
import { Drawer } from '../Panel';
import { DataTable } from '../DataTable';
import { EmployeePicker } from '../EmployeePicker';
import { StatusPill } from '../StatusBadge';
import { days, errorLines, goLiveMonth, goLiveText, importLabel, MONTH_OPTIONS, openingState } from '../../lib/leaveOpenings';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const FIGURES = [
  { key: 'previous', header: 'Previous year' },
  { key: 'current', header: 'Current year' },
  { key: 'taken', header: 'Taken' },
  { key: 'total', header: 'Total' },
];

const figureColumns = FIGURES.map((f) => ({
  key: f.key,
  header: f.header,
  align: 'right',
  nowrap: true,
  sortValue: (r) => Number(r[f.key]),
  render: (r) => <span className="num">{days(r[f.key])}</span>,
}));

/** The import sheet: the go-live month, the file, the dry run (rows, errors by row, totals per type), then import. */
function ImportSheet({ opened, onClose, setMonth, onDone }) {
  const [year, setYear] = useState(null);
  const [month, setMonthNo] = useState(null);
  const [text, setText] = useState(null);
  const [name, setName] = useState('');
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const chosen = setMonth ?? goLiveMonth(year, month);
  const check = async (csv) => {
    setBusy(true);
    try {
      setPreview(await leaveApi.importOpenings(csv, { dryRun: true, goLiveMonth: chosen }));
    } catch (e) {
      setPreview(null);
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const run = async () => {
    setBusy(true);
    try {
      const r = await leaveApi.importOpenings(text, { goLiveMonth: chosen });
      toast.ok(`${r.imported} opening balances imported. Leave runs in Empora from ${goLiveText(r.goLiveMonth)}.`);
      setPreview(null);
      setText(null);
      onDone();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} title="Import opening balances" position="right" size="xl">
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Rigo&apos;s figures for each employee and leave type at go-live: previous year balance, current year balance and leave taken this
          year. Nothing is posted until you press Import; a file with any error is not imported at all.
        </Text>
        {setMonth ? (
          <Text size="sm">
            Go-live month: <b>{goLiveText(setMonth)}</b>. Accrual runs from this month.
          </Text>
        ) : (
          <Group gap="sm" align="flex-end">
            <NumberInput label="Go-live year (BS)" w={140} min={2070} max={2100} value={year ?? ''} onChange={setYear} />
            <Select label="Go-live month" w={180} data={MONTH_OPTIONS} value={month} onChange={setMonthNo} />
          </Group>
        )}
        <Group gap="sm">
          <FileButton
            accept=".csv,text/csv"
            onChange={async (file) => {
              if (!file) return;
              const csv = await file.text();
              setName(file.name);
              setText(csv);
              await check(csv);
            }}
          >
            {(props) => (
              <Button {...props} variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} disabled={!chosen} loading={busy}>
                Choose file
              </Button>
            )}
          </FileButton>
          {name ? (
            <Text size="sm" c="dimmed">
              {name}
            </Text>
          ) : null}
        </Group>
        {preview?.errors?.length ? (
          <Alert color="red" variant="light" title={`${preview.errors.length} rows need fixing`}>
            {errorLines(preview.errors)
              .slice(0, 50)
              .map((l) => (
                <Text key={l} size="sm">
                  {l}
                </Text>
              ))}
          </Alert>
        ) : null}
        {preview ? (
          <>
            <Text size="sm">
              Posted on {preview.postedOn}, the day before go-live ({preview.goLiveBs}).
            </Text>
            <DataTable
              rows={preview.totals}
              rowKey={(t) => t.code}
              caption="Totals per leave type"
              columns={[
                { key: 'type', header: 'Leave type', render: (t) => t.typeName },
                { key: 'employees', header: 'Employees', align: 'right', render: (t) => <span className="num">{t.employees}</span> },
                ...figureColumns,
              ]}
            />
            <DataTable
              rows={preview.rows}
              rowKey={(r) => `${r.employeeId}:${r.leaveTypeId}`}
              caption="Rows to import"
              pageSize={50}
              columns={[
                { key: 'row', header: 'Row', nowrap: true, sortValue: (r) => r.row, render: (r) => r.row },
                { key: 'name', header: 'Employee', sortValue: (r) => r.name, render: (r) => `${r.name} (${r.empCode})` },
                { key: 'type', header: 'Leave type', sortValue: (r) => r.code, render: (r) => r.typeName },
                ...figureColumns,
              ]}
            />
          </>
        ) : null}
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!preview || preview.errors.length > 0 || !preview.rows.length} onClick={run}>
            {importLabel(preview)}
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Leave › Balances › Opening balances (AD-3): what was imported from Rigo at go-live, per employee and type. */
export function OpeningBalances({ types }) {
  const [typeId, setTypeId] = useState(null);
  const [employeeId, setEmployeeId] = useState(null);
  const [importing, setImporting] = useState(false);
  const q = useQuery(
    () => leaveApi.openings({ leaveTypeId: typeId ?? undefined, employeeId: employeeId ?? undefined }),
    [typeId, employeeId],
  );
  const setMonth = q.data?.goLiveMonth ?? null;
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap" gap="sm">
        <Group gap="sm" wrap="wrap" align="flex-end">
          <Select
            label="Leave type"
            placeholder="All types"
            clearable
            w={200}
            data={types.map((t) => ({ value: t.id, label: t.name_en }))}
            value={typeId}
            onChange={setTypeId}
          />
          <EmployeePicker label="Employee" value={employeeId} onChange={setEmployeeId} clearable />
        </Group>
        <Group gap="xs">
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => leaveApi.openingsTemplate().catch(toast.err)}
          >
            Download template
          </Button>
          <Button leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => setImporting(true)}>
            Import
          </Button>
        </Group>
      </Group>
      {setMonth ? (
        <Text size="sm" c="dimmed">
          Go-live: {goLiveText(setMonth)}. Accrual runs from this month; earlier months are in the opening balances.
        </Text>
      ) : null}
      <DataTable
        rows={q.data?.rows ?? []}
        rowKey={(r) => `${r.employeeId}:${r.leaveTypeId}`}
        caption="Opening balances"
        loading={q.loading}
        error={q.error}
        pageSize={50}
        defaultSort={{ key: 'code', dir: 'asc' }}
        emptyTitle="No opening balances yet"
        emptyHint="Download the template, fill in Rigo's figures and import the file."
        columns={[
          { key: 'name', header: 'Employee', sortValue: (r) => r.name, render: (r) => r.name },
          { key: 'code', header: 'Code', nowrap: true, sortValue: (r) => r.empCode, render: (r) => r.empCode },
          { key: 'type', header: 'Leave type', sortValue: (r) => r.typeName, render: (r) => r.typeName },
          ...figureColumns,
          {
            key: 'state',
            header: 'State',
            nowrap: true,
            sortValue: (r) => r.state,
            render: (r) => {
              const s = openingState(r.state);
              return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
            },
          },
        ]}
      />
      <ImportSheet opened={importing} onClose={() => setImporting(false)} setMonth={setMonth} onDone={() => q.reload()} />
    </Stack>
  );
}
