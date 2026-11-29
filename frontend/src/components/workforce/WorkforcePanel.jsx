import { Alert, Button, Group, Paper, SegmentedControl, Select, SimpleGrid, Stack, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPencil } from '@tabler/icons-react';
import { useState } from 'react';
import { ENGAGEMENT_LABEL, workforce } from '../../api/workforce';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { DataTable } from '../DataTable';
import { Field } from '../Kpi';
import { SectionTitle } from '../PageHeader';

const today = () => new Date(Date.now() + 345 * 60_000).toISOString().slice(0, 10);
const nextDay = (iso) => new Date(Date.parse(`${iso}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
const label = (x) => (x ? `${x.code} · ${x.name}` : '—');

/**
 * The industrial fields of a person's dated assignment (docs/industrial-baseline.md §1-2): cost centre, worker
 * category and engagement (direct or contract labour with its supplier). HR changes them from a date; the server
 * splits the assignment there and refuses days payroll has locked.
 */
export function WorkforcePanel({ employeeId, children }) {
  const q = useQuery(() => workforce.placement(employeeId), [employeeId]);
  const centres = useQuery(() => workforce.costCentres(), []);
  const categories = useQuery(() => workforce.categories(), []);
  const suppliers = useQuery(() => workforce.contractors(), []);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const cur = q.data?.current;
  const locked = q.data?.lockedThrough;
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const open = () =>
    setDraft({
      from: locked && locked >= today() ? nextDay(locked) : today(),
      costCentreId: cur?.costCentreId ?? null,
      workerCategoryId: cur?.workerCategoryId ?? null,
      engagementType: cur?.engagementType ?? 'direct',
      contractorId: cur?.contractorId ?? null,
    });
  // Only what changed is sent (the edit-profile rule); the engagement and its supplier always travel together.
  const changes = () => {
    const want = { ...draft, contractorId: draft.engagementType === 'contract_labour' ? draft.contractorId : null };
    const was = {
      costCentreId: cur?.costCentreId ?? null,
      workerCategoryId: cur?.workerCategoryId ?? null,
      engagementType: cur?.engagementType ?? 'direct',
      contractorId: cur?.contractorId ?? null,
    };
    const body = { from: draft.from };
    Object.keys(was).forEach((k) => {
      if ((want[k] ?? null) !== was[k]) body[k] = want[k] ?? null;
    });
    if ('engagementType' in body || 'contractorId' in body) {
      body.engagementType = want.engagementType;
      body.contractorId = want.contractorId;
    }
    return body;
  };
  const save = async () => {
    const body = changes();
    if (Object.keys(body).length === 1) {
      toast.info('Nothing changed.');
      setDraft(null);
      return;
    }
    setBusy(true);
    try {
      const r = await workforce.setPlacement(employeeId, body);
      (r.warnings ?? []).forEach((w) => toast.info(w, 'Check this'));
      toast.ok('Saved from that date.');
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const opts = (rows, name, activeKey = 'active') =>
    (rows ?? [])
      .filter((r) => (activeKey === 'status' ? r.status === 'active' : r.active))
      .map((r) => ({ value: r.id, label: `${r.code} · ${r[name]}` }));

  return (
    <Stack gap="lg">
      <SectionTitle
        hint="Dated with the rest of the job: a change applies from the day you choose."
        actions={
          <Button size="xs" leftSection={<IconPencil size={16} stroke={1.6} />} onClick={open} disabled={!q.data}>
            Change from a date
          </Button>
        }
      >
        Workforce placement
      </SectionTitle>
      <Paper withBorder p="md">
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <Field label="Cost centre">
            {label(cur?.effectiveCostCentre)}
            {cur?.costCentreFromUnit ? ' (from the unit)' : ''}
          </Field>
          <Field label="Worker category">{label(cur?.workerCategory)}</Field>
          <Field label="Engagement">
            {ENGAGEMENT_LABEL[cur?.engagementType] ?? '—'}
            {cur?.contractor ? `, ${cur.contractor.name}` : ''}
          </Field>
        </SimpleGrid>
        {cur?.engagementType === 'contract_labour' ? (
          <Text size="xs" c="dimmed" mt="sm">
            Contract labour is left out of pay runs unless the supplier is marked as paid through payroll.
          </Text>
        ) : cur?.engagementType === 'direct_contract' ? (
          <Text size="xs" c="dimmed" mt="sm">
            A contract worker is left out of pay runs and paid by wage sheet in Contractor payments, at the agreed rate.
          </Text>
        ) : null}
      </Paper>
      <DataTable
        rows={q.data?.periods ?? []}
        rowKey={(p) => p.validFrom}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No assignment periods"
        columns={[
          {
            key: 'from',
            header: 'Period',
            render: (p) => `${fmtAd(p.validFrom)} to ${p.validTo ? fmtAd(p.validTo) : 'present'}`,
          },
          { key: 'unit', header: 'Unit', render: (p) => p.orgUnitName ?? '—' },
          { key: 'cc', header: 'Cost centre', render: (p) => label(p.effectiveCostCentre) },
          { key: 'cat', header: 'Category', render: (p) => label(p.workerCategory) },
          {
            key: 'eng',
            header: 'Engagement',
            render: (p) => `${ENGAGEMENT_LABEL[p.engagementType] ?? p.engagementType}${p.contractor ? `, ${p.contractor.name}` : ''}`,
          },
        ]}
      />
      {children}
      <Drawer opened={!!draft} onClose={() => setDraft(null)} position="right" size="md" title="Change placement">
        {draft ? (
          <Stack gap="md">
            {locked ? (
              <Alert color="gray" variant="light">
                Payroll has locked attendance up to {fmtAd(locked)}; changes start after that.
              </Alert>
            ) : null}
            <DateField label="From" required value={draft.from} onChange={(v) => set('from', v)} />
            <Select
              label="Cost centre"
              placeholder="As the unit"
              clearable
              searchable
              value={draft.costCentreId}
              onChange={(v) => set('costCentreId', v)}
              data={opts(centres.data?.costCentres, 'name_en')}
            />
            <Select
              label="Worker category"
              placeholder="None"
              clearable
              searchable
              value={draft.workerCategoryId}
              onChange={(v) => set('workerCategoryId', v)}
              data={opts(categories.data?.categories, 'name_en')}
            />
            <SegmentedControl
              value={draft.engagementType}
              onChange={(v) => set('engagementType', v)}
              data={[
                { value: 'direct', label: 'Direct' },
                { value: 'contract_labour', label: 'Contract labour' },
                { value: 'direct_contract', label: 'Contract worker' },
              ]}
              aria-label="Engagement"
            />
            {draft.engagementType === 'contract_labour' ? (
              <Select
                label="Labour supplier"
                required
                searchable
                value={draft.contractorId}
                onChange={(v) => set('contractorId', v)}
                data={opts(suppliers.data?.contractors, 'name', 'status')}
              />
            ) : null}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
