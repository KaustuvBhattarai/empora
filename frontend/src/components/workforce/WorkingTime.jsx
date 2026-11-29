import { Alert, Badge, Button, Group, NumberInput, Select, SimpleGrid, Stack, Switch, Text, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useState } from 'react';
import { settings as settingsApi } from '../../api';
import { workforce } from '../../api/workforce';
import { useAuth } from '../../auth/AuthProvider';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { DataTable } from '../DataTable';
import { StatStrip } from '../Kpi';

export const WORKING_TIME_KIND = {
  rest: 'Rest between shifts',
  consecutive_days: 'Days in a row',
  weekly_rest: 'Weekly day off',
  daily_hours: 'Hours in a day',
  weekly_hours: 'Hours in a week',
  night_transport: 'Night transport',
};
const SETTING = 'workforce.working_time';
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;
const todayIso = () => new Date(Date.now() + 345 * 60_000).toISOString().slice(0, 10);
const plusDays = (iso, n) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);

/** Which limits the checks used: the statutory rule version (when approved) and the company's own policy. */
function Limits({ limits, onEdit }) {
  if (!limits) return null;
  const s = limits.statutory;
  const p = limits.policy ?? {};
  return (
    <Stack gap="xs">
      {limits.statutoryStatus === 'approved' && s ? (
        <Text size="sm" c="dimmed">
          Statutory limits (rule labour.working_time, approved): {s.dailyHours} h a day and {s.weeklyHours} h a week, overtime at most{' '}
          {s.otDayMin / 60} h a day and {s.otWeekMin / 60} h a week, {s.weeklyRestDays} weekly day off.
        </Text>
      ) : (
        <Alert color="gray" variant="light">
          {limits.statutoryStatus === 'pending'
            ? 'The statutory working-time limits wait for a platform administrator to approve them (Payroll setup > Tax & SSF rules), so only the company-policy checks ran.'
            : limits.statutoryStatus === 'invalid'
              ? 'The approved working-time rule has a value Hajiri cannot use (Payroll setup > Tax & SSF rules), so only the company-policy checks ran.'
              : 'There is no approved statutory working-time rule, so only the company-policy checks ran.'}
        </Alert>
      )}
      <Group gap="xs" wrap="wrap">
        <Text size="sm" c="dimmed">
          Company policy: at least {p.minRestHours} h between shifts, at most {p.maxConsecutiveDays} days in a row
          {p.nightTransportCheck
            ? `, night transport for women on shifts beginning from ${p.sunsetFrom} or before ${p.sunriseUntil}`
            : ', night-transport check off'}
          .
        </Text>
        {onEdit ? (
          <Button size="compact-xs" variant="subtle" onClick={onEdit}>
            Change
          </Button>
        ) : null}
      </Group>
    </Stack>
  );
}

/** The working-time warnings of a schedule: counts by kind and one row per warning. Warnings only; nothing is blocked. */
export function WorkingTimeWarnings({ result, onEditPolicy }) {
  if (!result) return null;
  const counts = result.counts ?? result.warningCounts ?? {};
  const limits = result.limits ?? result.workingTime;
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <Stack gap="sm">
      <Text fw={600}>Working-time warnings{total ? ` (${total})` : ''}</Text>
      <Limits limits={limits} onEdit={onEditPolicy} />
      {total ? (
        <>
          <StatStrip
            label="Working-time warnings by kind"
            minWidth={140}
            stats={Object.entries(WORKING_TIME_KIND).map(([k, label]) => ({ key: k, label, value: counts[k] ?? 0 }))}
          />
          {result.truncated || result.warningsTruncated ? (
            <Text size="xs" c="dimmed">
              Only the first {result.warnings.length} are listed.
            </Text>
          ) : null}
          <DataTable
            rows={result.warnings ?? []}
            rowKey={(w) => `${w.employeeId}|${w.kind}|${w.date}|${w.message}`}
            columns={[
              { key: 'who', header: 'Person', render: (w) => `${w.empCode} · ${w.name}` },
              { key: 'date', header: 'From', render: (w) => fmtAd(w.date) },
              {
                key: 'kind',
                header: 'Check',
                render: (w) => (
                  <Badge variant="light" color="yellow" radius="sm">
                    {WORKING_TIME_KIND[w.kind] ?? w.kind}
                  </Badge>
                ),
              },
              { key: 'message', header: 'What', render: (w) => w.message },
              { key: 'basis', header: 'Basis', render: (w) => <Text size="xs">{w.basis}</Text> },
            ]}
          />
        </>
      ) : (
        <Text size="sm" c="dimmed">
          No warnings.
        </Text>
      )}
    </Stack>
  );
}

