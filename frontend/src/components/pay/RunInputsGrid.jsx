import {
  Button,
  FileInput,
  Group,
  Modal,
  MultiSelect,
  Paper,
  ScrollArea,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
} from '@mantine/core';
import { IconDownload, IconTrash, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { ApiError } from '../../api/client';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ConfirmDialog } from '../ConfirmDialog';
import { cellChanged, gridRows } from './runInputs';

const ICON = { size: 16, stroke: 1.6 };

/** One editable cell: saved when it loses focus and its value changed; blank clears the head's input. */
function Cell({ value, before, disabled, onSave }) {
  const [text, setText] = useState(value ?? '');
  const [prev, setPrev] = useState(value);
  if (prev !== value) {
    setPrev(value);
    setText(value ?? '');
  }
  return (
    <Stack gap={0} align="flex-end">
      <TextInput
        size="xs"
        w={110}
        value={text}
        disabled={disabled}
        placeholder="+ add"
        styles={{ input: { textAlign: 'right' } }}
        onChange={(e) => setText(e.currentTarget.value)}
        onBlur={() => {
          if (cellChanged(value, text)) onSave(text.trim());
        }}
      />
      {before !== undefined ? (
        <Text size="xs" c="dimmed" className="num">
          Before {fmtMoney(before, { currency: false })}
        </Text>
      ) : null}
    </Stack>
  );
}

