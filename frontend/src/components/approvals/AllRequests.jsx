import { Button, Group, Menu, Modal, NumberInput, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconChevronDown, IconDownload, IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { get } from '../../api/client';
import { requests as requestsApi } from '../../api';
import { BS_MONTH_NAMES_EN } from '../../lib/bs-calendar';
import { fmtDateShort, safeAdToBs, todayNpt } from '../../lib/format';
import { REQUEST_STATES, requestQuery } from '../../lib/requestList';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { AllowanceRequestDrawer } from '../../pages/payroll/allowanceParts';
import { DateField } from '../BsDatePicker';
import { DataTable } from '../DataTable';
import { StatusBadge } from '../StatusBadge';

const MONTHS = BS_MONTH_NAMES_EN.map((name, i) => ({ value: String(i + 1), label: name }));

/** Post the chosen requests to a payroll month (Rigo's Post Selected Records to Pay). */
function PostModal({ ids, onClose, onDone }) {
  const now = safeAdToBs(todayNpt());
  const [year, setYear] = useState(now?.year ?? 2083);
  const [month, setMonth] = useState(String(now?.month ?? 1));
  const [busy, setBusy] = useState(false);
  return (
    <Modal opened={ids.length > 0} onClose={onClose} title="Post to a payroll month">
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Only that month’s pay run pays {ids.length === 1 ? 'this request' : `these ${ids.length} requests`}. You can unpost before it
          locks.
        </Text>
        <Group grow>
          <Select label="Month" data={MONTHS} value={month} onChange={(v) => setMonth(v ?? month)} />
          <NumberInput label="Year (BS)" min={2070} max={2200} value={year} onChange={(v) => setYear(Number(v))} />
        </Group>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await requestsApi.post({ ids, bsYear: year, bsMonth: Number(month) });
                toast.ok(`${r.posted} posted.`);
                onDone();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Post
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/**
 * Every request of the company (Rigo's request lists): type, state, dates, branch and department, with the step a
 * request in progress waits at, who decided last, posting to a payroll month, Assign and Export.
 */
export function AllRequests() {
  const [f, setF] = useUrlFilters({ type: '', state: 'pending', from: '', to: '', branchId: '', orgUnitId: '' });
  const query = requestQuery(f);
  const q = useQuery(() => requestsApi.list(query), [JSON.stringify(query)]);
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  const [selected, setSelected] = useState(new Set());
  const [posting, setPosting] = useState([]);
  const [assigning, setAssigning] = useState(null);
  useEffect(() => {
    get('/people/structure')
      .then((r) =>
        setLookups({
          branches: r.branches.map((b) => ({ value: b.id, label: b.name_en })),
          units: r.units.map((u) => ({ value: u.id, label: u.name_en })),
        }),
      )
      .catch(() => undefined);
  }, []);
  const data = q.data ?? {};
  const rows = data.rows ?? [];
  const postable = rows.filter((r) => r.postable && r.state === 'approved');
  const chosen = [...selected].filter((id) => postable.some((r) => r.instanceId === id));
  const reload = () => {
    setSelected(new Set());
    q.reload();
  };
  const unpost = async (r) => {
    try {
      await requestsApi.unpost(r.instanceId);
      toast.ok('Unposted.');
      reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const typeName = Object.fromEntries((data.types ?? []).map((t) => [t.value, t.label]));
  return (
    <Stack gap="md">
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label="Type"
          placeholder="All types"
          data={data.types ?? []}
          value={f.type || null}
          onChange={(v) => setF({ type: v ?? '' })}
          clearable
          w={200}
        />
        <DateField label="From" value={f.from || null} onChange={(v) => setF({ from: v ?? '' })} w={160} />
        <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v ?? '' })} w={160} />
        <Select
          label="Branch"
          placeholder="All branches"
          data={lookups.branches}
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          clearable
          searchable
          w={180}
        />
        <Select
          label="Department"
          placeholder="All departments"
          data={lookups.units}
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          clearable
          searchable
          w={200}
        />
      </Group>
      <Group justify="space-between" wrap="wrap">
        <SegmentedControl value={f.state} onChange={(v) => setF({ state: v })} data={REQUEST_STATES} aria-label="State" />
        <Group gap="xs">
          {chosen.length ? (
            <Button variant="default" onClick={() => setPosting(chosen)}>
              Post selected ({chosen.length})
            </Button>
          ) : null}
          {postable.length ? (
            <Button variant="default" onClick={() => setPosting(postable.map((r) => r.instanceId))}>
              Post all approved
            </Button>
          ) : null}
          {(data.assign ?? []).length ? (
            <Menu position="bottom-end">
              <Menu.Target>
                <Button variant="default" leftSection={<IconPlus size={16} stroke={1.6} />} rightSection={<IconChevronDown size={14} />}>
                  Assign
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                {data.assign.map((t) =>
                  t === 'expense_claim' ? (
                    <Menu.Item key={t} component={Link} to="/expenses?assign=1">
                      {typeName[t] ?? t}
                    </Menu.Item>
                  ) : (
                    <Menu.Item key={t} onClick={() => setAssigning(t)}>
                      {typeName[t] ?? t}
                    </Menu.Item>
                  ),
                )}
              </Menu.Dropdown>
            </Menu>
          ) : null}
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => requestsApi.csv(query).catch((e) => toast.err(e))}
          >
            Export
          </Button>
        </Group>
      </Group>
      {data.truncated ? (
        <Text size="sm" c="dimmed">
          Showing the newest 1,000. Narrow the dates to see the rest.
        </Text>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.instanceId}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        selectable={postable.length > 0}
        selected={selected}
        onSelect={setSelected}
        emptyTitle="No requests"
        emptyHint="Change the type, state or dates to see more."
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.employee || '—'}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode} · {r.type}
                </Text>
              </>
            ),
          },
          { key: 'on', header: 'Requested on', render: (r) => fmtDateShort(r.requestedOn) },
          {
            key: 'state',
            header: 'State',
            render: (r) => (
              <Stack gap={2}>
                <StatusBadge status={r.state} label={r.stateText} />
                {r.stepText ? (
                  <Text size="xs" c="dimmed">
                    {r.stepText}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          {
            key: 'decided',
            header: 'Last decision',
            render: (r) =>
              r.decidedBy ? (
                <Text size="sm">
                  {r.decidedBy}{' '}
                  <Text span size="xs" c="dimmed">
                    {fmtDateShort(r.decidedAt)}
                  </Text>
                </Text>
              ) : (
                '—'
              ),
          },
          { key: 'posted', header: 'Posted to', render: (r) => r.postedText || '—' },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (r) =>
              r.state === 'posted' ? (
                <Button size="compact-xs" variant="subtle" onClick={() => unpost(r)}>
                  Unpost
                </Button>
              ) : null,
          },
        ]}
      />
      <PostModal
        ids={posting}
        onClose={() => setPosting([])}
        onDone={() => {
          setPosting([]);
          reload();
        }}
      />
      <AllowanceRequestDrawer
        assign
        opened={assigning === 'allowance_request'}
        onClose={() => setAssigning(null)}
        onSaved={() => {
          setAssigning(null);
          reload();
        }}
      />
    </Stack>
  );
}
