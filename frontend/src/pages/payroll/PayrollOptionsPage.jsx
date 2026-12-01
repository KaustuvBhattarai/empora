import { Button, Checkbox, Group, MultiSelect, NumberInput, Paper, Select, Stack, Switch, Table, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { pay } from '../../api/pay';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Payroll setup: Rigo's Payroll › Options cards that Empora has (Salary Advance Rule, Reset Income Rule). */
export default function PayrollOptionsPage() {
  return (
    <Stack gap="lg">
      <PageHeader title="Payroll options" subtitle="Rules for salary advances, and pay heads to stop when an employee changes branch." />
      <AdvanceRuleCard />
      <ResetRuleCard />
    </Stack>
  );
}

/** Rigo's Salary Advance Rule (PS-19). */
function AdvanceRuleCard() {
  const q = useQuery(() => pay.advanceRule(), []);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!q.data) return;
    const r = q.data.rule;
    const byId = Object.fromEntries((r.categories ?? []).map((c) => [c.categoryId, c]));
    setF({
      ...r,
      rows: q.data.categories.map((c) => ({
        categoryId: c.id,
        name: c.name,
        on: !!byId[c.id],
        minServiceMonths: byId[c.id]?.minServiceMonths ?? 0,
        maxPercent: Number(byId[c.id]?.maxPercent ?? 0),
      })),
    });
  }, [q.data]);
  const set = (p) => setF((s) => ({ ...s, ...p }));
  const setRow = (i, p) => setF((s) => ({ ...s, rows: s.rows.map((r, j) => (j === i ? { ...r, ...p } : r)) }));
  const save = async () => {
    setBusy(true);
    try {
      await pay.saveAdvanceRule({
        schemeId: f.schemeId,
        maxInstallments: Number(f.maxInstallments),
        maxStartDeferral: Number(f.maxStartDeferral),
        baseCodes: f.baseCodes,
        serviceFrom: f.serviceFrom,
        requestsEnabled: f.requestsEnabled,
        categories: f.rows
          .filter((r) => r.on)
          .map((r) => ({
            categoryId: r.categoryId,
            minServiceMonths: Number(r.minServiceMonths),
            maxPercent: Number(r.maxPercent).toFixed(2),
          })),
      });
      toast.ok('Salary advance rule saved.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  if (!f) return null;
  const allOn = f.rows.length > 0 && f.rows.every((r) => r.on);
  return (
    <Paper withBorder p="lg" radius="md">
      <Stack>
        <SectionTitle order={3} hint="Employees request an advance within these limits; approval adds it to their loans and advances.">
          Salary advance rule
        </SectionTitle>
        <Switch
          label="Employees can request advances"
          checked={f.requestsEnabled}
          onChange={(e) => set({ requestsEnabled: e.currentTarget.checked })}
        />
        <Group grow align="flex-start">
          <Select
            label="Salary advance deduction head"
            value={f.schemeId}
            onChange={(v) => set({ schemeId: v })}
            data={q.data.schemes.map((s) => ({ value: s.id, label: s.name }))}
            required
          />
          <NumberInput
            label="Maximum repayment months"
            value={f.maxInstallments}
            onChange={(v) => set({ maxInstallments: v })}
            min={1}
            max={120}
          />
          <NumberInput
            label="Allow to defer payment start month by"
            value={f.maxStartDeferral}
            onChange={(v) => set({ maxStartDeferral: v })}
            min={0}
            max={12}
            rightSection={<Text size="xs">months</Text>}
            rightSectionWidth={60}
          />
        </Group>
        <Group grow align="flex-start">
          <MultiSelect
            label="Eligible salary"
            value={f.baseCodes}
            onChange={(v) => set({ baseCodes: v })}
            data={q.data.heads.map((h) => ({ value: h.code, label: h.name }))}
            searchable
          />
          <Select
            label="Count service period from"
            value={f.serviceFrom}
            onChange={(v) => set({ serviceFrom: v })}
            data={[
              { value: 'join', label: 'Date of joining' },
              { value: 'status', label: 'Eligible status change date' },
            ]}
            allowDeselect={false}
          />
        </Group>
        <Table withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={40}>
                <Checkbox
                  aria-label="All statuses"
                  checked={allOn}
                  onChange={(e) => {
                    const on = e.currentTarget.checked;
                    setF((s) => ({ ...s, rows: s.rows.map((r) => ({ ...r, on })) }));
                  }}
                />
              </Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Minimum service months</Table.Th>
              <Table.Th>Maximum amount (% of eligible salary)</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {f.rows.map((r, i) => (
              <Table.Tr key={r.categoryId}>
                <Table.Td>
                  <Checkbox aria-label={r.name} checked={r.on} onChange={(e) => setRow(i, { on: e.currentTarget.checked })} />
                </Table.Td>
                <Table.Td>{r.name}</Table.Td>
                <Table.Td>
                  <NumberInput
                    size="xs"
                    value={r.minServiceMonths}
                    onChange={(v) => setRow(i, { minServiceMonths: v })}
                    min={0}
                    disabled={!r.on}
                    aria-label={`${r.name} minimum service months`}
                  />
                </Table.Td>
                <Table.Td>
                  <NumberInput
                    size="xs"
                    value={r.maxPercent}
                    onChange={(v) => setRow(i, { maxPercent: v })}
                    min={0}
                    max={100}
                    decimalScale={2}
                    disabled={!r.on}
                    aria-label={`${r.name} maximum percent`}
                  />
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        <Group justify="flex-end">
          <Button loading={busy} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}

/** Rigo's Reset Income Rule (PS-26): heads stopped, through an approval, when an employee changes branch. */
function ResetRuleCard() {
  const q = useQuery(() => pay.resetRules(), []);
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data) setCodes(q.data.rules.find((r) => r.event === 'branch_transfer')?.codes ?? []);
  }, [q.data]);
  const save = async () => {
    setBusy(true);
    try {
      await pay.saveResetRules({ rules: [{ event: 'branch_transfer', codes }] });
      toast.ok('Reset income rule saved.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  if (!q.data) return null;
  return (
    <Paper withBorder p="lg" radius="md">
      <Stack>
        <SectionTitle
          order={3}
          hint="When an employee moves to another branch, a request to stop these heads from the transfer month is sent for approval."
        >
          Reset income rule
        </SectionTitle>
        <Group grow align="flex-start">
          <Select label="Event" value="branch_transfer" data={[{ value: 'branch_transfer', label: 'Branch transfer' }]} readOnly />
          <MultiSelect
            label="Incomes to reset"
            value={codes}
            onChange={setCodes}
            data={q.data.heads.map((h) => ({ value: h.code, label: h.name }))}
            searchable
            placeholder={codes.length ? undefined : 'Choose the pay heads to stop'}
          />
        </Group>
        <Group justify="flex-end">
          <Button loading={busy} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}
