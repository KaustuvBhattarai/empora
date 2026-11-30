import {
  Button,
  Group,
  MultiSelect,
  NumberInput,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconDownload, IconPlus, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../api/compliance';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Drawer } from '../../components/Panel';
import { FY_MONTHS, METHODS, planBody, planForm, planSummary, planValid, recalc } from '../../lib/citPlans';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

function PlanDrawer({ editing, fy, heads, onClose, onSaved }) {
  const [f, setF] = useState(() => planForm(editing?.plan, editing?.employeeId));
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      await compliance.saveCitPlan(planBody(f, fy));
      toast.ok('CIT plan saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={editing?.plan ? 'Edit CIT plan' : 'Add a CIT plan'}>
      <Stack gap="md">
        {editing?.plan ? (
          <Text fw={500}>{editing.plan.employee}</Text>
        ) : (
          <EmployeePicker required value={f.employeeId} onChange={set('employeeId')} />
        )}
        <SegmentedControl data={METHODS} value={f.method} onChange={set('method')} />
        {f.method === 'percent' ? (
          <Group grow align="flex-start">
            <NumberInput label="Rate (%)" required min={0.01} max={100} decimalScale={2} value={f.rate} onChange={set('rate')} />
            <MultiSelect
              label="Of the heads"
              required
              data={heads.map((h) => ({ value: h.code, label: h.name }))}
              value={f.baseCodes}
              onChange={set('baseCodes')}
            />
          </Group>
        ) : (
          <>
            <Group align="flex-end">
              <NumberInput label="Monthly amount" min={0} decimalScale={2} value={f.amount} onChange={set('amount')} w={200} />
              <Button variant="default" onClick={() => set('months')(recalc(f.amount))}>
                Recalculate
              </Button>
            </Group>
            <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="xs">
              {FY_MONTHS.map((m, i) => (
                <NumberInput
                  key={m}
                  label={m}
                  min={0}
                  decimalScale={2}
                  value={f.months[i]}
                  onChange={(v) => set('months')(f.months.map((x, j) => (j === i ? String(v) : x)))}
                />
              ))}
            </SimpleGrid>
          </>
        )}
        <Group grow align="flex-start">
          <NumberInput
            label="External CIT (a year)"
            description="Paid outside payroll: lowers taxable income, never deducted."
            min={0}
            decimalScale={2}
            value={f.externalAnnual}
            onChange={set('externalAnnual')}
          />
          <TextInput
            label="CIT account number"
            value={f.accountNo}
            onChange={(e) => set('accountNo')(e.currentTarget.value)}
            maxLength={40}
          />
        </Group>
        <Switch label="Auto provision" checked={f.autoProvision} onChange={(e) => set('autoProvision')(e.currentTarget.checked)} />
        <Textarea label="Note" autosize minRows={2} maxLength={500} value={f.note} onChange={(e) => set('note')(e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!planValid(f)} onClick={save}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Rigo's Monthly CIT Table: each employee's CIT for the year, month by month, with external CIT; import and download. */
export function CitPlansView({ fy }) {
  const q = useQuery(() => compliance.citPlans({ fy }), [fy]);
  const [editing, setEditing] = useState(null);
  const plans = q.data?.plans ?? [];
  const open = async (p) => {
    try {
      setEditing({ plan: await compliance.citPlan(p.id) });
    } catch (e) {
      toast.err(e);
    }
  };
  const importFile = async (file) => {
    if (!file) return;
    try {
      const r = await compliance.importCitPlans(await file.text());
      toast.ok(`${r.imported} plans imported.`);
      q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          A plan replaces the declared CIT for its year: each month’s run deducts that month’s amount.
        </Text>
        <Group gap="xs">
          <Button component="label" variant="default" leftSection={<IconUpload size={16} stroke={1.6} />}>
            Import
            <input type="file" accept=".csv,text/csv" hidden onChange={(e) => importFile(e.currentTarget.files?.[0])} />
          </Button>
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => compliance.citPlansCsv(fy).catch((e) => toast.err(e))}
          >
            Download
          </Button>
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setEditing({})}>
            Add a plan
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={plans}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={open}
        emptyTitle="No CIT plans this year"
        emptyHint="Without a plan, the verified declaration’s CIT applies."
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.employee}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          { key: 'method', header: 'Method', render: (r) => METHODS.find((m) => m.value === r.method)?.label },
          { key: 'auto', header: 'Auto', render: (r) => (r.autoProvision ? 'Yes' : 'No') },
          { key: 'amount', header: 'Amount or rate', render: planSummary },
          ...FY_MONTHS.map((m) => ({ key: m, header: m, align: 'right', render: (r) => (r[m] ? fmtMoney(r[m], { decimals: 0 }) : '—') })),
          { key: 'external', header: 'External', align: 'right', render: (r) => fmtMoney(r.externalAnnual, { decimals: 0 }) },
        ]}
      />
      {editing ? (
        <PlanDrawer
          editing={editing}
          fy={fy}
          heads={q.data?.heads ?? []}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            q.reload();
          }}
        />
      ) : null}
    </Stack>
  );
}
