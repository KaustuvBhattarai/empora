import {
  Alert,
  Anchor,
  Box,
  Button,
  Flex,
  Group,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconEye, IconLock, IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi, settings as settingsApi } from '../../api';
import { attendanceTools } from '../../api/attendanceTools';
import { useAuth } from '../../auth/AuthProvider';
import { CompanyLogoField } from '../../components/CompanyLogoField';
import { DataTable } from '../../components/DataTable';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { LateReminderSettings } from '../../components/LateReminderSettings';
import { SecurityPolicySettings } from '../../components/SecurityPolicySettings';
import { addDays, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ConfigSummary } from './ConfigSummary';
import { DirectorySettings } from './DirectorySettings';
import { OrgChartSettings } from './OrgChartSettings';
import { SstSplitSettings } from './SstSplitSettings';
import { TaxOnPaymentSettings } from './TaxOnPaymentSettings';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { TimeTrackingSettings } from '../time/TimeSettings';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from '../../components/form';

const ICON = { size: 16, stroke: 1.6 };

/** One panel of settings with a heading and hairline-separated rows. */
function SettingsSection({ title, description, children }) {
  return (
    <Paper withBorder>
      <Box px="lg" py="md">
        <Text fw={600}>{title}</Text>
        {description ? (
          <Text size="sm" c="dimmed">
            {description}
          </Text>
        ) : null}
      </Box>
      <div>{children}</div>
    </Paper>
  );
}

/** A line of explanation inside a panel: padded and ruled like a row, so it never runs to the panel's edge. */
function SettingNote({ children }) {
  return (
    <Box px="lg" py="md" style={{ borderTop: '1px solid var(--hj-line-soft)' }}>
      <Text size="sm" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
        {children}
      </Text>
    </Box>
  );
}

/** Label and explanation on the left, the control on the right; stacks on small screens. */
function SettingRow({ label, description, children }) {
  return (
    <Flex
      direction={{ base: 'column', sm: 'row' }}
      gap={{ base: 8, sm: 'xl' }}
      justify="space-between"
      align={{ base: 'stretch', sm: 'center' }}
      px="lg"
      py="md"
      style={{ borderTop: '1px solid var(--hj-line-soft)' }}
    >
      <Box style={{ flex: 1, minWidth: 0 }}>
        <Text size="sm" fw={500}>
          {label}
        </Text>
        {description ? (
          <Text size="xs" c="dimmed" mt={2}>
            {description}
          </Text>
        ) : null}
      </Box>
      <Box style={{ flex: 'none' }}>{children}</Box>
    </Flex>
  );
}

/** A value fixed by law, shown read-only with its citation. */
function Locked({ children, cite }) {
  return (
    <Group gap={6} wrap="nowrap">
      <IconLock size={14} stroke={1.6} color="var(--hj-muted)" />
      <div style={{ textAlign: 'right' }}>
        <Text size="sm" fw={500}>
          {children}
        </Text>
        <Text size="xs" c="dimmed">
          {cite}
        </Text>
      </div>
    </Group>
  );
}

/** Controls fill the row on phones (the row stacks) and are wide enough for the longest choice elsewhere (T23). */
const CONTROL_W = { base: '100%', sm: 280 };

