import { Button, Drawer, Group, Modal, SegmentedControl, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { contractors as api, RATE_BASIS } from '../../api/contractors';
import { workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ICON, npr } from './shared';

const blank = (v) => (typeof v === 'string' && v.trim() === '' ? null : v);
const empty = () => ({
  target: 'contractor',
  contractorId: null,
  workerCategoryId: null,
  employeeId: null,
  basis: 'day',
  rate: '',
  otRate: '',
  serviceChargePct: '',
  from: todayNpt(),
  to: null,
  note: '',
});

function state(r) {
  const today = todayNpt();
  if (r.from > today) return { label: 'From ' + fmtAd(r.from), tone: 'info' };
  if (r.to && r.to < today) return { label: 'Ended', tone: 'neutral' };
  return { label: 'In force', tone: 'success' };
}

/** What was agreed with each contractor, for one of their worker categories, or with one contract worker. */
export default function ContractRatesPage() {
  const [f, setFilters] = useUrlFilters({ show: 'current' });
  const q = useQuery(() => api.rates(f.show === 'current' ? { current: '1' } : {}), [f.show]);
  const people = useQuery(() => workforce.contractors(), []);
  const categories = useQuery(() => workforce.categories(), []);
  const [d, setD] = useState(null);
  const [ending, setEnding] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setD((x) => ({ ...x, [k]: v }));

  const run = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      setD(null);
      setEnding(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = () => {
    const forWorker = d.target === 'worker';
    const body = {
      contractorId: forWorker ? null : d.contractorId,
      workerCategoryId: forWorker ? null : d.workerCategoryId,
      employeeId: forWorker ? d.employeeId : null,
      basis: d.basis,
      rate: String(d.rate),
      otRate: d.basis === 'job' ? null : blank(String(d.otRate)),
      serviceChargePct: blank(String(d.serviceChargePct)),
      from: d.from,
      to: d.to || null,
      note: blank(d.note),
    };
    return run(() => api.createRate(body), 'Rate added.');
  };
  const target = (r) =>
    r.employee
      ? `${r.employee.name} (${r.employee.code})`
      : `${r.contractor?.name ?? ''}${r.workerCategory ? ` · ${r.workerCategory.name}` : ''}`;

  return (
    <Stack gap="lg">
      <PageHeader
        title="Agreed rates"
        subtitle="The rate in force on a day applies: a worker's own rate first, then the contractor's rate for the worker's category, then the contractor's rate for everyone. Rates are ended, not changed, so past bills keep what was agreed."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setD(empty())}>
            New rate
          </Button>
        }
      />
      <SegmentedControl
        size="xs"
        w="fit-content"
        value={f.show}
        onChange={(v) => setFilters({ show: v })}
        aria-label="Show rates"
        data={[
          { value: 'current', label: 'In force and coming' },
          { value: 'all', label: 'All, with ended' },
        ]}
      />
      <DataTable
        rows={q.data?.rates ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No rates yet"
        emptyHint="Add the day or hour rate agreed with a labour supplier, or with a contract worker."
        columns={[
          { key: 'for', header: 'For', render: target },
          { key: 'basis', header: 'Basis', render: (r) => RATE_BASIS[r.basis] },
          { key: 'rate', header: 'Rate', align: 'right', render: (r) => npr(r.rate) },
          { key: 'ot', header: 'Overtime / hour', align: 'right', render: (r) => (r.otRate ? npr(r.otRate) : '—') },
          {
            key: 'sc',
            header: 'Service charge',
            align: 'right',
            render: (r) => (Number(r.serviceChargePct) ? `${Number(r.serviceChargePct)}%` : '—'),
          },
          { key: 'dates', header: 'Dates', render: (r) => `${fmtAd(r.from)} – ${r.to ? fmtAd(r.to) : 'open'}` },
          {
            key: 'state',
            header: 'Status',
            render: (r) => {
              const s = state(r);
              return (
                <StatusPill tone={s.tone} size="sm">
                  {s.label}
                </StatusPill>
              );
            },
          },
          {
            key: 'actions',
            render: (r) =>
              r.from > todayNpt() ? (
                <Button
                  size="compact-xs"
                  variant="subtle"
                  color="red"
                  loading={busy}
                  onClick={() => run(() => api.deleteRate(r.id), 'Rate deleted.')}
                >
                  Delete
                </Button>
              ) : !r.to || r.to >= todayNpt() ? (
                <Button size="compact-xs" variant="subtle" onClick={() => setEnding({ rate: r, to: todayNpt() })}>
                  End
                </Button>
              ) : null,
          },
        ]}
      />
      <Drawer opened={!!d} onClose={() => setD(null)} position="right" size="md" title={<Text fw={600}>New rate</Text>}>
        {d ? (
          <Stack gap="md">
            <SegmentedControl
              value={d.target}
              onChange={(v) => set('target', v)}
              data={[
                { value: 'contractor', label: 'For a contractor' },
                { value: 'worker', label: 'For one worker' },
              ]}
            />
            {d.target === 'contractor' ? (
              <>
                <Select
                  label="Contractor"
                  required
                  searchable
                  data={(people.data?.contractors ?? [])
                    .filter((c) => c.status === 'active')
                    .map((c) => ({ value: c.id, label: `${c.name} (${c.code})` }))}
                  value={d.contractorId}
                  onChange={(v) => set('contractorId', v)}
                />
                <Select
                  label="Worker category"
                  description="Leave empty for all of the contractor's workers."
                  clearable
                  data={(categories.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name_en ?? c.name ?? c.code }))}
                  value={d.workerCategoryId}
                  onChange={(v) => set('workerCategoryId', v)}
                />
              </>
            ) : (
              <EmployeePicker label="Worker" required value={d.employeeId} onChange={(v) => set('employeeId', v)} />
            )}
            <SimpleGrid cols={2}>
              <Select
                label="Basis"
                data={Object.entries(RATE_BASIS).map(([value, label]) => ({ value, label }))}
                value={d.basis}
                onChange={(v) => set('basis', v)}
                allowDeselect={false}
              />
              <TextInput
                label="Rate (NPR)"
                required
                inputMode="decimal"
                value={d.rate}
                onChange={(e) => set('rate', e.currentTarget.value)}
              />
              {d.basis !== 'job' ? (
                <TextInput
                  label="Overtime rate per hour"
                  inputMode="decimal"
                  value={d.otRate}
                  onChange={(e) => set('otRate', e.currentTarget.value)}
                />
              ) : null}
              <TextInput
                label="Service charge %"
                inputMode="decimal"
                value={d.serviceChargePct}
                onChange={(e) => set('serviceChargePct', e.currentTarget.value)}
              />
              <DateField label="From" required value={d.from} onChange={(v) => set('from', v)} />
              <DateField label="To (optional)" value={d.to} onChange={(v) => set('to', v)} />
            </SimpleGrid>
            <Textarea label="Note" autosize minRows={2} value={d.note} onChange={(e) => set('note', e.currentTarget.value)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setD(null)}>
                Cancel
              </Button>
              <Button
                onClick={save}
                loading={busy}
                disabled={!d.rate || !d.from || (d.target === 'contractor' ? !d.contractorId : !d.employeeId)}
              >
                Add rate
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <Modal opened={!!ending} onClose={() => setEnding(null)} title={<Text fw={600}>End the rate</Text>} centered>
        {ending ? (
          <Stack gap="md">
            <Text size="sm">The last day this rate applies. Add a new rate for the days after it.</Text>
            <DateField
              label="Last day"
              required
              value={ending.to}
              minDate={ending.rate.from}
              onChange={(v) => setEnding({ ...ending, to: v })}
            />
            <Group justify="flex-end" gap="xs">
              <Button variant="default" onClick={() => setEnding(null)}>
                Back
              </Button>
              <Button loading={busy} disabled={!ending.to} onClick={() => run(() => api.endRate(ending.rate.id, ending.to), 'Rate ended.')}>
                End rate
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
