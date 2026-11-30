import { Alert, Badge, Button, Group, MultiSelect, NumberInput, SegmentedControl, Stack, Switch, Text, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { fmtAd, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { AllowanceTypesSection } from './AllowanceTypesSection';

const EMPTY = { kind: 'shift', code: 'SHIFT_ALW', name: '', shiftIds: [], categoryIds: [], how: 'amount', value: '', taxable: true };

/** What one rule pays, in words. */
function pays(r) {
  if (r.kind === 'shift') return r.amount ? `${fmtMoney(r.amount)} a shift` : `${r.rate} of the day’s wage a shift`;
  return r.amount ? `${fmtMoney(r.amount)} a night hour` : `${r.rate} of the hourly wage a night hour`;
}

function RuleDrawer({ opened, onClose, onSaved, shifts, categories }) {
  const [f, setF] = useState({ ...EMPTY, from: todayNpt(), to: null });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        code: f.code.trim().toUpperCase(),
        name: f.name.trim(),
        kind: f.kind,
        shiftIds: f.kind === 'shift' ? f.shiftIds : [],
        categoryIds: f.categoryIds,
        taxable: f.taxable,
        from: f.from,
        to: f.to || null,
        [f.how]: String(f.value),
      };
      await workforce.createAllowanceRule(body);
      toast.ok('Allowance rule added.');
      setF({ ...EMPTY, from: todayNpt(), to: null });
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="md" title="Add an allowance rule">
      <Stack gap="md">
        <SegmentedControl
          value={f.kind}
          onChange={(v) => setF((x) => ({ ...x, kind: v, code: v === 'shift' ? 'SHIFT_ALW' : 'NIGHT_ALW' }))}
          data={[
            { value: 'shift', label: 'Shift allowance' },
            { value: 'night', label: 'Night allowance' },
          ]}
        />
        <Text size="sm" c="dimmed">
          {f.kind === 'shift'
            ? 'Paid for each day worked on one of the shifts you pick.'
            : 'Paid per hour worked inside the night window of Settings > Attendance. Minutes already paid the overtime night premium are left out.'}
        </Text>
        <TextInput label="Name on the payslip" required value={f.name} onChange={(e) => set('name')(e.currentTarget.value)} />
        <TextInput
          label="Payslip line code"
          description="Rules with the same code are added up on one line."
          required
          value={f.code}
          onChange={(e) => set('code')(e.currentTarget.value.toUpperCase())}
        />
        {f.kind === 'shift' ? (
          <MultiSelect
            label="Shifts"
            required
            searchable
            data={shifts.map((s) => ({ value: s.id, label: `${s.code} · ${s.name_en}` }))}
            value={f.shiftIds}
            onChange={set('shiftIds')}
          />
        ) : null}
        <MultiSelect
          label="Worker categories"
          description="Leave empty for everyone."
          searchable
          clearable
          data={categories.map((c) => ({ value: c.id, label: c.name_en }))}
          value={f.categoryIds}
          onChange={set('categoryIds')}
        />
        <SegmentedControl
          value={f.how}
          onChange={set('how')}
          data={[
            { value: 'amount', label: f.kind === 'shift' ? 'Amount a shift' : 'Amount a night hour' },
            { value: 'rate', label: f.kind === 'shift' ? 'Share of the day’s wage' : 'Share of the hourly wage' },
          ]}
        />
        <NumberInput
          label={f.how === 'amount' ? 'Amount (NPR)' : 'Rate'}
          description={f.how === 'rate' ? 'For example 0.25 for a quarter. The wage is the one overtime uses.' : undefined}
          required
          min={0}
          decimalScale={f.how === 'amount' ? 2 : 4}
          allowNegative={false}
          hideControls
          value={f.value}
          onChange={set('value')}
        />
        <Switch label="Taxable" checked={f.taxable} onChange={(e) => set('taxable')(e.currentTarget.checked)} />
        <Group grow align="flex-end">
          <DateField label="From" required value={f.from} onChange={set('from')} />
          <DateField label="Until (optional)" value={f.to} onChange={set('to')} />
        </Group>
        {f.to ? (
          <Button size="compact-xs" variant="subtle" onClick={() => set('to')(null)} style={{ alignSelf: 'flex-end' }}>
            No end date
          </Button>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={save}
            loading={busy}
            disabled={!f.name.trim() || !f.code.trim() || !f.value || !f.from || (f.kind === 'shift' && !f.shiftIds.length)}
          >
            Add rule
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * Shift and night allowances (docs/industrial-baseline.md §6): the company's own rules, dated. A rule is not edited:
 * it is ended on a date and a new one added, so calculated payslips keep their explanation.
 */
export default function AllowanceRulesPage() {
  const q = useQuery(() => workforce.allowanceRules(), []);
  // Archived shifts still name the rules that use them; only the others are offered for new rules.
  const shifts = useQuery(() => shiftApi.list({ archived: 'true' }), []);
  const cats = useQuery(() => workforce.categories(), []);
  const [adding, setAdding] = useState(false);
  const [ending, setEnding] = useState(null);
  const [endOn, setEndOn] = useState(todayNpt());
  const [removing, setRemoving] = useState(null);
  const allShifts = shifts.data?.shifts ?? [];
  const shiftList = allShifts.filter((s) => !s.archived_at);
  const catList = cats.data?.categories ?? [];
  const shiftCode = Object.fromEntries(allShifts.map((s) => [s.id, s.code]));
  const catName = Object.fromEntries(catList.map((c) => [c.id, c.name_en]));
  const nightWindow = q.data?.nightWindow;
  const hasNight = (q.data?.rules ?? []).some((r) => r.kind === 'night');
  return (
    <Stack gap="lg">
      <PageHeader
        title="Shift and night allowances"
        subtitle="Your company’s own allowance rules. Pay runs pay them as payslip lines, with each day or night hour explained. Empora ships no amounts: confirm each rule with your policy or agreement."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAdding(true)}>
            Add a rule
          </Button>
        }
      />
      {hasNight && !nightWindow ? (
        <Alert color="orange" variant="light" title="The night window is off">
          Night allowances are paid for hours inside the night window of Settings &gt; Attendance. While it is off, no night allowance is
          paid, and the pay run pre-flight says so.
        </Alert>
      ) : null}
      {nightWindow ? (
        <Text size="sm" c="dimmed">
          Night window: {nightWindow.from} to {nightWindow.to} (Settings &gt; Attendance).
        </Text>
      ) : null}
      <DataTable
        rows={q.data?.rules ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No allowance rules"
        emptyHint="Add a rule for each shift or night allowance your company pays."
        columns={[
          {
            key: 'name',
            header: 'Allowance',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.code} · {r.kind === 'shift' ? 'Shift' : 'Night'}
                  {r.taxable ? '' : ' · not taxable'}
                </Text>
              </>
            ),
          },
          { key: 'pays', header: 'Pays', render: pays },
          {
            key: 'who',
            header: 'Applies to',
            render: (r) => (
              <Group gap={4}>
                {r.shiftIds.map((s) => (
                  <Badge key={s} variant="light" size="sm">
                    {shiftCode[s] ?? 'shift'}
                  </Badge>
                ))}
                <Text size="xs" c="dimmed">
                  {r.categoryIds.length ? r.categoryIds.map((c) => catName[c] ?? 'category').join(', ') : 'Everyone'}
                </Text>
              </Group>
            ),
          },
          { key: 'valid', header: 'In force', render: (r) => (r.to ? `${fmtAd(r.from)} to ${fmtAd(r.to)}` : `From ${fmtAd(r.from)}`) },
          {
            key: 'actions',
            render: (r) => (
              <Group gap={4} justify="flex-end">
                <Button size="compact-xs" variant="subtle" onClick={() => setEnding(r)}>
                  End
                </Button>
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => setRemoving(r)}>
                  Delete
                </Button>
              </Group>
            ),
          },
        ]}
      />
      <AllowanceTypesSection />
      <RuleDrawer
        opened={adding}
        onClose={() => setAdding(false)}
        onSaved={() => {
          setAdding(false);
          q.reload();
        }}
        shifts={shiftList}
        categories={catList}
      />
      <Drawer opened={!!ending} onClose={() => setEnding(null)} position="right" size="sm" title="End the rule">
        <Stack gap="md">
          <Text size="sm" c="dimmed">
            {ending?.name} pays nothing after this day. To change an amount, end the rule and add a new one from the next day.
          </Text>
          <DateField label="Last day" required value={endOn} onChange={setEndOn} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setEnding(null)}>
              Cancel
            </Button>
            <Button
              disabled={!endOn}
              onClick={async () => {
                try {
                  await workforce.endAllowanceRule(ending.id, endOn);
                  toast.ok('Rule ended.');
                  setEnding(null);
                  q.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              End the rule
            </Button>
          </Group>
        </Stack>
      </Drawer>
      <ConfirmDialog
        opened={!!removing}
        title="Delete the rule"
        message="Only a rule no payslip has used can be deleted. One that paid someone is ended on a date instead."
        confirmLabel="Delete"
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          const r = removing;
          setRemoving(null);
          try {
            await workforce.deleteAllowanceRule(r.id);
            toast.ok('Rule deleted.');
            q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
