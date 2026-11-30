import { Button, Group, Modal, NumberInput, Paper, ScrollArea, Select, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { paySetup } from '../../api/paySetup';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { PageHeader } from '../../components/PageHeader';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { cellKey, cellsOf, gridOf, versionLabel, withAxis } from './payMatrix';

/**
 * Payroll > Defined pay matrix (PS-25; Rigo: Defined Pay Matrix and its changes). A head's amount for each level and grade,
 * in versions that apply from their date. A salary that takes the head from the matrix is paid the cell for the
 * employee's level and grade in the version in force.
 */
export default function PayMatrixPage() {
  const q = useQuery(() => paySetup.payMatrix(), []);
  const heads = useMemo(() => q.data?.heads ?? [], [q.data]);
  const versions = useMemo(() => q.data?.versions ?? [], [q.data]);
  const [code, setCode] = useState(null);
  const [from, setFrom] = useState(null);
  const [grid, setGrid] = useState(gridOf(null));
  const [newOpen, setNewOpen] = useState(false);
  const [newFrom, setNewFrom] = useState(todayNpt());
  const [level, setLevel] = useState('');
  const [grade, setGrade] = useState('');
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const mine = versions.filter((v) => v.componentCode === code);
  const version = mine.find((v) => v.validFrom === from) ?? null;

  useEffect(() => {
    if (!code && heads.length) setCode((versions[0] ?? heads[0]).componentCode ?? heads[0].code);
  }, [code, heads, versions]);
  useEffect(() => {
    const vs = versions.filter((v) => v.componentCode === code);
    const pick = vs.find((v) => v.validFrom === from) ?? vs.find((v) => v.inForce) ?? vs[0] ?? null;
    setFrom(pick?.validFrom ?? null);
    setGrid(gridOf(pick));
  }, [code, versions]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (validFrom) => {
    setBusy(true);
    try {
      await paySetup.savePayMatrix({ componentCode: code, validFrom, cells: cellsOf(grid) });
      toast.ok(`Pay matrix from ${fmtAd(validFrom)} saved`);
      setFrom(validFrom);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Defined pay matrix"
        subtitle="A head's amount for each level and grade. A new version applies from its date; earlier pay keeps the version it used."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} disabled={!code} onClick={() => setNewOpen(true)}>
            New version
          </Button>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label="Head"
          data={heads.map((h) => ({ value: h.code, label: `${h.code}, ${h.name_en}` }))}
          value={code}
          onChange={(v) => {
            setCode(v);
            setFrom(null);
          }}
          searchable
          w={280}
        />
        <Select
          label="Version"
          placeholder={mine.length ? undefined : 'No versions yet'}
          data={mine.map((v) => ({ value: v.validFrom, label: versionLabel(v, fmtAd) }))}
          value={from}
          onChange={(v) => {
            setFrom(v);
            setGrid(gridOf(mine.find((x) => x.validFrom === v)));
          }}
          disabled={!mine.length}
          w={260}
        />
      </Group>
      <Paper withBorder p="lg" radius="md">
        <Stack gap="md">
          <Group gap="sm" align="flex-end" wrap="wrap">
            <TextInput label="Add a level" value={level} onChange={(e) => setLevel(e.currentTarget.value)} w={140} />
            <Button
              variant="default"
              onClick={() => {
                setGrid((g) => withAxis(g, 'levels', level));
                setLevel('');
              }}
            >
              Add level
            </Button>
            <TextInput label="Add a grade" value={grade} onChange={(e) => setGrade(e.currentTarget.value)} w={140} />
            <Button
              variant="default"
              onClick={() => {
                setGrid((g) => withAxis(g, 'grades', grade));
                setGrade('');
              }}
            >
              Add grade
            </Button>
          </Group>
          {grid.levels.length && grid.grades.length ? (
            <ScrollArea>
              <Table withTableBorder withColumnBorders>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Level / grade</Table.Th>
                    {grid.grades.map((g) => (
                      <Table.Th key={g}>{g}</Table.Th>
                    ))}
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {grid.levels.map((l) => (
                    <Table.Tr key={l}>
                      <Table.Td fw={500}>{l}</Table.Td>
                      {grid.grades.map((g) => (
                        <Table.Td key={g}>
                          <NumberInput
                            aria-label={`Level ${l}, grade ${g}`}
                            value={grid.cells[cellKey(l, g)] ?? ''}
                            onChange={(v) => setGrid((x) => ({ ...x, cells: { ...x.cells, [cellKey(l, g)]: v === '' ? '' : String(v) } }))}
                            min={0}
                            decimalScale={2}
                            thousandSeparator=","
                            thousandsGroupStyle="lakh"
                            hideControls
                            w={130}
                          />
                        </Table.Td>
                      ))}
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          ) : (
            <Text size="sm" c="dimmed">
              Add the levels and grades, then fill in each amount.
            </Text>
          )}
          <Group justify="space-between">
            <Button variant="subtle" color="red" disabled={!version} onClick={() => setRemoving(true)}>
              Delete this version
            </Button>
            <Button loading={busy} disabled={!from || !cellsOf(grid).length} onClick={() => save(from)}>
              Save this version
            </Button>
          </Group>
        </Stack>
      </Paper>
      <Modal opened={newOpen} onClose={() => setNewOpen(false)} title="New pay matrix version" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            The new version starts as a copy of the grid on screen. It applies to pay from its date; change the amounts, then save.
          </Text>
          <DateField label="Applies from" value={newFrom} onChange={setNewFrom} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setNewOpen(false)}>
              Cancel
            </Button>
            <Button
              disabled={!newFrom}
              onClick={() => {
                setFrom(newFrom);
                setNewOpen(false);
              }}
            >
              Start version
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={removing}
        onClose={() => setRemoving(false)}
        title="Delete this version?"
        message={version ? `The ${code} matrix from ${fmtAd(version.validFrom)} is removed.` : ''}
        confirmLabel="Delete version"
        onConfirm={async () => {
          try {
            await paySetup.deletePayMatrix(code, version.validFrom);
            setRemoving(false);
            setFrom(null);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
