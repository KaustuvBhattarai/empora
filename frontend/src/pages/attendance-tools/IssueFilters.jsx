import { Button, Group, Select, TextInput } from '@mantine/core';
import { IconBell } from '@tabler/icons-react';
import { useState } from 'react';
import { settings as settingsApi } from '../../api';
import { attendanceTools } from '../../api/attendanceTools';
import { workforce } from '../../api/workforce';
import { EmployeePicker } from '../../components/EmployeePicker';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** The API's name for each filter (the attendance issue filters, as Attendance issues sends them). */
const API_NAME = { branch: 'branchId', department: 'orgUnitId', level: 'level', category: 'workerCategoryId', employee: 'employeeId' };

/** The filters of Rigo's Pre-Payroll Attendance Check, as sent to the API (empty ones left out). */
export const issueQuery = (f) =>
  Object.fromEntries(
    Object.entries(API_NAME)
      .filter(([k]) => f[k])
      .map(([k, api]) => [api, f[k]]),
  );

/** Branch, department, level, worker category and employee. `value` holds them by those names; `onChange` gets a patch. */
export function IssueFilters({ value, onChange }) {
  const branches = useQuery(() => settingsApi.branches().catch(() => null), []);
  const units = useQuery(() => settingsApi.orgUnits().catch(() => null), []);
  const cats = useQuery(() => workforce.categories().catch(() => null), []);
  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const catOpts = (cats.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name_en }));
  const [level, setLevel] = useState(value.level ?? '');
  return (
    <Group gap="sm" align="flex-end" wrap="wrap">
      {branchOpts.length ? (
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          data={branchOpts}
          value={value.branch || null}
          onChange={(v) => onChange({ branch: v ?? '' })}
          w={180}
        />
      ) : null}
      {unitOpts.length ? (
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          data={unitOpts}
          value={value.department || null}
          onChange={(v) => onChange({ department: v ?? '' })}
          w={200}
        />
      ) : null}
      <TextInput
        label="Level"
        placeholder="All levels"
        value={level}
        onChange={(e) => setLevel(e.currentTarget.value)}
        onBlur={() => level.trim() !== (value.level ?? '') && onChange({ level: level.trim() })}
        onKeyDown={(e) => e.key === 'Enter' && onChange({ level: level.trim() })}
        w={120}
      />
      {catOpts.length ? (
        <Select
          label="Worker category"
          placeholder="All categories"
          clearable
          data={catOpts}
          value={value.category || null}
          onChange={(v) => onChange({ category: v ?? '' })}
          w={180}
        />
      ) : null}
      <EmployeePicker
        value={value.employee || null}
        onChange={(v) => onChange({ employee: v ?? '' })}
        placeholder="All employees"
        clearable
        w={220}
      />
    </Group>
  );
}

const REMIND = {
  absent: (n) => `Remind all ${n} ${n === 1 ? 'person' : 'people'}`,
  leave: (n) => `Remind ${n} leave ${n === 1 ? 'approver' : 'approvers'}`,
  time: (n) => `Remind ${n} time ${n === 1 ? 'approver' : 'approvers'}`,
};

/**
 * Rigo's Notify All: one button per list, with how many people it reaches. Each person or approver is reminded at most once
 * a day; those already reminded today are skipped.
 */
export function RemindAll({ kinds, counts, from, to, filters, size = 'xs' }) {
  const [busy, setBusy] = useState(null);
  const send = async (kind) => {
    setBusy(kind);
    try {
      const r = await attendanceTools.nudgeAll(kind, from, to, filters);
      const parts = [r.sent ? `${r.sent} ${r.sent === 1 ? 'reminder' : 'reminders'} sent` : 'No reminders sent'];
      if (r.skipped) parts.push(`${r.skipped} already reminded today`);
      if (r.noSignIn) parts.push(`${r.noSignIn} without a sign-in`);
      (r.sent ? toast.ok : toast.info)(`${parts.join(', ')}.`);
    } catch (e) {
      toast.err(e, 'Reminders not sent');
    } finally {
      setBusy(null);
    }
  };
  return (
    <Group gap="xs">
      {kinds.map((k) => (
        <Button
          key={k}
          size={size}
          variant="light"
          leftSection={<IconBell size={14} stroke={1.6} />}
          disabled={!counts?.[k]}
          loading={busy === k}
          onClick={() => void send(k)}
        >
          {REMIND[k](counts?.[k] ?? 0)}
        </Button>
      ))}
    </Group>
  );
}