function AttendanceRules({ value, onSaved }) {
  const [p, setP] = useState(value);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setP(value), [value]);
  // `fallback` is what the server uses for a key a policy saved before the field existed does not have.
  const n = (k, extra = {}, fallback = 0) => (
    <NumberInput w={CONTROL_W} value={p[k] ?? fallback} onChange={(v) => setP({ ...p, [k]: Number(v) })} {...extra} aria-label={k} />
  );
  // The late penalty is the rule the Late penalties page edits and applies (attendance-tools policy), so this block
  // reads and writes that rule; attendance.policy.latePenalty was never used and is left as stored.
  const extras = useQuery(() => attendanceTools.policy(), []);
  const types = useQuery(() => leaveApi.types(), []);
  const [penalty, setPenalty] = useState(null);
  useEffect(() => {
    if (extras.data) setPenalty(extras.data.policy.latePenalty);
  }, [extras.data]);
  const setPen = (k, v) => setPenalty((x) => x && { ...x, [k]: v });
  const penaltyChanged = !!extras.data && !!penalty && JSON.stringify(penalty) !== JSON.stringify(extras.data.policy.latePenalty);
  const typeNames = (penalty?.leaveTypeIds ?? []).map((id) => (types.data?.types ?? []).find((t) => t.id === id)?.name_en).filter(Boolean);
  return (
    <Stack gap="lg">
      <SettingsSection title="Overtime" description="When extra time beyond the shift counts as overtime.">
        <SettingRow label="Minimum overtime" description="Shorter stays after the shift are ignored.">
          {n('otMinThresholdMin', { min: 0, max: 240, suffix: ' min' })}
        </SettingRow>
        <SettingRow label="Round overtime down to" description="Overtime is rounded down to this step.">
          {n('otRoundingMin', { min: 0, max: 60, suffix: ' min' })}
        </SettingRow>
        <SettingRow label="Require manager pre-approval" description="Overtime without approval is not paid.">
          <Switch
            checked={!!p.requirePreapproval}
            onChange={(e) => setP({ ...p, requirePreapproval: e.currentTarget.checked })}
            aria-label="Require manager pre-approval"
          />
        </SettingRow>
        <SettingRow
          label="Most overtime in a day"
          description="At most 240 minutes (4 hours), Labour Act Sec 30(1). A lower figure is the company's own limit."
        >
          {n('otCapDayMin', { min: 0, max: 240, suffix: ' min' }, 240)}
        </SettingRow>
        <SettingRow
          label="Most overtime in a week"
          description="At most 1,440 minutes (24 hours), Labour Act Sec 30(1). Requests that would go above it are refused."
        >
          {n('otCapWeekMin', { min: 0, max: 1440, suffix: ' min' }, 1440)}
        </SettingRow>
        <SettingRow
          label="Overtime can be requested for the last"
          description="How far back employees may ask for overtime themselves. Attendance admins can enter older days."
        >
          {n('otPastDatedDays', { min: 0, max: 90, suffix: ' days' }, 7)}
        </SettingRow>
        <SettingRow
          label="Allowances can be requested for the last"
          description="How far back employees may ask for an allowance themselves. Leave empty for no limit. Payroll staff can enter older days."
        >
          <NumberInput
            w={CONTROL_W}
            min={0}
            max={90}
            suffix=" days"
            placeholder="No limit"
            value={p.allowancePastDatedDays ?? ''}
            onChange={(v) => setP({ ...p, allowancePastDatedDays: v === '' || v === null ? null : Number(v) })}
            aria-label="allowancePastDatedDays"
          />
        </SettingRow>
        <SettingRow label="Overtime pay">
          <Locked cite="Labour Act Sec 31(1)">1.5 times basic</Locked>
        </SettingRow>
      </SettingsSection>

      <SettingsSection title="Holidays and night work">
        <SettingRow
          label="Work on a public holiday"
          description="What approved overtime on a public holiday earns. Substitute leave is credited when the overtime is approved; with the employee's choice, it is paid unless the employee takes it as leave before payroll is calculated. Work on a weekly off is overtime."
        >
          <Select
            w={CONTROL_W}
            value={String(p.holidayWork ?? 'substitute_leave')}
            onChange={(v) => v && setP({ ...p, holidayWork: v })}
            allowDeselect={false}
            aria-label="Work on a public holiday"
            data={[
              { value: 'substitute_leave', label: 'Substitute leave (Sec 42)' },
              { value: 'pay', label: '1.5 times pay' },
              { value: 'employee_choice', label: "Employee's choice" },
            ]}
          />
        </SettingRow>
        <SettingRow
          label="Night work premium"
          description="Pay extra for hours worked between 22:00 and 04:00. Company policy, not statutory."
        >
          <Switch
            checked={!!p.nightWindowEnabled}
            onChange={(e) => setP({ ...p, nightWindowEnabled: e.currentTarget.checked })}
            aria-label="Night work premium"
          />
        </SettingRow>
        <SettingRow label="Night premium rate" description="Added to the hourly rate, for example 0.25 for 25% extra.">
          {n('nightPremiumRate', { min: 0, max: 1, step: 0.05, decimalScale: 2 })}
        </SettingRow>
      </SettingsSection>

      <SettingsSection title="Missing punches and corrections">
        <SettingRow
          label="Auto clock-out"
          description="If nobody clocks out, close the day this long after shift end and flag it as a missing punch. 0 turns it off."
        >
          {n('autoClockOutAfterMin', { min: 0, max: 720, suffix: ' min' })}
        </SettingRow>
        <SettingRow label="Correction window" description="How far back employees can request an attendance correction.">
          {n('regularisationBackdateDays', { min: 0, max: 90, suffix: ' days' })}
        </SettingRow>
        <SettingRow label="Corrections per month" description="Maximum attendance corrections an employee can request each month.">
          {n('regularisationMonthlyCap', { min: 0, max: 31 })}
        </SettingRow>
      </SettingsSection>

      <SettingsSection
        title="Check-in channels"
        description="Where people can clock in from. A branch (Org structure) or a person (Attendance tools, Attendance rules) can set their own, which wins over this."
      >
        <SettingRow label="Clock in from the app on a phone" description="Mobile check-in.">
          <Switch
            checked={p.mobileClockIn !== false}
            onChange={(e) => setP({ ...p, mobileClockIn: e.currentTarget.checked })}
            aria-label="Clock in from the app on a phone"
          />
        </SettingRow>
        <SettingRow label="Clock in from a web browser" description="Web check-in. Terminal and kiosk punches are not affected.">
          <Switch
            checked={p.webClockIn !== false}
            onChange={(e) => setP({ ...p, webClockIn: e.currentTarget.checked })}
            aria-label="Clock in from a web browser"
          />
        </SettingRow>
      </SettingsSection>

      <SettingsSection title="Work from home">
        <SettingRow
          label="Photo at clock-in"
          description="Ask for a quick photo when someone clocks in from home. Managers and HR see it under Attendance, Work from home."
        >
          <Switch
            checked={p.wfhPhotoRequired !== false}
            onChange={(e) => setP({ ...p, wfhPhotoRequired: e.currentTarget.checked })}
            aria-label="Photo at clock-in"
          />
        </SettingRow>
        <SettingRow label="Keep photos for" description="Photos are deleted automatically after this many days.">
          {n('wfhPhotoRetentionDays', { min: 7, max: 365, suffix: ' days' })}
        </SettingRow>
      </SettingsSection>

      <SettingsSection
        title="Late penalty"
        description="Repeated late arrivals in a month cost leave, or pay when no leave is left (Sec 38(e)). HR reviews and applies each month's penalties on the Late penalties page."
      >
        {penalty ? (
          <>
            <SettingRow label="Apply late penalty">
              <Switch
                checked={!!penalty.enabled}
                onChange={(e) => setPen('enabled', e.currentTarget.checked)}
                aria-label="Apply late penalty"
              />
            </SettingRow>
            <SettingRow label="Late arrivals per penalty" description="Every this many late days in a month costs one penalty.">
              <NumberInput
                w={CONTROL_W}
                value={Number(penalty.lateCount)}
                onChange={(v) => setPen('lateCount', Number(v) || 1)}
                min={1}
                max={31}
                disabled={!penalty.enabled}
                aria-label="Late arrivals per penalty"
              />
            </SettingRow>
            <SettingRow label="Penalty" description="Days of leave (or pay, when no leave is left) each penalty costs.">
              <NumberInput
                w={CONTROL_W}
                value={Number(penalty.penaltyDays)}
                onChange={(v) => setPen('penaltyDays', Number(v) || 0.25)}
                min={0.25}
                max={5}
                step={0.25}
                decimalScale={2}
                suffix=" day(s)"
                disabled={!penalty.enabled}
                aria-label="Penalty"
              />
            </SettingRow>
            <SettingNote>
              A day counts as late from {penalty.minLateMinutes} min after the grace time;{' '}
              {typeNames.length
                ? `penalty days come from ${typeNames.join(', ')}, then are unpaid.`
                : 'no leave type is chosen, so penalty days are unpaid.'}{' '}
              Choose the leave types and run the monthly penalties on the{' '}
              <Anchor component={Link} to="/attendance/penalties" size="sm">
                Late penalties page
              </Anchor>
              .
            </SettingNote>
          </>
        ) : (
          <SettingNote>{extras.error ? 'The late penalty rule could not be loaded.' : 'Loading the late penalty rule…'}</SettingNote>
        )}
      </SettingsSection>

      {preview ? (
        <Alert variant="light" color="blue" title="Effect on the last 30 days">
          {preview}
        </Alert>
      ) : null}
      <Group justify="flex-end">
        <Button
          variant="default"
          leftSection={<IconEye {...ICON} />}
          loading={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const r = await settingsApi.previewAttendance(p, addDays(todayNpt(), -30), todayNpt());
              setPreview(`${r.summary} ${r.affectedEmployees} of ${r.employees} employees would change.`);
            } catch (e) {
              toast.err(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Preview impact
        </Button>
        <Button
          loading={busy}
          onClick={async () => {
            setBusy(true);
            try {
              if (penaltyChanged) {
                const r = await attendanceTools.savePolicy({ ...extras.data.policy, latePenalty: penalty });
                extras.setData(r);
              }
              await settingsApi.put('attendance.policy', p);
              toast.ok('Attendance rules saved. They apply to future recalculations.');
              onSaved();
            } catch (e) {
              toast.err(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Save rules
        </Button>
      </Group>
    </Stack>
  );
}

/**
 * A settings form for one key. A field marked `safeguard` (a four-eyes control such as a separate payroll approver)
 * can be changed only by an administrator, and switching it off needs a reason, which is recorded and sent to the
 * other administrators.
 */
/** The company's own logo (AD-26): the same field as Group > Companies; saving keeps the rest of the profile. */
function CompanyLogoSettings({ value, onSaved }) {
  const { hasRole } = useAuth();
  const [busy, setBusy] = useState(false);
  const save = async (logo) => {
    setBusy(true);
    try {
      const body = {};
      for (const [k, v] of Object.entries({ ...value, ...logo })) if (v !== '' && v !== undefined) body[k] = v;
      await settingsApi.put('company.profile', body);
      toast.ok(logo.logoDataUrl ? 'Logo saved.' : 'Logo removed.');
      onSaved();
    } catch (ex) {
      toast.err(ex);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="xs" mb="lg">
      <CompanyLogoField value={value} onChange={save} disabled={busy || !hasRole('admin', 'hr')} />
    </Stack>
  );
}

function GenericSettings({ settingKey, title, description, value, fields, onSaved }) {
  const { hasRole } = useAuth();
  const isAdmin = hasRole('admin');
  const [p, setP] = useState(value);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setP(value);
    setReason('');
  }, [value]);
  const offNow = fields.filter((f) => f.safeguard && value?.[f.key] === false);
  const turningOff = fields.filter((f) => f.safeguard && value?.[f.key] !== false && p[f.key] === false);
  const fb = useFormFeedback();
  const dirty = JSON.stringify(p ?? {}) !== JSON.stringify(value ?? {});
  const change = (key, v) => {
    setP({ ...p, [key]: v });
    fb.clear(key);
  };
  const save = async () => {
    setBusy(true);
    try {
      const body = {};
      for (const [k, v] of Object.entries(p)) if (v !== '' && v !== undefined) body[k] = v;
      if (turningOff.length) body.reason = reason.trim();
      await settingsApi.put(settingKey, body);
      toast.ok('Settings saved.');
      onSaved();
    } finally {
      setBusy(false);
    }
  };
  const control = (f) => {
    if (f.type === 'boolean')
      return (
        <Switch
          checked={!!(p[f.key] ?? f.default)}
          disabled={!!f.safeguard && !isAdmin}
          onChange={(e) => change(f.key, e.currentTarget.checked)}
          aria-label={f.label}
          error={fb.errors[f.key]}
        />
      );
    if (f.type === 'number')
      return (
        <NumberInput
          w={CONTROL_W}
          value={p[f.key] ?? f.default ?? 0}
          onChange={(v) => change(f.key, Number(v))}
          {...(f.min !== undefined ? { min: f.min } : {})}
          {...(f.decimals ? { decimalScale: f.decimals } : {})}
          aria-label={f.label}
          error={fb.errors[f.key]}
          {...(f.suffix ? { suffix: f.suffix } : {})}
        />
      );
    if (f.type === 'lines')
      // A list of short text lines, one per row (blank rows are dropped when saved).
      return (
        <Textarea
          w={{ base: '100%', sm: 280 }}
          autosize
          minRows={2}
          maxRows={8}
          value={(p[f.key] ?? f.default ?? []).join('\n')}
          onChange={(e) => change(f.key, e.currentTarget.value.split('\n').slice(0, f.maxLines ?? 8))}
          aria-label={f.label}
          error={fb.errors[f.key]}
        />
      );
    if (f.type === 'select')
      return (
        <Select
          w={CONTROL_W}
          value={String(p[f.key] ?? f.default ?? '')}
          onChange={(v) => v && change(f.key, v)}
          data={f.options ?? []}
          allowDeselect={false}
          aria-label={f.label}
          error={fb.errors[f.key]}
        />
      );
    return (
      <TextInput
        w={{ base: '100%', sm: 280 }}
        value={String(p[f.key] ?? '')}
        onChange={(e) => change(f.key, e.currentTarget.value)}
        aria-label={f.label}
        error={fb.errors[f.key]}
      />
    );
  };
  return (
    <FormShell
      feedback={fb}
      gap="lg"
      aria-label={title}
      validate={() => ({
        reason: turningOff.length > 0 && reason.trim().length < 10 ? 'Give a reason of at least 10 characters' : null,
      })}
      onSubmit={save}
    >
      <UnsavedChangesGuard
        when={dirty && !fb.submitting}
        message={`Your changes to ${title.toLowerCase()} settings have not been saved.`}
      />
      {offNow.map((f) => (
        <Alert key={f.key} color="orange" variant="light" title={`${f.label}: off`}>
          {f.offWarning ?? 'This four-eyes safeguard is switched off.'}{' '}
          {isAdmin ? 'Switch it back on below.' : 'Only an administrator can switch it back on.'}
        </Alert>
      ))}
      <SettingsSection title={title} {...(description ? { description } : {})}>
        {fields.map((f) => (
          <SettingRow
            key={f.key}
            label={f.label}
            {...(f.hint || (f.safeguard && !isAdmin)
              ? {
                  description: [f.hint, f.safeguard && !isAdmin ? 'Only an administrator can change this.' : null]
                    .filter(Boolean)
                    .join(' '),
                }
              : {})}
          >
            {control(f)}
          </SettingRow>
        ))}
        {turningOff.length ? (
          <TextInput
            mt="md"
            label={`Why switch off ${turningOff.map((f) => f.label.toLowerCase()).join(' and ')}?`}
            description="Required. The reason is recorded in the audit log and sent to the other administrators."
            required
            value={reason}
            onChange={(e) => {
              setReason(e.currentTarget.value);
              fb.clear('reason');
            }}
            error={fb.errors.reason}
          />
        ) : null}
      </SettingsSection>
      <FormError feedback={fb} title="Settings not saved" />
      <Group justify="flex-end">
        <Button type="submit" loading={busy}>
          Save changes
        </Button>
      </Group>
    </FormShell>
  );
}

export default function SettingsPage() {
  const q = useQuery(() => settingsApi.all(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [bCode, setBCode] = useState('');
  const [bName, setBName] = useState('');
  const [uCode, setUCode] = useState('');
  const [uName, setUName] = useState('');
  const [uKind, setUKind] = useState('department');
  const val = (k) => q.data?.settings.find((s) => s.key === k)?.value ?? {};
  const reload = () => void q.reload();
  // `?tab=payroll` opens a tab directly (for example from a pay run's pre-flight).
  const [{ tab }, setTab] = useUrlFilters({ tab: 'attendance' });
  return (
    <Stack gap="lg">
      <PageHeader
        title="Attendance rules"
        subtitle="How attendance, leave and pay are calculated. Values fixed by law are locked with their citation, and closed payroll periods are never recalculated."
      />
      <Tabs value={tab} onChange={(v) => v && setTab({ tab: v })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="attendance">Attendance</Tabs.Tab>
          <Tabs.Tab value="leave">Leave</Tabs.Tab>
          <Tabs.Tab value="payroll">Payroll</Tabs.Tab>
          <Tabs.Tab value="time">Time tracking</Tabs.Tab>
          <Tabs.Tab value="notify">Notifications</Tabs.Tab>
          <Tabs.Tab value="company">Company</Tabs.Tab>
          <Tabs.Tab value="directory">Directory</Tabs.Tab>
          <Tabs.Tab value="org">Branches and units</Tabs.Tab>
          <Tabs.Tab value="security">Security</Tabs.Tab>
          <Tabs.Tab value="summary">Summary</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="attendance" pt="lg">
          {q.data ? <AttendanceRules value={val('attendance.policy')} onSaved={reload} /> : null}
        </Tabs.Panel>
        <Tabs.Panel value="leave" pt="lg">
          {q.data ? (
            <GenericSettings
              settingKey="leave.policy"
              title="Leave"
              description="Defaults that apply to every leave type unless the type overrides them."
              value={val('leave.policy')}
              onSaved={reload}
              fields={[
                {
                  key: 'leaveYear',
                  label: 'Leave year',
                  type: 'select',
                  hint: 'When balances reset and carry forward.',
                  options: [
                    { value: 'fiscal', label: 'Fiscal year' },
                    { value: 'anniversary', label: 'Joining anniversary' },
                  ],
                },
                {
                  key: 'sandwichRule',
                  label: 'Sandwich rule by default',
                  type: 'boolean',
                  hint: 'Count weekly offs and holidays between leave days.',
                },
                {
                  key: 'probationRestriction',
                  label: 'No paid company leave during probation',
                  type: 'boolean',
                  hint: 'Statutory leave is still allowed.',
                },
                {
                  key: 'maxContinuousDays',
                  label: 'Max continuous days',
                  type: 'number',
                  hint: 'Longest single leave request.',
                  suffix: ' days',
                },
                {
                  key: 'hourlyEnabled',
                  label: 'Hourly leave',
                  type: 'boolean',
                  default: true,
                  hint: 'Leave for part of a day. Each leave type must also allow it (Leave types › Allow by the hour). Balances may then show decimals.',
                },
                {
                  key: 'hoursPerDay',
                  label: 'Hours in a leave day',
                  type: 'number',
                  default: 8,
                  min: 1,
                  decimals: 2,
                  hint: 'One hour of leave is 1/8 of a day (0.125) with 8.',
                  suffix: ' hours',
                },
                {
                  key: 'hourlyMaxHours',
                  label: 'Longest hourly leave',
                  type: 'number',
                  default: 2,
                  min: 0,
                  decimals: 2,
                  hint: 'Per request; longer needs a half or full day. 0 for no limit.',
                  suffix: ' hours',
                },
                {
                  key: 'hourlyMinMinutes',
                  label: 'Shortest hourly leave',
                  type: 'number',
                  default: 30,
                  min: 0,
                  suffix: ' minutes',
                },
                {
                  key: 'hourlyStepMinutes',
                  label: 'Minute steps',
                  type: 'number',
                  default: 0,
                  min: 0,
                  hint: 'Hourly leave in steps of this many minutes, for example 15 or 30. 0 for any minute.',
                  suffix: ' minutes',
                },
                {
                  key: 'hourlyShiftWorkers',
                  label: 'Hourly leave on rostered shifts',
                  type: 'boolean',
                  default: false,
                  hint: 'Whether people on a roster (shift schedule) can take leave by the hour.',
                },
              ]}
            />
          ) : null}
        </Tabs.Panel>
        <Tabs.Panel value="payroll" pt="lg">
          {q.data ? (
            <GenericSettings
              settingKey="payroll.policy"
              title="Payroll"
              description="How salaries are prorated, rounded and approved."
              value={val('payroll.policy')}
              onSaved={reload}
              fields={[
                {
                  key: 'prorationBasis',
                  label: 'Proration basis',
                  type: 'select',
                  hint: 'Default: calendar days of the Nepali month (29 to 32).',
                  options: [
                    { value: 'bs_calendar_days', label: 'Calendar days' },
                    { value: 'fixed_30', label: 'Fixed 30 days' },
                    { value: '26_day', label: '26 working days' },
                  ],
                },
                {
                  key: 'hourlyDivisor',
                  label: 'Hours in a month for OT calculation',
                  type: 'number',
                  hint: 'The overtime hourly rate is basic ÷ these hours. Default 208 (26 × 8); up to 504. A basic of 30,000 gives 144.23 an hour at 208 and 59.52 at 504.',
                },
                { key: 'payDay', label: 'Pay day', type: 'number', hint: 'Day of the Nepali month salaries are paid.' },
                {
                  key: 'rounding',
                  label: 'Round off salary calculation to whole numbers',
                  type: 'select',
                  hint: 'On: net pay, tax and contributions to the nearest rupee. Off: exact to the paisa.',
                  options: [
                    { value: 'half_up_rupee', label: 'On' },
                    { value: 'paisa', label: 'Off' },
                  ],
                },
                {
                  key: 'separateApprover',
                  label: 'A different HR user approves',
                  type: 'boolean',
                  safeguard: true,
                  hint: 'Whoever creates, calculates, reviews or adds inputs to a pay run cannot also approve it.',
                  offWarning: 'One person can prepare and approve the same pay run.',
                },
                {
                  key: 'publishOnLock',
                  label: 'Publish payslips when a run is locked',
                  type: 'boolean',
                  hint: 'Otherwise HR publishes them from the pay run when ready.',
                },
                {
                  key: 'ssfPresentation',
                  label: "Employer's SSF on payslips",
                  type: 'select',
                  default: 'employer_outside',
                  hint: 'Only how payslips and the salary sheet show it. Net pay, taxable pay, tax and the SSF sheet are the same either way.',
                  options: [
                    { value: 'in_gross', label: 'In gross pay, with a 31% SSF deduction' },
                    { value: 'employer_outside', label: 'Outside gross, as an employer contribution' },
                  ],
                },
                {
                  key: 'stoppedPay',
                  label: 'Stopped pay when pay resumes',
                  type: 'select',
                  default: 'not_paid',
                  options: [
                    { value: 'not_paid', label: 'Not paid back' },
                    { value: 'paid_on_resume', label: 'Paid back in the next pay run' },
                  ],
                  hint: 'Whether the days a stop held back are paid once pay resumes. Paid back, they come as arrears in the next regular pay run.',
                },
                {
                  key: 'stepSignOff',
                  label: 'Sign off each pay run step',
                  type: 'boolean',
                  hint: 'Pre-flight, Inputs and Calculate & review are each marked as done before the run is marked reviewed.',
                },
                {
                  key: 'encashmentDivisor',
                  label: 'Leave encashment divisor',
                  type: 'select',
                  default: 'bs_days',
                  hint: 'Encashed leave pays days × basic salary ÷ this number, at year end and when someone leaves.',
                  options: [
                    { value: 'bs_days', label: 'Days in the month' },
                    { value: 'fixed_30', label: 'Fixed 30 days' },
                  ],
                },
                {
                  key: 'unscheduledDays',
                  label: 'Working days with no shift',
                  type: 'select',
                  default: 'undecided',
                  hint: 'Days with no shift, roster or shift assignment. Until you choose, pay runs stop at pre-flight while there are any. Payroll > Employees without a shift lists them.',
                  options: [
                    { value: 'undecided', label: 'Not decided yet (pre-flight stops)' },
                    { value: 'paid', label: 'Paid as worked' },
                    { value: 'unpaid', label: 'Not paid (deducted)' },
                  ],
                },
                {
                  key: 'dailyWageDays',
                  label: 'Days a daily wage pays',
                  type: 'select',
                  default: 'paid_days',
                  hint: 'For people on a daily wage. A default for your company to confirm.',
                  options: [
                    { value: 'paid_days', label: 'Paid days, weekly offs and holidays included' },
                    { value: 'worked_days', label: 'Days worked only' },
                  ],
                },
                {
                  key: 'dailyWageHours',
                  label: 'Hours in a wage day',
                  type: 'number',
                  suffix: 'h',
                  hint: "Turns a daily wage into an hourly rate for overtime, and an hourly wage into a day's pay. Default 8.",
                },
                {
                  key: 'sheetFooter',
                  label: 'Salary sheet footer',
                  type: 'lines',
                  default: ['Prepared by', 'Checked by', 'Approved by'],
                  maxLines: 8,
                  hint: 'Lines printed under the salary sheet for signatures, one per row (up to 8).',
                },
                {
                  key: 'sheetFooterLayout',
                  label: 'Footer lines',
                  type: 'select',
                  default: 'row',
                  options: [
                    { value: 'row', label: 'Left to right' },
                    { value: 'column', label: 'Top to bottom' },
                  ],
                },
                {
                  key: 'femaleRebateAll',
                  label: 'Female rebate for all female employees',
                  type: 'boolean',
                  default: false,
                  hint: 'The 10% tax rebate for every woman paid only a salary, couple filers too. Off: a woman filing as a couple gets none.',
                },
                {
                  key: 'allowNegativeNet',
                  label: 'Allow negative net salary',
                  type: 'boolean',
                  default: false,
                  hint: 'On: deductions, tax and loan instalments are taken in full, even when they come to more than the pay. Off: each is cut to the pay left, so net pay is never below zero.',
                },
                {
                  key: 'addOnTaxRecovery',
                  label: 'Income tax on add-on pay runs',
                  type: 'select',
                  default: 'distribute',
                  hint: 'Bonus, arrears, off-cycle and supplementary runs withhold only the tax their pay causes. A run can choose otherwise when it is created.',
                  options: [
                    { value: 'distribute', label: 'Distribute now and remaining months' },
                    { value: 'full', label: 'Recover in full now' },
                  ],
                },
              ]}
            />
          ) : null}
          <SstSplitSettings />
          <TaxOnPaymentSettings />
        </Tabs.Panel>
        <Tabs.Panel value="time" pt="lg">
          <TimeTrackingSettings />
        </Tabs.Panel>
        <Tabs.Panel value="notify" pt="lg">
          {q.data ? (
            <Stack gap="lg">
              <GenericSettings
                settingKey="notifications.policy"
                title="Notifications"
                description="When reminders and digests go out."
                value={val('notifications.policy')}
                onSaved={reload}
                fields={[
                  {
                    key: 'quietHoursStart',
                    label: 'Quiet hours start',
                    type: 'text',
                    hint: 'HH:MM. No push notifications during quiet hours.',
                  },
                  { key: 'quietHoursEnd', label: 'Quiet hours end', type: 'text', hint: 'HH:MM' },
                  {
                    key: 'slaHours',
                    label: 'Remind approvers after',
                    type: 'number',
                    hint: 'Pending requests trigger a reminder after this long.',
                    suffix: ' h',
                  },
                  { key: 'escalationHours', label: 'Escalate to HR after', type: 'number', suffix: ' h' },
                  { key: 'digestTime', label: 'Manager digest time', type: 'text', hint: 'HH:MM. Daily summary sent to managers.' },
                ]}
              />
              <LateReminderSettings value={val('notifications.policy')} onSaved={reload} />
            </Stack>
          ) : null}
        </Tabs.Panel>
        <Tabs.Panel value="company" pt="lg">
          {q.data ? <CompanyLogoSettings value={val('company.profile')} onSaved={reload} /> : null}
          {q.data ? (
            <GenericSettings
              settingKey="company.profile"
              title="Company"
              description="Shown on payslips and statutory reports."
              value={val('company.profile')}
              onSaved={reload}
              fields={[
                { key: 'nameEn', label: 'Company name', type: 'text' },
                { key: 'shortName', label: 'Short name', type: 'text' },
                { key: 'address', label: 'Address', type: 'text' },
                { key: 'addressLine2', label: 'Address line 2', type: 'text' },
                { key: 'city', label: 'City', type: 'text' },
                { key: 'district', label: 'District', type: 'text' },
                { key: 'province', label: 'Province', type: 'text' },
                { key: 'phone', label: 'Phone', type: 'text' },
                { key: 'email', label: 'E-mail', type: 'text' },
                { key: 'website', label: 'Website', type: 'text' },
                { key: 'pan', label: 'Company PAN', type: 'text', hint: 'Permanent account number from the Inland Revenue Department.' },
                {
                  key: 'registrationNo',
                  label: 'Registration number',
                  type: 'text',
                  hint: 'Company registration number, printed on certificates.',
                },
                { key: 'taxOffice', label: 'Tax office', type: 'text' },
                { key: 'ssfEmployerId', label: 'SSF employer ID', type: 'text', hint: 'Social Security Fund registration number.' },
                {
                  key: 'empCodePrefix',
                  label: 'Employee code prefix',
                  type: 'text',
                  hint: 'Adding an employee offers this prefix followed by the next number. Leave empty to turn numbering off.',
                },
                { key: 'empCodeNext', label: 'Next employee number', type: 'number', min: 1, default: 1 },
                {
                  key: 'empCodePad',
                  label: 'Digits in the number',
                  type: 'number',
                  min: 0,
                  default: 0,
                  hint: 'Zeros are added in front: 4 gives 0042.',
                },
              ]}
            />
          ) : null}
        </Tabs.Panel>
        <Tabs.Panel value="summary" pt="lg">
          <ConfigSummary />
        </Tabs.Panel>
        <Tabs.Panel value="directory" pt="lg">
          {q.data ? (
            <Stack gap={40}>
              <DirectorySettings value={val('people.directory')} onSaved={reload} />
              <OrgChartSettings value={val('people.orgChart')} onSaved={reload} />
            </Stack>
          ) : null}
        </Tabs.Panel>
        <Tabs.Panel value="security" pt="lg">
          {q.data ? <SecurityPolicySettings value={val('security.policy')} onSaved={reload} /> : null}
        </Tabs.Panel>
        <Tabs.Panel value="org" pt="lg">
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
            <Stack gap="sm">
              <SectionTitle hint="Offices and sites employees belong to.">Branches</SectionTitle>
              <DataTable
                rows={branches.data?.branches ?? []}
                rowKey={(b) => b.id}
                loading={branches.loading}
                error={branches.error}
                emptyTitle="No branches yet"
                emptyHint="Add your first branch below."
                maxHeight={300}
                columns={[
                  {
                    key: 'name_en',
                    header: 'Name',
                    render: (b) => (
                      <Text size="sm" fw={500}>
                        {b.name_en}
                      </Text>
                    ),
                  },
                  {
                    key: 'code',
                    header: 'Code',
                    render: (b) => (
                      <Text size="sm" c="dimmed" ff="monospace">
                        {b.code}
                      </Text>
                    ),
                  },
                ]}
              />
              <Group gap="xs" wrap="wrap">
                <TextInput
                  placeholder="Code"
                  aria-label="Branch code"
                  value={bCode}
                  onChange={(e) => setBCode(e.currentTarget.value.toUpperCase())}
                  w={100}
                />
                <TextInput
                  placeholder="Branch name"
                  aria-label="Branch name"
                  value={bName}
                  onChange={(e) => setBName(e.currentTarget.value)}
                  style={{ flex: 1, minWidth: 140 }}
                />
                <Button
                  variant="default"
                  leftSection={<IconPlus {...ICON} />}
                  disabled={!bCode || !bName}
                  onClick={async () => {
                    try {
                      await settingsApi.createBranch({ code: bCode, nameEn: bName });
                      setBCode('');
                      setBName('');
                      await branches.reload();
                    } catch (e) {
                      toast.err(e);
                    }
                  }}
                >
                  Add branch
                </Button>
              </Group>
            </Stack>
            <Stack gap="sm">
              <SectionTitle hint="Used for approvals, reports and filters.">Departments and teams</SectionTitle>
              <DataTable
                rows={units.data?.orgUnits ?? []}
                rowKey={(u) => u.id}
                loading={units.loading}
                error={units.error}
                emptyTitle="No departments or teams yet"
                emptyHint="Add one below."
                maxHeight={300}
                columns={[
                  {
                    key: 'name_en',
                    header: 'Name',
                    render: (u) => (
                      <Text size="sm" fw={500}>
                        {u.name_en}
                      </Text>
                    ),
                  },
                  {
                    key: 'code',
                    header: 'Code',
                    render: (u) => (
                      <Text size="sm" c="dimmed" ff="monospace">
                        {u.code}
                      </Text>
                    ),
                  },
                  {
                    key: 'kind',
                    header: 'Kind',
                    render: (u) => (
                      <Text size="sm" c="dimmed">
                        {u.kind === 'team' ? 'Team' : 'Department'}
                      </Text>
                    ),
                  },
                ]}
              />
              <Group gap="xs" wrap="wrap">
                <Select
                  value={uKind}
                  onChange={(v) => v && setUKind(v)}
                  aria-label="Kind"
                  data={[
                    { value: 'department', label: 'Department' },
                    { value: 'team', label: 'Team' },
                  ]}
                  allowDeselect={false}
                  w={130}
                />
                <TextInput
                  placeholder="Code"
                  aria-label="Unit code"
                  value={uCode}
                  onChange={(e) => setUCode(e.currentTarget.value.toUpperCase())}
                  w={100}
                />
                <TextInput
                  placeholder="Name"
                  aria-label="Unit name"
                  value={uName}
                  onChange={(e) => setUName(e.currentTarget.value)}
                  style={{ flex: 1, minWidth: 140 }}
                />
                <Button
                  variant="default"
                  leftSection={<IconPlus {...ICON} />}
                  disabled={!uCode || !uName}
                  onClick={async () => {
                    try {
                      await settingsApi.createOrgUnit({ kind: uKind, code: uCode, nameEn: uName });
                      setUCode('');
                      setUName('');
                      await units.reload();
                    } catch (e) {
                      toast.err(e);
                    }
                  }}
                >
                  Add
                </Button>
              </Group>
            </Stack>
          </SimpleGrid>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
