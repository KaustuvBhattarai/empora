import { ActionIcon, Button, Group, Menu, Select, Stack, Text } from '@mantine/core';
import { IconDots, IconDownload, IconHistory, IconReplace } from '@tabler/icons-react';
import { useState } from 'react';
import { settings as settingsApi, shifts as shiftApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import { dualDate, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { periodLabel, workCategoryQuery } from '../../lib/workCategory';

const ICON = { size: 16, stroke: 1.6 };

/** RigoHR's Employee Work Category: each person's shift and since when, their shift history, a dated change and the
 * download. `shifts` are the company's shifts, for the change sheet. */
export function WorkCategoryPanel({ shifts, onChanged }) {
  const [branchId, setBranchId] = useState(null);
  const [orgUnitId, setOrgUnitId] = useState(null);
  const filters = workCategoryQuery({ branchId, orgUnitId });
  const q = useQuery(() => shiftApi.workCategory(filters), [branchId, orgUnitId]);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [historyOf, setHistoryOf] = useState(null);
  const history = useQuery(
    () =>
      historyOf
        ? shiftApi.workCategory(workCategoryQuery({ employeeId: historyOf.employee_id, history: true }))
        : Promise.resolve({ rows: [] }),
    [historyOf?.employee_id],
  );
  const [change, setChange] = useState(null);
  const [busy, setBusy] = useState(false);
  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name_en }));
  const shiftOpts = (shifts ?? []).map((s) => ({ value: s.id, label: `${s.name_en} (${s.code})` }));

  const saveChange = async () => {
    if (!change?.shiftId || !change.from) return;
    setBusy(true);
    try {
      const r = await shiftApi.assign(change.row.employee_id, change.shiftId, change.from);
      const past = r?.recalculated ? ` ${r.recalculated} day(s) are being recalculated.` : '';
      const kept = r?.locked ? ` ${r.locked} day(s) locked by payroll were left as they are.` : '';
      toast.ok(`Shift changed.${past}${kept}`);
      setChange(null);
      await q.reload();
      onChanged?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group gap="sm" wrap="wrap">
          <Select label="Branch" placeholder="All branches" data={branchOpts} value={branchId} onChange={setBranchId} clearable w={220} />
          <Select
            label="Department"
            placeholder="All departments"
            data={unitOpts}
            value={orgUnitId}
            onChange={setOrgUnitId}
            clearable
            searchable
            w={220}
          />
        </Group>
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => shiftApi.workCategoryCsv(filters, 'employee-work-category.csv').catch((e) => toast.err(e))}
        >
          Download
        </Button>
      </Group>
      <DataTable
        rows={q.data?.rows ?? []}
        rowKey={(r) => r.employee_id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No employees"
        emptyHint="Nobody matches these filters."
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name_en}
                </Text>
                <Text size="xs" c="dimmed" ff="monospace">
                  {r.emp_code}
                </Text>
              </>
            ),
          },
          { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—' },
          { key: 'department', header: 'Department', render: (r) => r.department ?? '—' },
          { key: 'shift', header: 'Assigned shift', render: (r) => r.shift ?? 'No shift' },
          { key: 'type', header: 'Shift type', render: (r) => r.shift_type },
          {
            key: 'from',
            header: 'Effective from',
            render: (r) => (r.effective_from ? dualDate(r.effective_from).bsLong : '—'),
          },
          {
            key: 'a',
            header: '',
            align: 'right',
            width: 56,
            render: (r) => (
              <Group justify="flex-end" onClick={(e) => e.stopPropagation()}>
                <Menu position="bottom-end" withinPortal>
                  <Menu.Target>
                    <ActionIcon variant="subtle" color="gray" aria-label={`Actions for ${r.name_en}`}>
                      <IconDots {...ICON} />
                    </ActionIcon>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item
                      leftSection={<IconReplace {...ICON} />}
                      onClick={() => setChange({ row: r, shiftId: null, from: todayNpt() })}
                    >
                      Change shift
                    </Menu.Item>
                    <Menu.Item leftSection={<IconHistory {...ICON} />} onClick={() => setHistoryOf(r)}>
                      Shift history
                    </Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </Group>
            ),
          },
        ]}
      />

      <Drawer opened={!!change} onClose={() => setChange(null)} size="sm" title={<Text fw={600}>Change shift</Text>}>
        {change ? (
          <Stack>
            <Text size="sm" c="dimmed">
              {change.row.name_en} is on {change.row.shift ?? 'no shift'}. The new shift applies from the date you choose; past days from
              that date are recalculated, except days payroll has locked.
            </Text>
            <Select
              label="New shift"
              data={shiftOpts}
              value={change.shiftId}
              onChange={(v) => setChange({ ...change, shiftId: v })}
              searchable
              required
            />
            <DateField label="Starting from" value={change.from} onChange={(v) => setChange({ ...change, from: v })} required />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setChange(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!change.shiftId || !change.from} onClick={saveChange}>
                Change shift
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>

      <Drawer
        opened={!!historyOf}
        onClose={() => setHistoryOf(null)}
        size="md"
        title={<Text fw={600}>{historyOf ? `Shift history of ${historyOf.name_en}` : 'Shift history'}</Text>}
      >
        <DataTable
          rows={history.data?.rows ?? []}
          rowKey={(r) => `${r.shift_code}-${r.effective_from ?? 'start'}`}
          loading={history.loading}
          error={history.error}
          emptyTitle="No shift history"
          emptyHint="This person has never been given a shift."
          columns={[
            { key: 'shift', header: 'Shift', render: (r) => r.shift },
            { key: 'period', header: 'Period', render: (r) => periodLabel(r.effective_from, r.effective_to) },
          ]}
        />
      </Drawer>
    </Stack>
  );
}
