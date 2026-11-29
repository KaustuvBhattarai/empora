import { ActionIcon, Button, Group, Paper, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { CONTRACTOR_KIND, contractors as api, PAYMENT_STATUS, WAGE_SHEET } from '../../api/contractors';
import { workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { FileUpload } from '../../components/FileUpload';
import { StatusPill } from '../../components/StatusBadge';
import { addDays, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

export const ICON = { size: 16, stroke: 1.6 };
export const npr = (v) => fmtMoney(v);
const blank = (v) => (typeof v === 'string' && v.trim() === '' ? null : v);

export function PaymentStatus({ status, size }) {
  const s = PAYMENT_STATUS[status] ?? { label: status, tone: 'neutral' };
  return (
    <StatusPill tone={s.tone} size={size}>
      {s.label}
    </StatusPill>
  );
}

/** A payment's payee: the contractor, or the wage sheet of the company's own contract workers. */
export function contractorLabel(c) {
  if (!c) return WAGE_SHEET;
  return `${c.name} (${c.code})`;
}

export const kindLabel = (k) => CONTRACTOR_KIND[k] ?? k;

let seq = 1;
const newLine = (l = {}) => ({
  key: seq++,
  employeeId: l.employeeId ?? null,
  origin: l.origin ?? 'manual',
  adjustReason: l.adjustReason ?? '',
  description: l.description ?? '',
  quantity: l.quantity ?? '',
  unit: l.unit ?? 'day',
  rate: l.rate ?? '',
  otHours: l.otHours && Number(l.otHours) ? l.otHours : '',
  otRate: l.otRate ?? '',
  amount: l.quantity == null && l.amount != null ? l.amount : '',
});

/** A line's amount as the server computes it: the amount given, or quantity x rate plus overtime hours x overtime rate. */
export function lineAmount(l) {
  if (l.amount !== '' && l.amount != null) return Number(l.amount) || 0;
  if (l.quantity === '' || l.rate === '') return null;
  return Number(l.quantity) * Number(l.rate) + (Number(l.otHours) || 0) * (Number(l.otRate) || 0);
}

function linesBody(lines) {
  return lines
    .filter((l) => l.description.trim() || l.amount !== '' || l.quantity !== '')
    .map((l) => {
      const byAmount = l.amount !== '' && l.amount != null;
      return {
        employeeId: l.employeeId ?? null,
        adjustReason: blank(l.adjustReason ?? ''),
        description: l.description.trim(),
        unit: byAmount ? null : blank(l.unit),
        quantity: byAmount ? null : blank(String(l.quantity)),
        rate: byAmount ? null : blank(String(l.rate)),
        otHours: byAmount ? null : blank(String(l.otHours)),
        otRate: byAmount ? null : blank(String(l.otRate)),
        amount: byAmount ? String(l.amount) : null,
      };
    });
}

/**
 * New bill, a draft's changes, or a correction of an approved or paid payment (`correcting`: that payment). The
 * server works out VAT and TDS; the total here is the lines plus the service charge, before tax.
 */
export function PaymentDrawer({ opened, onClose, payment, correcting, onSaved }) {
  const editing = !!payment;
  const fromAttendance = payment?.source === 'attendance';
  const wageSheet = (payment ?? correcting)?.payeeKind === 'direct_workers';
  const people = useQuery(() => (opened ? workforce.contractors() : Promise.resolve(null)), [opened]);
  const cats = useQuery(() => (opened ? api.tdsCategories() : Promise.resolve(null)), [opened]);
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!opened) return;
    const src = payment ?? correcting;
    const end = addDays(todayNpt(), -1);
    setD({
      contractorId: src?.contractor?.id ?? null,
      from: src?.from ?? addDays(end, -29),
      to: src?.to ?? end,
      invoiceNo: src?.invoiceNo ?? '',
      invoiceDate: payment?.invoiceDate ?? null,
      invoice: payment?.invoiceFileId ? { id: payment.invoiceFileId, filename: 'Attached bill' } : null,
      description: payment?.description ?? (correcting ? `Correction of the payment for ${correcting.from} to ${correcting.to}` : ''),
      serviceCharge: payment?.serviceCharge && Number(payment.serviceCharge) ? payment.serviceCharge : '',
      tdsCategory: payment?.tdsCategory ?? null,
      lines: payment?.lines?.length ? payment.lines.map(newLine) : [newLine()],
    });
  }, [opened, payment, correcting]);

  const list = useMemo(() => people.data?.contractors ?? [], [people.data]);
  const options = useMemo(
    () =>
      list
        .filter((c) => c.status === 'active' || c.id === d?.contractorId)
        .map((c) => ({ value: c.id, label: `${c.name} (${c.code})`, group: kindLabel(c.kind) })),
    [list, d?.contractorId],
  );
  const grouped = useMemo(() => {
    const g = {};
    for (const o of options) (g[o.group] ??= []).push({ value: o.value, label: o.label });
    return Object.entries(g).map(([group, items]) => ({ group, items }));
  }, [options]);

  if (!d) return <Drawer opened={opened} onClose={onClose} position="right" size="xl" title="Bill" />;
  const set = (k, v) => setD((x) => ({ ...x, [k]: v }));
  const setLine = (key, k, v) => setD((x) => ({ ...x, lines: x.lines.map((l) => (l.key === key ? { ...l, [k]: v } : l)) }));
  const total = d.lines.reduce((a, l) => a + (lineAmount(l) ?? 0), 0) + (Number(d.serviceCharge) || 0);

  const save = async () => {
    const body = {
      from: d.from,
      to: d.to,
      invoiceNo: blank(d.invoiceNo),
      invoiceDate: d.invoiceDate || null,
      invoiceFileId: d.invoice?.id ?? null,
      description: blank(d.description),
      serviceCharge: blank(String(d.serviceCharge)),
      tdsCategory: d.tdsCategory || null,
      lines: linesBody(d.lines),
    };
    setBusy(true);
    try {
      const r = editing
        ? await api.updatePayment(payment.id, body)
        : await api.createPayment({ ...body, contractorId: d.contractorId, correctsId: correcting?.id ?? null });
      toast.ok(editing ? 'Saved.' : 'Draft saved. Check it, then submit it for approval.');
      onSaved?.(r.payment);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const title = editing ? 'Edit draft' : correcting ? 'Correct a payment' : 'New bill';
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="xl" title={<Text fw={600}>{title}</Text>}>
      <Stack gap="md">
        {correcting ? (
          <Text size="sm" c="dimmed">
            A correction is a new payment for the same contractor. Use a negative amount for anything paid too much; it is approved and paid
            like any other payment.
          </Text>
        ) : null}
        {wageSheet ? (
          <TextInput label="Payee" value={WAGE_SHEET} disabled />
        ) : (
          <Select
            label="Contractor"
            required
            searchable
            data={grouped}
            value={d.contractorId}
            onChange={(v) => set('contractorId', v)}
            disabled={editing || !!correcting}
            nothingFoundMessage={people.loading ? 'Loading…' : 'No active contractor. Add one in Contractor setup.'}
          />
        )}
        {fromAttendance ? (
          <Text size="sm" c="dimmed">
            These lines come from attendance at the agreed rates. A line you change needs the reason for the change; it is shown to the
            approver.
          </Text>
        ) : null}
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <DateField label="Work from" required value={d.from} onChange={(v) => set('from', v)} disabled={fromAttendance} />
          <DateField label="Work to" required value={d.to} onChange={(v) => set('to', v)} disabled={fromAttendance} />
          <TextInput label="Bill number" value={d.invoiceNo} onChange={(e) => set('invoiceNo', e.currentTarget.value)} />
          <DateField label="Bill date" value={d.invoiceDate} onChange={(v) => set('invoiceDate', v)} />
        </SimpleGrid>
        <div>
          <Text size="sm" fw={500} mb={4}>
            Copy of the bill
          </Text>
          <FileUpload purpose="contractor_invoice" value={d.invoice} onChange={(f) => set('invoice', f)} label="Attach bill" />
        </div>
        <Stack gap="xs">
          <Text size="sm" fw={500}>
            Lines
          </Text>
          <Text size="xs" c="dimmed">
            Give a quantity and rate (days, hours or jobs, with overtime hours if any), or just an amount.
          </Text>
          {d.lines.map((l, i) => (
            <Paper key={l.key} withBorder p="sm" radius="md">
              <Stack gap={6}>
                <Group gap="xs" align="flex-end" wrap="nowrap">
                  <TextInput
                    style={{ flex: 1 }}
                    label={i === 0 ? 'Description' : undefined}
                    aria-label="Description"
                    placeholder="Loading and unloading, Baisakh"
                    value={l.description}
                    onChange={(e) => setLine(l.key, 'description', e.currentTarget.value)}
                  />
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label="Remove line"
                    disabled={d.lines.length === 1}
                    onClick={() =>
                      set(
                        'lines',
                        d.lines.filter((x) => x.key !== l.key),
                      )
                    }
                  >
                    <IconTrash {...ICON} />
                  </ActionIcon>
                </Group>
                <SimpleGrid cols={{ base: 2, sm: 6 }} spacing="xs">
                  <TextInput
                    label="Quantity"
                    inputMode="decimal"
                    value={l.quantity}
                    onChange={(e) => setLine(l.key, 'quantity', e.currentTarget.value)}
                  />
                  <Select
                    label="Unit"
                    data={[
                      { value: 'day', label: 'Days' },
                      { value: 'hour', label: 'Hours' },
                      { value: 'job', label: 'Jobs' },
                    ]}
                    value={l.unit}
                    onChange={(v) => setLine(l.key, 'unit', v)}
                    allowDeselect={false}
                  />
                  <TextInput
                    label="Rate"
                    inputMode="decimal"
                    value={l.rate}
                    onChange={(e) => setLine(l.key, 'rate', e.currentTarget.value)}
                  />
                  <TextInput
                    label="OT hours"
                    inputMode="decimal"
                    value={l.otHours}
                    onChange={(e) => setLine(l.key, 'otHours', e.currentTarget.value)}
                  />
                  <TextInput
                    label="OT rate"
                    inputMode="decimal"
                    value={l.otRate}
                    onChange={(e) => setLine(l.key, 'otRate', e.currentTarget.value)}
                  />
                  <TextInput
                    label="Or amount"
                    inputMode="decimal"
                    value={l.amount}
                    onChange={(e) => setLine(l.key, 'amount', e.currentTarget.value)}
                    description={lineAmount(l) != null ? npr(lineAmount(l)) : ' '}
                  />
                </SimpleGrid>
                {fromAttendance ? (
                  <TextInput
                    size="xs"
                    label="Reason for a change"
                    placeholder={l.origin === 'attendance' ? 'Only if you change this line' : undefined}
                    value={l.adjustReason}
                    onChange={(e) => setLine(l.key, 'adjustReason', e.currentTarget.value)}
                  />
                ) : null}
              </Stack>
            </Paper>
          ))}
          <Group>
            <Button variant="default" size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => set('lines', [...d.lines, newLine()])}>
              Add line
            </Button>
          </Group>
        </Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput
            label="Service charge"
            description="The supplier's fee on top of the work, before VAT."
            inputMode="decimal"
            value={d.serviceCharge}
            onChange={(e) => set('serviceCharge', e.currentTarget.value)}
          />
          <Select
            label="TDS category"
            description="Leave empty to use the contractor's own."
            clearable
            data={(cats.data?.categories ?? []).map((c) => ({ value: c.code, label: `${c.label} (${c.rate}%)` }))}
            value={d.tdsCategory}
            onChange={(v) => set('tdsCategory', v)}
            nothingFoundMessage="No approved TDS rule yet"
          />
        </SimpleGrid>
        <Textarea label="Note" autosize minRows={2} value={d.description} onChange={(e) => set('description', e.currentTarget.value)} />
        <Group justify="space-between">
          <Text size="sm">
            Before tax: <b>{npr(total)}</b>
            <Text span size="xs" c="dimmed">
              {' '}
              · VAT and TDS are added when you save
            </Text>
          </Text>
          <Group gap="xs">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy} disabled={!d.contractorId && !wageSheet}>
              Save draft
            </Button>
          </Group>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * A bill priced from attendance: a labour supplier's workers, or the company's own contract workers (a wage sheet).
 * The server reads the period's attendance and the agreed rates; the draft opens for checking.
 */
export function AttendanceBillDrawer({ opened, onClose, onSaved }) {
  const people = useQuery(() => (opened ? workforce.contractors() : Promise.resolve(null)), [opened]);
  const cats = useQuery(() => (opened ? api.tdsCategories() : Promise.resolve(null)), [opened]);
  const end = addDays(todayNpt(), -1);
  const [d, setD] = useState({ payee: null, from: addDays(end, -29), to: end, tdsCategory: null, invoiceNo: '', description: '' });
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setD((x) => ({ ...x, [k]: v }));
  const suppliers = (people.data?.contractors ?? []).filter((c) => c.status === 'active' && c.kind === 'labour_supplier');
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.fromAttendance({
        contractorId: d.payee === 'direct' ? null : d.payee,
        from: d.from,
        to: d.to,
        tdsCategory: d.tdsCategory || null,
        invoiceNo: blank(d.invoiceNo),
        description: blank(d.description),
      });
      toast.ok('Priced from attendance. Check the lines, then submit for approval.');
      onSaved?.(r.payment);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="md" title={<Text fw={600}>Bill from attendance</Text>}>
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Days and hours come from the period&apos;s attendance, priced at the agreed rate in force on each day. Leave and absence are not
          billed.
        </Text>
        <Select
          label="For"
          required
          data={[
            { group: 'Labour suppliers', items: suppliers.map((c) => ({ value: c.id, label: `${c.name} (${c.code})` })) },
            { group: 'Paid by us', items: [{ value: 'direct', label: 'Contract workers (wage sheet)' }] },
          ]}
          value={d.payee}
          onChange={(v) => set('payee', v)}
        />
        <SimpleGrid cols={2}>
          <DateField label="From" required value={d.from} onChange={(v) => set('from', v)} />
          <DateField label="To" required value={d.to} maxDate={todayNpt()} onChange={(v) => set('to', v)} />
        </SimpleGrid>
        {d.payee !== 'direct' ? (
          <TextInput label="Supplier's bill number" value={d.invoiceNo} onChange={(e) => set('invoiceNo', e.currentTarget.value)} />
        ) : null}
        <Select
          label="TDS category"
          description={d.payee === 'direct' ? 'TDS withheld from the workers’ wages, if any.' : 'Leave empty to use the supplier’s own.'}
          clearable
          data={(cats.data?.categories ?? []).map((c) => ({ value: c.code, label: `${c.label} (${c.rate}%)` }))}
          value={d.tdsCategory}
          onChange={(v) => set('tdsCategory', v)}
          nothingFoundMessage="No approved TDS rule yet"
        />
        <Textarea label="Note" autosize minRows={2} value={d.description} onChange={(e) => set('description', e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!d.payee || !d.from || !d.to}>
            Price from attendance
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
