import {
  Alert,
  Button,
  FileButton,
  Group,
  MultiSelect,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Stepper,
  Text,
  Textarea,
} from '@mantine/core';
import { IconDownload, IconUpload } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { settings as settingsApi } from '../../api';
import { pay } from '../../api/pay';
import { people as peopleApi } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { fmtAd, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const EMPTY_FILTERS = { categoryIds: [], levels: [], designationIds: [], branchIds: [] };
const money = (v) => (v == null ? '—' : fmtMoney(v));

function Fact({ label, value }) {
  return (
    <Paper withBorder radius="md" p="sm">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={600}>{value}</Text>
    </Paper>
  );
}

/**
 * Rigo's Mass Increment: 1 head and employees (linked heads, filters, Find, the After column, Upload and Download),
 * 2 effective date, 3 reason and note, 4 review. "Save draft" on every step; drafts are resumed from Pay changes.
 */
export default function MassIncrementPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const choices = useQuery(() => pay.massIncrements(), []);
  const similar = useQuery(() => pay.similarOptions(), []);
  const structure = useQuery(() => peopleApi.structure().catch(() => null), []);
  const branches = useQuery(() => settingsApi.branches().catch(() => null), []);
  const q = useQuery(() => (id ? pay.massIncrement(id) : Promise.resolve(null)), [id]);
  const [b, setB] = useState(null);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);

  useEffect(() => {
    if (q.data) {
      setB(q.data);
      setStep(Math.max(0, (q.data.step ?? 1) - 1));
    } else if (!id) setB({ code: null, linkedMode: 'recalculate', filters: EMPTY_FILTERS, rows: [], linked: [] });
  }, [q.data, id]);

  if (!b) return <Text c="dimmed">Loading…</Text>;
  const draft = !b.status || b.status === 'draft';
  const filters = { ...EMPTY_FILTERS, ...(b.filters ?? {}) };
  const set = (patch) => setB((x) => ({ ...x, ...patch }));
  const body = (extra = {}) => ({
    linkedMode: b.linked?.length ? (b.linkedMode ?? 'recalculate') : (b.linkedMode ?? null),
    effective: b.effective ?? null,
    reasonCode: b.reasonCode ?? null,
    note: b.note ?? null,
    filters,
    step: step + 1,
    rows: (b.rows ?? []).map((r) => ({ employeeId: r.employeeId, after: r.after })),
    ...extra,
  });
  const run = async (fn, ok) => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast.ok(ok);
      return r;
    } catch (e) {
      toast.err(e);
      return null;
    } finally {
      setBusy(false);
    }
  };
  const ensure = async () => {
    if (b.id) return b.id;
    if (!b.code) {
      toast.err('Choose the head first.');
      return null;
    }
    const made = await pay.createMassIncrement({ code: b.code, linkedMode: b.linkedMode, filters });
    nav(`/payroll/pay-changes/mass/${made.id}`, { replace: true });
    setB(made);
    return made.id;
  };
  const saveDraft = () =>
    run(async () => {
      const bid = await ensure();
      if (!bid) return null;
      const r = await pay.saveMassIncrement(bid, body());
      setB(r);
      return r;
    }, 'Draft saved.');
  const find = () =>
    run(async () => {
      const bid = await ensure();
      if (!bid) return null;
      const r = await pay.findMassIncrement(bid, { filters });
      setB(r);
      return r;
    });
  const upload = (file) =>
    file &&
    run(async () => {
      const text = await file.text();
      const r = await pay.importMassIncrement(b.id, text).catch((e) => {
        setErrors(e.details?.errors ?? []);
        throw e;
      });
      setErrors([]);
      setB(r.batch);
      return r;
    }, 'After filled from the file.');
  const submit = () =>
    run(async () => {
      await pay.saveMassIncrement(b.id, body({ step: 4 }));
      const r = await pay.submitMassIncrement(b.id);
      toast.ok(r.pending ? 'Sent for approval.' : 'Pay changed.');
      nav('/payroll/pay-changes?state=mass');
      return r;
    });
  const go = (n) => {
    setStep(n);
    if (b.id && draft) void pay.saveMassIncrement(b.id, body({ step: n + 1 })).then(setB, toast.err);
  };

  const headSelect = (
    <Select
      label="Head"
      placeholder="Choose the income or deduction"
      data={(choices.data?.heads ?? []).map((h) => ({ value: h.code, label: h.name }))}
      value={b.code}
      onChange={(v) => set({ code: v, rows: [] })}
      disabled={!!b.id}
      searchable
      w={280}
    />
  );
  const rowsTable = (
    <DataTable
      rows={b.rows ?? []}
      rowKey={(r) => r.employeeId}
      caption="Employees"
      emptyTitle="No employees yet"
      emptyHint="Choose the filters and Find."
      pageSize={50}
      columns={[
        { key: 'emp', header: 'Employee', sortValue: (r) => r.name, render: (r) => `${r.name} (${r.empCode})` },
        { key: 'before', header: 'Before', align: 'right', render: (r) => money(r.before) },
        {
          key: 'after',
          header: 'After',
          align: 'right',
          render: (r) =>
            draft ? (
              <NumberInput
                aria-label={`After for ${r.name}`}
                value={r.after ?? ''}
                min={0}
                decimalScale={2}
                thousandSeparator=","
                hideControls
                w={130}
                onChange={(v) =>
                  set({ rows: b.rows.map((x) => (x.employeeId === r.employeeId ? { ...x, after: v === '' ? null : String(v) } : x)) })
                }
              />
            ) : (
              money(r.after)
            ),
        },
        { key: 'diff', header: 'Difference', align: 'right', render: (r) => money(r.difference) },
        { key: 'pct', header: '%', align: 'right', render: (r) => (r.percent == null ? '—' : `${r.percent}%`) },
      ]}
    />
  );
  const t = b.totals ?? {};
  return (
    <Stack gap="lg">
      <PageHeader
        title={b.id ? `Mass increment: ${b.head}` : 'New mass increment'}
        subtitle="Change one head for many employees at once, under one approval."
        actions={
          draft ? (
            <Button variant="default" loading={busy} onClick={() => void saveDraft()}>
              Save draft
            </Button>
          ) : null
        }
      />
      {!draft ? <Alert color="gray">This mass increment is {b.statusLabel?.toLowerCase()}; it can no longer be changed.</Alert> : null}
      <Stepper active={step} onStepClick={go} allowNextStepsSelect={!!b.id}>
        <Stepper.Step label="Head and employees">
          <Stack mt="md">
            <Group align="flex-end" wrap="wrap">
              {headSelect}
              {b.linked?.length ? (
                <Stack gap={4}>
                  <Text size="sm" fw={500}>
                    Linked heads ({b.linked.map((l) => l.name).join(', ')})
                  </Text>
                  <SegmentedControl
                    value={b.linkedMode ?? 'recalculate'}
                    onChange={(v) => set({ linkedMode: v })}
                    disabled={!draft}
                    data={[
                      { value: 'recalculate', label: 'Recalculate' },
                      { value: 'keep', label: 'Keep' },
                    ]}
                  />
                </Stack>
              ) : null}
            </Group>
            <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }}>
              <MultiSelect
                label="Status"
                placeholder="All"
                data={(similar.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name }))}
                value={filters.categoryIds}
                onChange={(v) => set({ filters: { ...filters, categoryIds: v } })}
                clearable
              />
              <MultiSelect
                label="Level"
                placeholder="All"
                data={similar.data?.levels ?? []}
                value={filters.levels}
                onChange={(v) => set({ filters: { ...filters, levels: v } })}
                clearable
              />
              <MultiSelect
                label="Designation"
                placeholder="All"
                data={(structure.data?.designations ?? []).map((d) => ({ value: d.id, label: d.name_en }))}
                value={filters.designationIds}
                onChange={(v) => set({ filters: { ...filters, designationIds: v } })}
                clearable
                searchable
              />
              <MultiSelect
                label="Branch"
                placeholder="All"
                data={(branches.data?.branches ?? []).map((x) => ({ value: x.id, label: x.name_en }))}
                value={filters.branchIds}
                onChange={(v) => set({ filters: { ...filters, branchIds: v } })}
                clearable
              />
            </SimpleGrid>
            <Group>
              <Button onClick={() => void find()} loading={busy} disabled={!draft || !b.code}>
                Find
              </Button>
              <Button
                variant="default"
                leftSection={<IconDownload size={16} stroke={1.6} />}
                disabled={!b.id}
                onClick={() => pay.massIncrementCsv(b.id, b.code).catch((e) => toast.err(e))}
              >
                Download
              </Button>
              <FileButton onChange={(f) => void upload(f)} accept=".csv,text/csv">
                {(props) => (
                  <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} disabled={!b.id || !draft} {...props}>
                    Upload
                  </Button>
                )}
              </FileButton>
            </Group>
            {errors.length ? (
              <Alert color="red" title="The file was not used">
                {errors.map((e) => `Line ${e.line}: ${e.error}`).join(' · ')}
              </Alert>
            ) : null}
            {rowsTable}
          </Stack>
        </Stepper.Step>
        <Stepper.Step label="Effective date">
          <Stack mt="md" maw={360}>
            <DateField label="Effective from" value={b.effective ?? null} onChange={(v) => set({ effective: v })} required />
            <Text size="sm" c="dimmed">
              {t.arrearsMonths
                ? `This date is inside ${t.arrearsMonths} locked ${t.arrearsMonths === 1 ? 'month' : 'months'}: the difference is paid as arrears in the next regular run.`
                : 'Save the draft to see whether the date causes arrears.'}
            </Text>
          </Stack>
        </Stepper.Step>
        <Stepper.Step label="Reason and note">
          <Stack mt="md" maw={480}>
            <Select
              label="Event reason"
              data={(choices.data?.reasons ?? []).map((r) => ({ value: r.code, label: r.name }))}
              value={b.reasonCode ?? null}
              onChange={(v) => set({ reasonCode: v })}
              required
            />
            <Textarea
              label="Note"
              value={b.note ?? ''}
              onChange={(e) => set({ note: e.currentTarget.value })}
              autosize
              minRows={2}
              required
            />
          </Stack>
        </Stepper.Step>
        <Stepper.Step label="Review">
          <Stack mt="md">
            <SimpleGrid cols={{ base: 2, md: 5 }}>
              <Fact label="Employees" value={t.count ?? 0} />
              <Fact label="Total before" value={money(t.before)} />
              <Fact label="Total after" value={money(t.after)} />
              <Fact label="Difference a month" value={money(t.difference)} />
              <Fact label="Arrears, estimated" value={money(t.arrears)} />
            </SimpleGrid>
            <Text size="sm" c="dimmed">
              {b.head} from {b.effective ? fmtAd(b.effective) : '—'}
              {b.linked?.length ? ` · linked heads: ${b.linkedMode === 'keep' ? 'kept at their amounts' : 'recalculated'}` : ''}
            </Text>
            {rowsTable}
          </Stack>
        </Stepper.Step>
      </Stepper>
      {draft ? (
        <Group justify="space-between">
          <Button variant="default" disabled={step === 0} onClick={() => go(step - 1)}>
            Back
          </Button>
          {step < 3 ? (
            <Button onClick={() => go(step + 1)} disabled={!b.id}>
              Save and next
            </Button>
          ) : (
            <Button onClick={() => void submit()} loading={busy}>
              Save and send for approval
            </Button>
          )}
        </Group>
      ) : null}
    </Stack>
  );
}
