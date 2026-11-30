import {
  Anchor,
  Button,
  Drawer,
  FileButton,
  Group,
  Modal,
  MultiSelect,
  Select,
  Stack,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { employees as empApi } from '../../api';
import { people as peopleApi } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { fmtDateShort, todayNpt } from '../../lib/format';
import { changeMessage, REPORTING_TABS, UPLOAD_TEMPLATE, uploadProblems } from '../../lib/reporting';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const who = (r) => `${r.name_en} (${r.emp_code})`;

function useActivePeople(enabled) {
  const [list, setList] = useState([]);
  useEffect(() => {
    if (!enabled) return;
    empApi
      .list({ status: 'active' })
      .then((r) => setList(r.employees))
      .catch(() => setList([]));
  }, [enabled]);
  return list;
}

/**
 * One change for a list of people: Add reports (pick the people), Change manager and Remove manager (people given).
 * `form` = { title, employeeIds, fixed, remove }.
 */
function ChangeWindow({ form, onClose, onDone }) {
  const everyone = useActivePeople(!!form && !form.fixed);
  const [ids, setIds] = useState([]);
  const [managerId, setManagerId] = useState(null);
  const [date, setDate] = useState(todayNpt());
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!form) return;
    setIds(form.employeeIds ?? []);
    setManagerId(null);
    setDate(todayNpt());
    setNote('');
  }, [form]);
  const save = async () => {
    setBusy(true);
    try {
      const r = await peopleApi.reportingBulk({ employeeIds: ids, managerId: form.remove ? null : managerId, effectiveDate: date, note });
      toast.ok(changeMessage(r));
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!form} onClose={onClose} title={form?.title} centered size="md">
      {form ? (
        <Stack gap="md">
          {form.fixed ? (
            <Text size="sm">{form.names}</Text>
          ) : (
            <MultiSelect
              label="Employees"
              searchable
              required
              data={everyone.map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }))}
              value={ids}
              onChange={setIds}
              nothingFoundMessage="No employee matches that search"
            />
          )}
          {form.remove ? null : <EmployeePicker label="New manager" required value={managerId} onChange={setManagerId} />}
          <DateField label="From" required value={date} onChange={(v) => setDate(v || todayNpt())} />
          <TextInput label="Note" maxLength={500} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <Text size="xs" c="dimmed">
            Each person&apos;s employment history shows the change from this date. With maker-checker on, a second HR user approves it
            first.
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button
              onClick={save}
              loading={busy}
              color={form.remove ? 'red' : undefined}
              disabled={!ids.length || !date || (!form.remove && !managerId)}
            >
              {form.remove ? 'Remove manager' : 'Save'}
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function ReplaceWindow({ opened, onClose, onDone }) {
  const [from, setFrom] = useState(null);
  const [to, setTo] = useState(null);
  const [date, setDate] = useState(todayNpt());
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await peopleApi.reportingReplace({ fromManagerId: from, toManagerId: to, effectiveDate: date, note });
      toast.ok(changeMessage(r));
      setFrom(null);
      setTo(null);
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Replace a manager" centered>
      <Stack gap="md">
        <EmployeePicker label="Current manager" required value={from} onChange={setFrom} />
        <EmployeePicker label="New manager" required value={to} onChange={setTo} />
        <DateField label="From" required value={date} onChange={(v) => setDate(v || todayNpt())} />
        <TextInput label="Note" maxLength={500} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
        <Text size="xs" c="dimmed">
          Everyone reporting to the current manager on that date moves to the new one, as one request.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!from || !to || from === to || !date}>
            Replace
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function UploadWindow({ opened, onClose, onDone }) {
  const [csv, setCsv] = useState(UPLOAD_TEMPLATE);
  const [checked, setChecked] = useState(null);
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  const run = async (check) => {
    setBusy(true);
    try {
      const r = await peopleApi.reportingUpload({ csv, check });
      setProblems([]);
      if (check) setChecked(r);
      else {
        toast.ok(changeMessage(r));
        setChecked(null);
        setCsv(UPLOAD_TEMPLATE);
        onDone();
      }
    } catch (e) {
      setChecked(null);
      setProblems(e.details?.rows ? uploadProblems(e.details) : [e.message]);
    } finally {
      setBusy(false);
    }
  };
  const readFile = async (file) => {
    if (!file) return;
    setCsv(await file.text());
    setChecked(null);
    setProblems([]);
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Upload manager changes" size="lg" centered>
      <Stack gap="md">
        <Text size="sm">
          Columns: employee_code, manager_code (empty removes the manager) and effective_from (YYYY-MM-DD). Check the file first; a file
          with any problem changes nothing.
        </Text>
        <Group>
          <FileButton onChange={readFile} accept=".csv,text/csv">
            {(props) => (
              <Button variant="default" {...props}>
                Choose a CSV file
              </Button>
            )}
          </FileButton>
        </Group>
        <Textarea
          label="Rows"
          autosize
          minRows={4}
          maxRows={12}
          value={csv}
          onChange={(e) => {
            setCsv(e.currentTarget.value);
            setChecked(null);
          }}
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }}
        />
        {problems.length ? (
          <Stack gap={2} role="alert">
            <Text size="sm" fw={600} c="red">
              Nothing was changed
            </Text>
            {problems.slice(0, 30).map((p) => (
              <Text key={p} size="sm">
                {p}
              </Text>
            ))}
          </Stack>
        ) : null}
        {checked ? (
          <DataTable
            rows={checked.rows}
            rowKey={(r) => r.row}
            maxHeight={260}
            columns={[
              { key: 'row', header: 'Row', render: (r) => r.row },
              { key: 'emp', header: 'Employee', render: (r) => `${r.employeeName} (${r.employeeCode})` },
              { key: 'mgr', header: 'New manager', render: (r) => r.managerName ?? 'None' },
              { key: 'from', header: 'From', render: (r) => fmtDateShort(r.effectiveFrom) },
            ]}
          />
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={() => run(true)} loading={busy && !checked}>
            Check
          </Button>
          <Button onClick={() => run(false)} loading={busy && !!checked} disabled={!checked}>
            Apply {checked ? checked.rows.length : ''}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function ReportsDrawer({ manager, onClose, onRemove }) {
  const q = useQuery(() => (manager ? peopleApi.reporting({ tab: 'with', managerId: manager.id }) : Promise.resolve(null)), [manager?.id]);
  return (
    <Drawer opened={!!manager} onClose={onClose} position="right" size="lg" title={manager ? `Reporting to ${manager.name_en}` : ''}>
      <DataTable
        rows={q.data?.rows ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nobody reports to them today"
        columns={[
          { key: 'emp', header: 'Employee', render: (r) => who(r) },
          { key: 'since', header: 'Since', render: (r) => (r.since ? fmtDateShort(r.since) : '—') },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) => (
              <Button size="xs" variant="subtle" color="red" onClick={() => onRemove([r])}>
                Remove
              </Button>
            ),
          },
        ]}
      />
    </Drawer>
  );
}

/**
 * RigoHR's Managers and Reporting (CH-7), under People › Employees: who reports to whom today (tabs with counts),
 * filters, Change manager and Remove manager on rows or a selection, a Managers drawer of direct reports, and Add
 * reports, Replace a manager and Upload. URL: tab, q, branchId, orgUnitId.
 */
export default function ReportingPage() {
  const [f, setF] = useUrlFilters({ tab: 'with', q: '', branchId: '', orgUnitId: '' });
  const [q] = useDebouncedValue(f.q, 250);
  const structure = useQuery(() => peopleApi.structure(), []);
  const params = {
    tab: f.tab,
    ...(q.trim() ? { q: q.trim() } : {}),
    ...(f.branchId ? { branchId: f.branchId } : {}),
    ...(f.orgUnitId ? { orgUnitId: f.orgUnitId } : {}),
  };
  const list = useQuery(() => peopleApi.reporting(params), [f.tab, q, f.branchId, f.orgUnitId]);
  const [selected, setSelected] = useState(new Set());
  const [form, setForm] = useState(null);
  const [replace, setReplace] = useState(false);
  const [upload, setUpload] = useState(false);
  const [drawer, setDrawer] = useState(null);
  const rows = list.data?.rows ?? [];
  const counts = list.data?.counts ?? {};
  useEffect(() => setSelected(new Set()), [f.tab, q, f.branchId, f.orgUnitId]);
  const done = async () => {
    setForm(null);
    setReplace(false);
    setUpload(false);
    setSelected(new Set());
    await list.reload();
  };
  const forPeople = (people, remove) =>
    setForm({
      title: remove ? 'Remove manager' : 'Change manager',
      employeeIds: people.map((p) => p.id),
      names: people.map(who).join(', '),
      fixed: true,
      remove,
    });
  const chosen = rows.filter((r) => selected.has(r.id));
  const peopleColumns = [
    { key: 'emp', header: 'Employee', render: (r) => who(r), sortValue: (r) => r.name_en },
    { key: 'branch', header: 'Branch', render: (r) => r.branch_name ?? '—' },
    { key: 'unit', header: 'Department', render: (r) => r.unit_name ?? '—' },
  ];
  const columns =
    f.tab === 'managers'
      ? [
          ...peopleColumns,
          { key: 'reports', header: 'Direct reports', align: 'right', render: (r) => <span className="num">{r.reports}</span> },
        ]
      : [
          ...peopleColumns,
          ...(f.tab === 'with'
            ? [
                { key: 'mgr', header: 'Manager', render: (r) => (r.manager_name ? `${r.manager_name} (${r.manager_code})` : '—') },
                { key: 'since', header: 'Since', render: (r) => (r.since ? fmtDateShort(r.since) : '—') },
              ]
            : []),
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Button size="xs" variant="subtle" onClick={() => forPeople([r], false)}>
                  {f.tab === 'with' ? 'Change manager' : 'Add manager'}
                </Button>
                {f.tab === 'with' ? (
                  <Button size="xs" variant="subtle" color="red" onClick={() => forPeople([r], true)}>
                    Remove manager
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ];
  return (
    <Stack gap="lg">
      <PageHeader
        title="Managers and reporting"
        subtitle="Who reports to whom today, and manager changes for many people at once."
        actions={
          <Group gap="xs">
            <Button variant="default" onClick={() => setUpload(true)}>
              Upload
            </Button>
            <Button variant="default" onClick={() => setReplace(true)}>
              Replace a manager
            </Button>
            <Button onClick={() => setForm({ title: 'Add reports', employeeIds: [], fixed: false, remove: false })}>Add reports</Button>
          </Group>
        }
      />
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          placeholder="Name, code or job title"
          leftSection={<IconSearch size={16} stroke={1.6} />}
          value={f.q}
          onChange={(e) => setF({ q: e.currentTarget.value })}
          style={{ flex: '1 1 240px' }}
        />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: '100%', xs: 200 }}
          data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          w={{ base: '100%', xs: 220 }}
          data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
        />
      </Group>
      <Tabs value={f.tab} onChange={(v) => setF({ tab: v })}>
        <Tabs.List>
          {REPORTING_TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label} <span className="num">{counts[t.value] ?? ''}</span>
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={f.tab === 'managers' ? (r) => setDrawer(r) : undefined}
        selectable={f.tab !== 'managers'}
        selected={selected}
        onSelect={setSelected}
        bulkBar={
          <>
            <Button size="xs" variant="default" onClick={() => forPeople(chosen, false)}>
              {f.tab === 'with' ? 'Change manager' : 'Add manager'}
            </Button>
            {f.tab === 'with' ? (
              <Button size="xs" variant="default" color="red" onClick={() => forPeople(chosen, true)}>
                Remove manager
              </Button>
            ) : null}
          </>
        }
        emptyTitle={
          f.tab === 'managers' ? 'Nobody manages anyone yet' : f.tab === 'with' ? 'Nobody has a manager yet' : 'Everyone has a manager'
        }
        emptyHint={
          f.q || f.branchId || f.orgUnitId ? (
            'Try clearing the filters.'
          ) : (
            <>
              Branch and department heads are set in{' '}
              <Anchor component={Link} to="/employees/structure">
                Org structure
              </Anchor>
              .
            </>
          )
        }
        columns={columns}
        pageSize={100}
      />
      <ChangeWindow form={form} onClose={() => setForm(null)} onDone={done} />
      <ReplaceWindow opened={replace} onClose={() => setReplace(false)} onDone={done} />
      <UploadWindow opened={upload} onClose={() => setUpload(false)} onDone={done} />
      <ReportsDrawer
        manager={drawer}
        onClose={() => setDrawer(null)}
        onRemove={(people) => {
          setDrawer(null);
          forPeople(people, true);
        }}
      />
    </Stack>
  );
}
