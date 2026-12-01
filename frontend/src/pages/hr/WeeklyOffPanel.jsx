import { Button, FileButton, Group, Modal, Paper, Select, Stack, Switch, Text, TextInput } from '@mantine/core';
import { IconDownload, IconPlus, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { settings } from '../../api';
import { weeklyOff } from '../../api/weeklyOff';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SectionTitle } from '../../components/PageHeader';
import { dualDate, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { parseWeeklyOffCsv, WEEKDAYS } from '../../lib/weeklyOffCsv';
import { DAY_STATES, dayNamesWithHalves, dayState, setDayState } from '../../lib/weeklyOffHalf';

const ICON = { size: 16, stroke: 1.6 };

/** One line per weekday (0 = Sunday ... 6 = Saturday): a working day, a day off, or a half day off (first or second half). */
function DayStates({ rule, onChange }) {
  return (
    <Stack gap={6}>
      {WEEKDAYS.map((n, i) => (
        <Group key={n} justify="space-between" wrap="nowrap" gap="sm">
          <Text size="sm">{n}</Text>
          <Select
            size="xs"
            w={220}
            allowDeselect={false}
            aria-label={`${n}: working day, day off or half day off`}
            data={DAY_STATES}
            value={dayState(rule.days, rule.halfDays, i)}
            onChange={(v) => onChange({ ...rule, ...setDayState(rule.days, rule.halfDays, i, v) })}
          />
        </Group>
      ))}
    </Stack>
  );
}

/**
 * Weekly off (Rigo's Weekly Off Days and Employee Weekly Off): the company's rule with its history, then the people with a
 * different weekly off. A change takes effect from its date; earlier days stay as they were.
 */
export function WeeklyOffPanel() {
  const company = useQuery(() => weeklyOff.company(), []);
  const [history, setHistory] = useState(false);
  const [branchId, setBranchId] = useState(null);
  const filters = { ...(branchId ? { branchId } : {}), ...(history ? { history: true } : {}) };
  const people = useQuery(() => weeklyOff.employees(filters), [branchId, history]);
  const branches = useQuery(() => settings.branches().catch(() => null), []);
  const [rule, setRule] = useState(null);
  const [own, setOwn] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const today = todayNpt();
  const reload = () => Promise.all([company.reload(), people.reload()]);
  const saveCompany = async () => {
    setBusy(true);
    try {
      await weeklyOff.setCompany({
        effectiveFrom: rule.effectiveFrom,
        days: rule.days,
        halfDays: rule.halfDays,
        note: rule.note || undefined,
      });
      toast.ok('Weekly off saved. Days from that date are being recalculated; days locked by payroll stay as they are.');
      setRule(null);
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const saveOwn = async () => {
    setBusy(true);
    try {
      await weeklyOff.setEmployee({
        employeeId: own.employeeId,
        effectiveFrom: own.effectiveFrom,
        days: own.days,
        halfDays: own.halfDays,
        note: own.note || undefined,
      });
      toast.ok('Weekly off changed from that date.');
      setOwn(null);
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    try {
      if (del.kind === 'company') await weeklyOff.removeCompanyRule(del.id);
      else await weeklyOff.removeEmployeeRule(del.id);
      toast.ok('Removed.');
      setDel(null);
      await reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const importFile = async (file) => {
    if (!file) return;
    try {
      const rows = parseWeeklyOffCsv(await file.text());
      if (!rows.length) throw new Error('The file has no rows. Use the columns EID, Effective from, Weekly off days and Note.');
      const r = await weeklyOff.importEmployees(rows);
      toast.ok(`${r.imported} ${r.imported === 1 ? 'row' : 'rows'} imported.`);
      await reload();
    } catch (e) {
      const bad = e?.details?.rows;
      toast.err(bad?.length ? new Error(`Row ${bad[0].row}: ${bad[0].error}${bad.length > 1 ? ` (and ${bad.length - 1} more)` : ''}`) : e);
    }
  };
  const c = company.data;
  const rules = c?.rules ?? [];
  const inForce = rules.find((r) => r.effectiveFrom <= today);
  return (
    <Stack gap="xl">
      <Stack gap="md">
        <SectionTitle
          actions={
            <Button
              leftSection={<IconPlus {...ICON} />}
              onClick={() =>
                setRule({ effectiveFrom: today, days: c?.current?.days ?? [6], halfDays: c?.current?.halfDays ?? {}, note: '' })
              }
            >
              Change from a date
            </Button>
          }
          hint="Applies to everyone who has no weekly off of their own. A change starts on its date; earlier days stay as they were."
        >
          Company weekly off
        </SectionTitle>
        <Paper withBorder p="md">
          <Text size="xs" c="dimmed">
            In force today
          </Text>
          <Text fw={600}>{c ? c.current.dayNames : '…'}</Text>
        </Paper>
        {rules.length ? (
          <DataTable
            rows={rules}
            rowKey={(r) => r.id}
            columns={[
              { key: 'from', header: 'From', nowrap: true, render: (r) => dualDate(r.effectiveFrom).bsLong },
              { key: 'days', header: 'Weekly off', minWidth: 160, render: (r) => r.dayNames },
              {
                key: 'state',
                header: 'Status',
                nowrap: true,
                render: (r) => (r.id === inForce?.id ? 'In force' : r.effectiveFrom > today ? 'Starts later' : 'Earlier'),
              },
              { key: 'note', header: 'Note', minWidth: 160, render: (r) => r.note ?? '' },
              {
                key: 'x',
                header: '',
                width: 90,
                render: (r) =>
                  r.effectiveFrom > today ? (
                    <Button size="compact-sm" variant="subtle" color="gray" onClick={() => setDel({ kind: 'company', id: r.id })}>
                      Remove
                    </Button>
                  ) : null,
              },
            ]}
          />
        ) : null}
      </Stack>
      <Stack gap="md">
        <SectionTitle
          actions={
            <Group gap="xs">
              <FileButton accept=".csv,text/csv" onChange={importFile}>
                {(p) => (
                  <Button variant="default" leftSection={<IconUpload {...ICON} />} {...p}>
                    Import
                  </Button>
                )}
              </FileButton>
              <Button
                variant="default"
                leftSection={<IconDownload {...ICON} />}
                onClick={() => weeklyOff.employeesCsv(filters).catch((e) => toast.err(e))}
              >
                Download
              </Button>
              <Button
                leftSection={<IconPlus {...ICON} />}
                onClick={() => setOwn({ employeeId: null, effectiveFrom: today, days: [6], halfDays: {}, note: '' })}
              >
                Change for a person
              </Button>
            </Group>
          }
          hint="People whose weekly off differs from the company's, from a date. The import file has the columns EID, Effective from, Weekly off days and Note."
        >
          People with a different weekly off
        </SectionTitle>
        <Group>
          <Select
            placeholder="All branches"
            clearable
            data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            value={branchId}
            onChange={setBranchId}
            w={240}
            aria-label="Branch"
          />
          <Switch size="xs" label="Show history" checked={history} onChange={(e) => setHistory(e.currentTarget.checked)} />
        </Group>
        <DataTable
          rows={people.data?.rows ?? []}
          rowKey={(r) => r.id}
          loading={people.loading}
          error={people.error}
          emptyTitle="Nobody has a weekly off of their own"
          emptyHint="Everyone follows the company's weekly off."
          columns={[
            { key: 'code', header: 'EID', nowrap: true, render: (r) => r.empCode },
            { key: 'name', header: 'Employee', minWidth: 160, render: (r) => r.name },
            { key: 'branch', header: 'Branch', minWidth: 120, render: (r) => r.branch ?? '' },
            { key: 'dept', header: 'Department', minWidth: 120, render: (r) => r.department ?? '' },
            { key: 'from', header: 'From', nowrap: true, render: (r) => dualDate(r.effectiveFrom).bsLong },
            { key: 'days', header: 'Weekly off', minWidth: 160, render: (r) => dayNamesWithHalves(r.days, r.halfDays) },
            {
              key: 'state',
              header: 'Status',
              nowrap: true,
              render: (r) => (r.inForce ? 'In force' : r.effectiveFrom > today ? 'Starts later' : 'Earlier'),
            },
            {
              key: 'x',
              header: '',
              width: 90,
              render: (r) => (
                <Button size="compact-sm" variant="subtle" color="gray" onClick={() => setDel({ kind: 'person', id: r.id })}>
                  Remove
                </Button>
              ),
            },
          ]}
        />
      </Stack>
      <Modal opened={!!rule} onClose={() => setRule(null)} title="Company weekly off" centered>
        {rule ? (
          <Stack>
            <DateField label="From" value={rule.effectiveFrom} onChange={(d) => setRule({ ...rule, effectiveFrom: d })} required />
            <div>
              <Text size="sm" fw={500} mb={6}>
                Weekly off days
              </Text>
              <DayStates rule={rule} onChange={setRule} />
            </div>
            <TextInput label="Note" value={rule.note} onChange={(e) => setRule({ ...rule, note: e.currentTarget.value })} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRule(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!rule.effectiveFrom} onClick={saveCompany}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <Modal opened={!!own} onClose={() => setOwn(null)} title="Weekly off for a person" centered>
        {own ? (
          <Stack>
            <EmployeePicker value={own.employeeId} onChange={(v) => setOwn({ ...own, employeeId: v })} required />
            <DateField label="From" value={own.effectiveFrom} onChange={(d) => setOwn({ ...own, effectiveFrom: d })} required />
            <div>
              <Text size="sm" fw={500} mb={6}>
                Weekly off days
              </Text>
              <DayStates rule={own} onChange={setOwn} />
            </div>
            <TextInput label="Note" value={own.note} onChange={(e) => setOwn({ ...own, note: e.currentTarget.value })} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setOwn(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!own.employeeId || !own.effectiveFrom} onClick={saveOwn}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title="Remove this weekly off rule?"
        confirmLabel="Remove"
        message="Days from its date are recalculated with the rule that applies without it; days locked by payroll stay as they are."
        onConfirm={remove}
      />
    </Stack>
  );
}