/** Import a filled-in template (.xlsx or .csv): check first, then save; all rows or none. */
function ImportModal({ opened, onClose, runId, onDone }) {
  const [file, setFile] = useState(null);
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const send = async (dryRun) => {
    setBusy(true);
    try {
      const r = await payApi.importInputs(runId, file, dryRun);
      setReport(r);
      if (!dryRun && r.saved) {
        toast.ok(`${r.set} input${r.set === 1 ? '' : 's'} saved${r.cleared ? `, ${r.cleared} cleared` : ''}.`);
        setFile(null);
        setReport(null);
        onDone();
        onClose();
      }
    } catch (e) {
      const d = e instanceof ApiError ? e.details : undefined;
      if (d?.errors?.length) setReport({ errors: d.errors, rows: 0, cells: 0 });
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Import inputs" size="lg" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Use the downloaded template: the employee code first, then one column per head code. A blank cell leaves that head as it is; 0
          clears it. Nothing is saved if any row has an error.
        </Text>
        <FileInput
          label="File"
          placeholder="Choose an .xlsx or .csv file"
          accept=".xlsx,.csv"
          value={file}
          onChange={(f) => {
            setFile(f);
            setReport(null);
          }}
        />
        {report ? (
          report.errors?.length ? (
            <Stack gap={2}>
              {report.errors.slice(0, 12).map((x, i) => (
                <Text key={i} size="xs" c="red">
                  {x.row ? `Row ${x.row}: ` : ''}
                  {x.message}
                </Text>
              ))}
              {report.errors.length > 12 ? (
                <Text size="xs" c="red">
                  and {report.errors.length - 12} more
                </Text>
              ) : null}
            </Stack>
          ) : (
            <Text size="sm">{`${report.rows} rows checked: ${report.cells} inputs for ${report.employees} employees, no errors.`}</Text>
          )
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={() => send(true)} disabled={!file} loading={busy}>
            Check
          </Button>
          <Button onClick={() => send(false)} disabled={!file || !!report?.errors?.length} loading={busy}>
            Import
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/**
 * The inputs step as Rigo's Income Import and Adjustments grid (PP-8): pick the heads, then one row per employee the run
 * pays with a cell per head (Before shows the last calculation), Import and Download, and "Remove all for this head".
 */
export function RunInputsGrid({ runId, open, onChanged }) {
  const [codes, setCodes] = useState(null);
  const [onlyWith, setOnlyWith] = useState(false);
  const [search, setSearch] = useState('');
  const [branch, setBranch] = useState(null);
  const [importing, setImporting] = useState(false);
  const [clearing, setClearing] = useState(null);
  const q = useQuery(() => payApi.inputsGrid(runId, codes ? codes.join(',') : undefined), [runId, codes?.join(',')]);
  const g = q.data;
  const chosen = codes ?? (g?.heads ?? []).map((h) => h.code);
  const rows = gridRows(g?.rows ?? [], { onlyWith, search, branch });
  const branches = [...new Set((g?.rows ?? []).map((r) => r.branch).filter(Boolean))].sort();
  const reload = async () => {
    await q.reload();
    onChanged?.();
  };
  const save = async (employeeId, code, amount) => {
    try {
      await payApi.setInputCells(runId, [{ employeeId, code, amount: amount === '' ? null : amount }]);
      await reload();
    } catch (e) {
      toast.err(e);
      await q.reload();
    }
  };
  const template = async () => {
    try {
      await payApi.inputsTemplate(runId, chosen.join(','));
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <MultiSelect
            label="Heads"
            placeholder="Choose the heads to enter"
            data={(g?.available ?? []).map((h) => ({ value: h.code, label: `${h.name} (${h.code})` }))}
            value={chosen}
            onChange={setCodes}
            searchable
            clearable
            miw={280}
            maw={520}
          />
          <Group gap="xs">
            <Button variant="default" leftSection={<IconDownload {...ICON} />} disabled={!chosen.length} onClick={template}>
              Download
            </Button>
            <Button variant="default" leftSection={<IconUpload {...ICON} />} disabled={!open} onClick={() => setImporting(true)}>
              Import
            </Button>
          </Group>
        </Group>
        <Group gap="sm" align="flex-end" wrap="wrap">
          <TextInput label="Search" placeholder="Name or code" value={search} onChange={(e) => setSearch(e.currentTarget.value)} w={200} />
          <Select label="Branch" placeholder="All branches" data={branches} value={branch} onChange={setBranch} clearable w={190} />
          <Switch label="Only rows with inputs" checked={onlyWith} onChange={(e) => setOnlyWith(e.currentTarget.checked)} pb={6} />
        </Group>
        {!chosen.length ? (
          <Text size="sm" c="dimmed">
            Choose one or more heads to enter amounts for everyone in a grid, or import a filled-in template.
          </Text>
        ) : (
          <ScrollArea.Autosize mah="60vh" type="auto">
            <Table stickyHeader miw={640}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Employee</Table.Th>
                  <Table.Th>Branch</Table.Th>
                  <Table.Th>Level</Table.Th>
                  {(g?.heads ?? []).map((h) => (
                    <Table.Th key={h.code} ta="right">
                      <Group gap={4} justify="flex-end" wrap="nowrap">
                        {h.name}
                        {open ? (
                          <Button
                            size="compact-xs"
                            variant="subtle"
                            color="red"
                            aria-label={`Remove all ${h.name}`}
                            onClick={() => setClearing(h)}
                          >
                            <IconTrash size={14} stroke={1.6} />
                          </Button>
                        ) : null}
                      </Group>
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((r) => (
                  <Table.Tr key={r.employeeId}>
                    <Table.Td>
                      <Text size="sm" fw={500}>
                        {r.name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {r.empCode}
                      </Text>
                    </Table.Td>
                    <Table.Td>{r.branch ?? '—'}</Table.Td>
                    <Table.Td>{r.level ?? '—'}</Table.Td>
                    {(g?.heads ?? []).map((h) => (
                      <Table.Td key={h.code} ta="right">
                        {r.heads.includes(h.code) ? (
                          <Cell
                            value={r.cells[h.code]}
                            before={g.calculated ? (r.before[h.code] ?? '0') : undefined}
                            disabled={!open}
                            onSave={(v) => save(r.employeeId, h.code, v)}
                          />
                        ) : (
                          <Text size="xs" c="dimmed">
                            Not in their salary
                          </Text>
                        )}
                      </Table.Td>
                    ))}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea.Autosize>
        )}
      </Stack>
      <ImportModal opened={importing} onClose={() => setImporting(false)} runId={runId} onDone={reload} />
      <ConfirmDialog
        opened={!!clearing}
        title={clearing ? `Remove all ${clearing.name} inputs` : 'Remove all'}
        message="Every one-time input on this head in this run is removed. A reviewed run goes back to calculated."
        confirmLabel="Remove all"
        onConfirm={async () => {
          try {
            const r = await payApi.clearInputHead(runId, clearing.code);
            toast.ok(`${r.removed} input${r.removed === 1 ? '' : 's'} removed.`);
            await reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setClearing(null)}
      />
    </Paper>
  );
}
