import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconArrowDown, IconArrowUp, IconLink, IconLock, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi } from '../../api';
import { leaveOrder } from '../../api/attendanceTools';
import { DataTable } from '../../components/DataTable';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { SandwichPolicyEditor } from '../../components/leave/SandwichPolicy';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };

const CITATION = {
  HOME: 'Labour Act 2074 Sec 43, 49: 1 day per 20 worked, cap 90',
  SICK: 'Sec 44: 12/yr, cap 45, certificate over 3 days',
  MATERNITY: 'Sec 45: 14 weeks, 60 paid days',
  PATERNITY: 'Sec 45(7): 15 days',
  MOURNING: 'Sec 48: 13 days',
  SUBSTITUTE: 'Sec 42: within 21 days',
  SPECIAL_UNPAID: 'Sec 80(3)',
};

// Encashment caps as RigoHR's leave rules hold them (empty = no cap).
const ENCASH_CAPS = ['carryForwardCap', 'yearEndEncashCap', 'separationEncashCap', 'compMonthlyCap', 'compMaxPerRequest'];
const capOf = (v) => (v === null || v === undefined ? undefined : Number(v));

function accrualText(l) {
  if (l.accrual_basis === 'worked_days') return `${l.accrual_days} day per ${l.accrual_per_worked_days} worked`;
  if (l.accrual_basis === 'monthly') return `${l.accrual_days} days a month`;
  if (l.accrual_basis === 'annual') return `${l.accrual_days} days a year`;
  return 'Allocated manually';
}