function PolicyDrawer({ opened, value, onClose, onSaved }) {
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const d = draft ?? value;
  const set = (k, v) => setDraft({ ...d, [k]: v });
  const valid = d && HHMM.test(d.sunsetFrom ?? '') && HHMM.test(d.sunriseUntil ?? '');
  const save = async () => {
    setBusy(true);
    try {
      await settingsApi.put(SETTING, {
        minRestHours: Number(d.minRestHours),
        maxConsecutiveDays: Number(d.maxConsecutiveDays),
        nightTransportCheck: d.nightTransportCheck,
        sunsetFrom: d.sunsetFrom,
        sunriseUntil: d.sunriseUntil,
      });
      toast.ok('Saved.');
      setDraft(null);
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={() => (setDraft(null), onClose())} position="right" size="md" title="Working-time policy">
      {d ? (
        <Stack gap="md">
          <Text size="sm" c="dimmed">
            Company policy, not law: the Labour Act sets no minimum rest between shifts (ILO guidance is at least 11 hours). Set the evening
            and morning times to your site&apos;s sunset and sunrise; the defaults are placeholders to confirm.
          </Text>
          <SimpleGrid cols={2}>
            <NumberInput
              label="Minimum rest between shifts (h)"
              min={0}
              max={24}
              step={0.5}
              decimalScale={1}
              value={d.minRestHours}
              onChange={(v) => set('minRestHours', v)}
            />
            <NumberInput
              label="Most days in a row"
              min={1}
              max={13}
              value={d.maxConsecutiveDays}
              onChange={(v) => set('maxConsecutiveDays', v)}
            />
          </SimpleGrid>
          <Switch
            label="Check night transport for women (Labour Act Sec 33)"
            checked={!!d.nightTransportCheck}
            onChange={(e) => set('nightTransportCheck', e.currentTarget.checked)}
          />
          <SimpleGrid cols={2}>
            <TextInput
              label="Evening from (sunset)"
              placeholder="HH:MM"
              value={d.sunsetFrom ?? ''}
              error={HHMM.test(d.sunsetFrom ?? '') ? null : 'HH:MM'}
              onChange={(e) => set('sunsetFrom', e.currentTarget.value)}
            />
            <TextInput
              label="Morning until (sunrise)"
              placeholder="HH:MM"
              value={d.sunriseUntil ?? ''}
              error={HHMM.test(d.sunriseUntil ?? '') ? null : 'HH:MM'}
              onChange={(e) => set('sunriseUntil', e.currentTarget.value)}
            />
          </SimpleGrid>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => (setDraft(null), onClose())}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy} disabled={!valid}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}

/** The working-time report: the roster as it stands, checked over a date range (at most 62 days). */
export function WorkingTimeReport() {
  const { hasRole } = useAuth();
  const crews = useQuery(() => workforce.crews(), []);
  const [f, setF] = useState(() => ({ from: todayIso(), to: plusDays(todayIso(), 27), crewId: null }));
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      setResult(await workforce.workingTime({ from: f.from, to: f.to, ...(f.crewId ? { crewId: f.crewId } : {}) }));
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed" maw={680}>
        Checks the roster as it stands: rest between shifts, days in a row, the weekly day off, daily and weekly hours against the overtime
        caps, and night transport for women. These are warnings; nothing is blocked.
      </Text>
      <Group align="flex-end" wrap="wrap">
        <DateField label="From" required value={f.from} onChange={(v) => setF((x) => ({ ...x, from: v }))} />
        <DateField label="To" required value={f.to} onChange={(v) => setF((x) => ({ ...x, to: v }))} />
        <Select
          label="Crew"
          placeholder="Everyone active"
          clearable
          miw={220}
          data={(crews.data?.crews ?? []).map((c) => ({ value: c.id, label: `${c.code} · ${c.name}` }))}
          value={f.crewId}
          onChange={(v) => setF((x) => ({ ...x, crewId: v }))}
        />
        <Button onClick={run} loading={busy} disabled={!f.from || !f.to}>
          Check
        </Button>
      </Group>
      {result ? (
        <>
          <Text size="sm">
            {result.people} people checked, {fmtAd(result.from)} to {fmtAd(result.to)}.
          </Text>
          <WorkingTimeWarnings result={result} onEditPolicy={hasRole('hr') ? () => setEditing(true) : undefined} />
        </>
      ) : null}
      <PolicyDrawer
        opened={editing}
        value={result?.limits?.policy}
        onClose={() => setEditing(false)}
        onSaved={() => {
          setEditing(false);
          run();
        }}
      />
    </Stack>
  );
}
