import { Anchor, Button, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconChevronLeft, IconChevronRight, IconFilterOff } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { settings as settingsApi } from '../../api';
import { changeLog } from '../../api/admin';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import {
  LOG_DEFAULTS,
  LOG_FILTERS,
  LOG_STREAMS,
  changeLines,
  logActionLabel,
  logActions,
  logFiltered,
  logParams,
  streamOf,
} from '../../lib/changeLog';
import { dualDate, fmtTime, NPT_OFFSET_MIN } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const PAGE_SIZE = 50;
const nptDate = (iso) => new Date(Date.parse(iso) + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
const HINT = {
  signins: 'Sign-ins, failed sign-ins, password and two-step changes, and roles given or taken away, with the address and device.',
  records: 'Every change to an employee record: profile fields, job and status, pay and leave balances, with who made it.',
  settings: 'Changes to company settings and lists: leave types, branches, job titles, roles, approval flows and more.',
};

/** A value as a short line: stored ciphertext is not shown, and a long text is cut with its full form on hover. */
function shown(v) {
  const t = String(v);
  if (t.includes('"protected"')) return '(protected)';
  return t.length > 90 ? `${t.slice(0, 90)}…` : t;
}

/** The full text on hover, except stored ciphertext. */
const hover = (v) => (String(v).includes('"protected"') ? undefined : String(v));

/** Before → after, one line a field, at most four with "+N more". */
function Changes({ changes }) {
  const { lines, more } = changeLines(changes);
  if (!lines.length) return <Text size="sm">—</Text>;
  return (
    <Stack gap={2}>
      {lines.map((c, i) => (
        <Text key={`${c.field}-${i}`} size="sm" style={{ overflowWrap: 'anywhere' }}>
          <Text span size="xs" c="dimmed">
            {c.field}:{' '}
          </Text>
          {c.from !== null && c.from !== undefined ? (
            <>
              <Text span size="sm" c="dimmed" td="line-through" title={hover(c.from)}>
                {shown(c.from)}
              </Text>{' '}
              →{' '}
            </>
          ) : null}
          {c.to === null || c.to === undefined ? '(cleared)' : <span title={hover(c.to)}>{shown(c.to)}</span>}
        </Text>
      ))}
      {more ? (
        <Text size="xs" c="dimmed">
          +{more} more
        </Text>
      ) : null}
    </Stack>
  );
}

/**
 * Administration › Settings › Change log (AD-8, Rigo's Change Logs): sign-ins and accounts, employee records and
 * settings, newest first, with filters and a CSV of what the filters show. HR and administrators only (the server checks).
 */
export default function ChangeLogPage() {
  const [raw, setUrl] = useUrlFilters(LOG_DEFAULTS);
  const f = { ...raw, stream: streamOf(raw.stream) };
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const params = logParams(f, PAGE_SIZE);
  const q = useQuery(() => changeLog.list(params), [JSON.stringify(params)]);
  const branches = useQuery(() => (f.stream === 'records' ? settingsApi.branches() : Promise.resolve(null)), [f.stream]);
  const [exporting, setExporting] = useState(false);
  const rows = q.data?.rows ?? [];
  const page = params.page;
  const records = f.stream === 'records';
  const exportCsv = async () => {
    setExporting(true);
    try {
      await changeLog.csv(params, `change-log-${f.stream}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setExporting(false);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Change log"
        subtitle="Who changed what in this company, and when."
        actions={
          <Button variant="default" loading={exporting} onClick={exportCsv}>
            Download CSV
          </Button>
        }
      />
      <SegmentedControl
        value={f.stream}
        onChange={(v) => setF({ stream: v, section: '', action: '' })}
        aria-label="Which log"
        style={{ alignSelf: 'flex-start' }}
        data={LOG_STREAMS}
      />
      <Text size="sm" c="dimmed">
        {HINT[f.stream]}
      </Text>
      <Group gap="sm" wrap="wrap" align="flex-end">
        <DateField label="From" value={f.from || null} onChange={(v) => setF({ from: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 170 }} />
        <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 170 }} />
        {records ? (
          <>
            <EmployeePicker label="Employee" value={f.employeeId || null} onChange={(v) => setF({ employeeId: v ?? '' })} status="all" />
            <Select
              label="Branch"
              placeholder="All branches"
              clearable
              value={f.branchId || null}
              onChange={(v) => setF({ branchId: v ?? '' })}
              w={{ base: 'calc(50% - 6px)', xs: 180 }}
              data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            />
          </>
        ) : null}
        <Select
          label="Section"
          placeholder="All sections"
          clearable
          searchable
          value={f.section || null}
          onChange={(v) => setF({ section: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 190 }}
          data={q.data?.sections ?? []}
        />
        <Select
          label="Action"
          placeholder="Any action"
          clearable
          value={f.action || null}
          onChange={(v) => setF({ action: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 170 }}
          data={logActions(f.stream)}
        />
        {logFiltered(f) ? (
          <Button
            variant="subtle"
            size="compact-sm"
            mb={6}
            leftSection={<IconFilterOff size={14} stroke={1.6} />}
            onClick={() => setF(LOG_FILTERS)}
          >
            Clear filters
          </Button>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        caption="Change log"
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        columnsId={`change-log-${f.stream}`}
        emptyTitle={logFiltered(f) ? 'Nothing matches these filters' : 'Nothing recorded yet'}
        emptyHint="Changes appear here as people make them."
        columns={[
          {
            key: 'at',
            header: 'When',
            nowrap: true,
            render: (r) => (
              <div>
                <Text size="sm" className="num">
                  {dualDate(nptDate(r.at)).bs}
                </Text>
                <Text size="xs" c="dimmed" className="num">
                  {fmtTime(r.at)}
                </Text>
              </div>
            ),
          },
          {
            key: 'subject',
            header: records ? 'Employee' : f.stream === 'signins' ? 'Account' : 'Item',
            render: (r) =>
              records && r.subjectId ? (
                <div>
                  <Anchor component={Link} to={`/employees/${r.subjectId}`} size="sm">
                    {r.subject ?? '—'}
                  </Anchor>
                  <Text size="xs" c="dimmed">
                    {r.subjectCode}
                  </Text>
                </div>
              ) : (
                <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                  {r.subject ?? '—'}
                </Text>
              ),
          },
          { key: 'section', header: f.stream === 'signins' ? 'What happened' : 'Section', render: (r) => r.sectionLabel ?? '—' },
          { key: 'changes', header: 'Before → after', minWidth: 240, render: (r) => <Changes changes={r.changes} /> },
          { key: 'action', header: 'Action', nowrap: true, render: (r) => logActionLabel(f.stream, r.action) },
          { key: 'by', header: 'Changed by', render: (r) => r.changedBy ?? '—' },
          { key: 'ip', header: 'Address', nowrap: true, render: (r) => <span className="num">{r.ip ?? '—'}</span> },
          { key: 'device', header: 'Device', render: (r) => r.device ?? '—' },
        ]}
      />
      {page > 1 || q.data?.hasMore ? (
        <Group justify="space-between">
          <Button
            variant="default"
            size="xs"
            leftSection={<IconChevronLeft size={14} stroke={1.6} />}
            disabled={page <= 1}
            onClick={() => setUrl({ page: page - 1 })}
          >
            Newer
          </Button>
          <Text size="sm" c="dimmed">
            Page {page}
          </Text>
          <Button
            variant="default"
            size="xs"
            rightSection={<IconChevronRight size={14} stroke={1.6} />}
            disabled={!q.data?.hasMore}
            onClick={() => setUrl({ page: page + 1 })}
          >
            Older
          </Button>
        </Group>
      ) : null}
    </Stack>
  );
}