export default function LeaveTypesPage() {
  const q = useQuery(() => leaveApi.types(), []);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const locked = !!edit?.statutory;
  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      const { id, statutory: _s, _effective: _e, _recommended: _r, sandwichPolicy, ...b } = edit;
      const body = {};
      for (const [k, v] of Object.entries(b)) if (v !== undefined && v !== '') body[k] = v;
      if (id || sandwichPolicy) body.sandwichPolicy = sandwichPolicy ?? null;
      // A cleared encashment cap means no cap.
      if (id) for (const k of ENCASH_CAPS) if (body[k] === undefined) body[k] = null;
      if (locked)
        for (const k of [
          'accrualBasis',
          'accrualDays',
          'accrualPerWorkedDays',
          'maxBalance',
          'paid',
          'genderScope',
          'expiryDays',
          'eventDays',
        ])
          delete body[k];
      if (id) await leaveApi.updateType(id, body);
      else await leaveApi.createType(body);
      toast.ok('Leave policy saved.');
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const open = (lt) =>
    setEdit(
      lt
        ? {
            id: lt.id,
            statutory: lt.statutory,
            code: lt.code,
            nameEn: lt.name_en,
            nameNe: lt.name_ne ?? '',
            paid: lt.paid,
            accrualBasis: lt.accrual_basis,
            accrualDays: Number(lt.accrual_days),
            accrualPerWorkedDays: lt.accrual_per_worked_days ?? undefined,
            maxBalance: lt.max_balance === null ? undefined : Number(lt.max_balance),
            carryForward: lt.carry_forward,
            encashable: lt.encashable,
            certificateAfterDays: lt.certificate_after_days ?? undefined,
            allowHalfDay: lt.allow_half_day,
            allowHourly: !!lt.allow_hourly,
            maxConsecutiveDays: lt.max_consecutive_days ?? undefined,
            minServiceDays: lt.min_service_days,
            negativeBalanceLimit: Number(lt.negative_balance_limit),
            genderScope: lt.gender_scope,
            sandwichRule: lt.sandwich_rule,
            sandwichPolicy: lt.sandwich_policy ?? null,
            _effective: lt.sandwich_effective,
            _recommended: lt.sandwich_recommended,
            expiryDays: lt.expiry_days ?? undefined,
            clubWithId: lt.club_with_id ?? null,
            eventDays: lt.event_days === null ? undefined : Number(lt.event_days),
            carryForwardCap: capOf(lt.carry_forward_cap),
            yearEndEncashCap: capOf(lt.year_end_encash_cap),
            separationEncashCap: capOf(lt.separation_encash_cap),
            yearEndOrder: lt.year_end_order ?? 'carry_first',
            compFullCredit: Number(lt.comp_full_credit ?? 1),
            compHalfCredit: Number(lt.comp_half_credit ?? 0.5),
            compMonthlyCap: capOf(lt.comp_monthly_cap),
            compMaxPerRequest: capOf(lt.comp_max_per_request),
            compWithoutAttendance: !!lt.comp_without_attendance,
          }
        : {
            code: '',
            nameEn: '',
            nameNe: '',
            paid: true,
            accrualBasis: 'annual',
            accrualDays: 0,
            carryForward: false,
            encashable: false,
            allowHalfDay: true,
            minServiceDays: 0,
            negativeBalanceLimit: 0,
            genderScope: 'all',
            sandwichRule: false,
            statutory: false,
            yearEndOrder: 'carry_first',
          },
    );
  const set = (k, v) => setEdit((e) => e && { ...e, [k]: v });
  const types = q.data?.types ?? [];
  const nameOf = (id) => types.find((x) => x.id === id)?.name_en ?? null;
  const move = async (l, dir) => {
    const ids = types.map((x) => x.id);
    const i = ids.indexOf(l.id);
    const j = i + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    try {
      await leaveOrder(ids);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const num = (k, label, extra = {}) => (
    <NumberInput label={label} value={edit?.[k] ?? ''} onChange={(v) => set(k, v === '' ? undefined : Number(v))} min={0} {...extra} />
  );
  const sw = (k, label, description) => (
    <Switch
      label={label}
      {...(description ? { description } : {})}
      checked={!!edit?.[k]}
      onChange={(e) => set(k, e.currentTarget.checked)}
    />
  );
  return (
    <Stack gap="lg">
      <PageHeader
        title="Leave policies"
        subtitle="Statutory leave follows the Labour Act and is locked with its citation. Company leave types are fully editable. The order of the list is the leave order: when two leaves are separated only by weekly offs or holidays, those days are charged to the type higher in the list if it uses the sandwich rule."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => open()}>
            New leave type
          </Button>
        }
      />
      <DataTable
        rows={q.data?.types ?? []}
        rowKey={(l) => l.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No leave types yet"
        emptyHint="Create a leave type to start tracking balances."
        onRowClick={(l) => open(l)}
        columns={[
          {
            key: 'order',
            header: 'Order',
            width: 76,
            render: (l) => (
              <Group gap={2} wrap="nowrap" onClick={(e) => e.stopPropagation()}>
                <ActionIcon
                  variant="subtle"
                  color="gray"
                  size="sm"
                  aria-label={`Move ${l.name_en} up`}
                  disabled={types[0]?.id === l.id}
                  onClick={() => void move(l, -1)}
                >
                  <IconArrowUp size={14} stroke={1.6} />
                </ActionIcon>
                <ActionIcon
                  variant="subtle"
                  color="gray"
                  size="sm"
                  aria-label={`Move ${l.name_en} down`}
                  disabled={types[types.length - 1]?.id === l.id}
                  onClick={() => void move(l, 1)}
                >
                  <IconArrowDown size={14} stroke={1.6} />
                </ActionIcon>
              </Group>
            ),
          },
          {
            key: 'name',
            header: 'Leave type',
            render: (l) => (
              <Group gap={8} wrap="nowrap">
                <div>
                  <Text size="sm" fw={500}>
                    {l.name_en}
                  </Text>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {l.code}
                  </Text>
                </div>
                {l.statutory ? (
                  <Badge size="sm" variant="light" color="gray" leftSection={<IconLock size={12} stroke={1.6} />}>
                    Statutory
                  </Badge>
                ) : null}
                {l.club_with_id ? (
                  <Tooltip label="Follows this type's place in the order and its sandwich rule">
                    <Badge size="sm" variant="light" color="grape" leftSection={<IconLink size={12} stroke={1.6} />}>
                      With {nameOf(l.club_with_id)}
                    </Badge>
                  </Tooltip>
                ) : null}
                {l.sandwich_rule || l.sandwich_policy ? (
                  <Badge size="sm" variant="light" color="blue">
                    Sandwich
                  </Badge>
                ) : null}
              </Group>
            ),
          },
          {
            key: 'paid',
            header: 'Pay',
            render: (l) => (
              <Text size="sm" c={l.paid ? 'inherit' : 'dimmed'}>
                {l.paid ? 'Paid' : 'Unpaid'}
              </Text>
            ),
          },
          { key: 'accrual', header: 'Accrual', render: (l) => <Text size="sm">{accrualText(l)}</Text> },
          { key: 'cap', header: 'Max balance', align: 'right', render: (l) => <span className="num">{l.max_balance ?? '—'}</span> },
          {
            key: 'cite',
            header: 'Basis',
            render: (l) => (
              <Text size="xs" c="dimmed">
                {CITATION[l.code] ?? 'Company policy'}
              </Text>
            ),
          },
        ]}
      />
      <Drawer
        opened={!!edit}
        onClose={() => setEdit(null)}
        size="md"
        title={<Text fw={600}>{edit?.id ? `Edit ${String(edit.nameEn || edit.code)}` : 'New leave type'}</Text>}
      >
        {edit ? (
          <Stack gap="lg">
            {locked ? (
              <Alert variant="light" color="gray" icon={<IconLock {...ICON} />} title="Statutory leave">
                {CITATION[String(edit.code)] ?? 'Set by the Labour Act'}. Entitlement fields cannot be changed.
              </Alert>
            ) : null}
            <div>
              <SectionTitle>Basics</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <TextInput
                  label="Code"
                  value={String(edit.code ?? '')}
                  onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
                  disabled={!!edit.id}
                  required
                />
                <TextInput label="Name" value={String(edit.nameEn ?? '')} onChange={(e) => set('nameEn', e.currentTarget.value)} required />
                <Select
                  label="Applies to"
                  value={String(edit.genderScope)}
                  onChange={(v) => v && set('genderScope', v)}
                  allowDeselect={false}
                  disabled={locked}
                  data={[
                    { value: 'all', label: 'Everyone' },
                    { value: 'female', label: 'Women' },
                    { value: 'male', label: 'Men' },
                  ]}
                />
                <Switch
                  label="Paid leave"
                  mt={{ sm: 30 }}
                  checked={!!edit.paid}
                  onChange={(e) => set('paid', e.currentTarget.checked)}
                  disabled={locked}
                />
              </SimpleGrid>
            </div>
            <div>
              <SectionTitle>Entitlement</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <Select
                  label="Accrual basis"
                  value={String(edit.accrualBasis)}
                  onChange={(v) => v && set('accrualBasis', v)}
                  allowDeselect={false}
                  disabled={locked}
                  data={[
                    { value: 'none', label: 'None (allocated manually)' },
                    { value: 'worked_days', label: 'Per worked days' },
                    { value: 'monthly', label: 'Monthly' },
                    { value: 'annual', label: 'Annual (on Shrawan 1)' },
                  ]}
                />
                {num('accrualDays', 'Days per accrual', { disabled: locked, decimalScale: 2 })}
                {num('accrualPerWorkedDays', 'Worked days per accrual', { disabled: locked, description: 'For example 20' })}
                {num('maxBalance', 'Maximum balance', { disabled: locked, decimalScale: 1 })}
                {num('expiryDays', 'Expires after (days)', { disabled: locked })}
                {num('negativeBalanceLimit', 'Negative balance allowed (days)', { decimalScale: 1 })}
              </SimpleGrid>
            </div>
            <div>
              <SectionTitle>Requests</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                {num('certificateAfterDays', 'Certificate needed after (days)')}
                {num('maxConsecutiveDays', 'Max consecutive days')}
                {num('minServiceDays', 'Minimum service (days)')}
              </SimpleGrid>
              <Stack gap="sm" mt="md">
                {sw('allowHalfDay', 'Allow half days')}
                {edit?.eventDays === undefined
                  ? sw(
                      'allowHourly',
                      'Allow by the hour',
                      'Short leave for part of a day. An hour is a fraction of a leave day (Settings › Leave: 8 hours by default, so 1 hour = 0.125 day); unpaid hours are deducted from pay.',
                    )
                  : null}
                {!edit.sandwichPolicy
                  ? sw(
                      'sandwichRule',
                      'Sandwich rule',
                      'Count weekly offs and holidays that fall between leave days, including between this and another leave just before or after it',
                    )
                  : null}
                <Select
                  label="Club with"
                  clearable
                  placeholder="Not clubbed"
                  description="A clubbed type takes the other type's place in the leave order and follows its sandwich rule"
                  value={edit.clubWithId ?? null}
                  onChange={(v) => set('clubWithId', v ?? null)}
                  data={types
                    .filter((x) => x.id !== edit.id && !x.club_with_id && !types.some((y) => y.club_with_id === edit.id && edit.id))
                    .map((x) => ({ value: x.id, label: x.name_en }))}
                />
                {sw('carryForward', 'Carry forward', 'Unused balance moves to the next leave year')}
                {sw('encashable', 'Encashment', 'Unused balance can be paid out at year end and when the employee leaves')}
              </Stack>
            </div>
            {edit.code === 'SUBSTITUTE' ? (
              <div>
                <SectionTitle hint="What an employee earns by working a day, claimed with Add balance on a leave request.">
                  Compensatory leave
                </SectionTitle>
                <SimpleGrid cols={{ base: 1, sm: 2 }}>
                  {num('compFullCredit', 'Days earned for a full day worked', { decimalScale: 2 })}
                  {num('compHalfCredit', 'Days earned for a half day worked', { decimalScale: 2 })}
                  {num('compMonthlyCap', 'Most days added in a month', { decimalScale: 1, description: 'Empty: no limit' })}
                  {num('compMaxPerRequest', 'Most days in one request', { decimalScale: 1, description: 'Empty: no limit' })}
                </SimpleGrid>
                <Stack gap="sm" mt="md">
                  {sw('compWithoutAttendance', 'Allow adding without attendance', 'A day with no attendance record can be claimed')}
                </Stack>
              </div>
            ) : null}
            {edit.encashable || edit.carryForward ? (
              <div>
                <SectionTitle>Year end and leaving</SectionTitle>
                <SimpleGrid cols={{ base: 1, sm: 2 }}>
                  {edit.carryForward
                    ? num('carryForwardCap', 'Most days carried forward', {
                        decimalScale: 1,
                        description: 'Empty: up to the maximum balance',
                      })
                    : null}
                  {edit.encashable
                    ? num('yearEndEncashCap', 'Most days encashed at year end', {
                        decimalScale: 1,
                        description: '0: never paid out at year end. Empty: no limit',
                      })
                    : null}
                  {edit.encashable
                    ? num('separationEncashCap', 'Most days encashed on leaving', {
                        decimalScale: 1,
                        description: 'Retirement or resignation. Empty: no limit',
                      })
                    : null}
                  {edit.encashable && edit.carryForward ? (
                    <Select
                      label="At year end, first"
                      value={edit.yearEndOrder ?? 'carry_first'}
                      onChange={(v) => v && set('yearEndOrder', v)}
                      allowDeselect={false}
                      data={[
                        { value: 'carry_first', label: 'Carry forward' },
                        { value: 'encash_first', label: 'Encash' },
                      ]}
                    />
                  ) : null}
                </SimpleGrid>
              </div>
            ) : null}
            <div>
              <SectionTitle>Days off in and around leave (sandwich policy)</SectionTitle>
              {edit.clubWithId ? (
                <Text size="sm" c="dimmed">
                  Clubbed with {nameOf(edit.clubWithId)}, so it follows that type's sandwich policy.
                </Text>
              ) : (
                <SandwichPolicyEditor
                  value={edit.sandwichPolicy}
                  effective={
                    edit._effective ?? {
                      weeklyOff: { between: { leave: !!edit.sandwichRule, upTo: null } },
                      publicHoliday: { between: { leave: !!edit.sandwichRule, upTo: null } },
                      festivalRules: false,
                    }
                  }
                  recommended={edit._recommended}
                  onChange={(v) => set('sandwichPolicy', v)}
                  others={types.filter((x) => x.id !== edit.id)}
                />
              )}
            </div>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} onClick={save}>
                Save leave type
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
