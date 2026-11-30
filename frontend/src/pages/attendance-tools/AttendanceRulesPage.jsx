import { Alert, Button, FileButton, Group, Paper, ScrollArea, Select, Stack, Tabs, Text, TextInput } from '@mantine/core';
import { IconDownload, IconFileUpload, IconSearch, IconUpload } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { attendanceTools } from '../../api/attendanceTools';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { AttendanceRuleDrawer } from '../../components/workforce/AttendanceRuleForm';
import { graceSummary, onOff, otRuleText, RULE_SWITCHES, RULE_TABS } from '../../lib/attendanceRules';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const word = (rule, key) => {
  const v = onOff(rule, key);
  return (
    <Text size="sm" c={v === 'Off' ? 'dimmed' : undefined}>
      {v === 'On (company)' ? 'On' : v}
    </Text>
  );
};

/** The import of a rules file with Rigo's column names: check, then import (or wait for a second HR user). */
function RulesImport({ onImported }) {
  const [file, setFile] = useState(null);
  const [check, setCheck] = useState(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const pick = async (f) => {
    if (!f) return;
    if (f.size > 900_000) {
      toast.err(new Error('The file is too large. Import at most 2,000 people at a time.'));
      return;
    }
    const csv = await f.text();
    setFile({ name: f.name, csv });
    setCheck(null);
    setBusy(true);
    try {
      setCheck(await attendanceTools.checkRules(csv, f.name));
    } catch (e) {
      toast.err(e, 'Could not read the file');
    } finally {
      setBusy(false);
    }
  };
  const importNow = async () => {
    setBusy(true);
    try {
      const r = await attendanceTools.importRules(file.csv, reason.trim(), file.name);
      if (r.pending) toast.info(r.message, 'Waiting for a second approval');
      else toast.ok(`Rules changed for ${r.updated} people${r.devicePins ? `, ${r.devicePins} device ID(s) set` : ''}.`, 'Rules imported');
      setFile(null);
      setCheck(null);
      setReason('');
      onImported();
    } catch (e) {
      toast.err(e, 'Not imported');
    } finally {
      setBusy(false);
    }
  };
  const rows = check?.rows ?? [];
  return (
    <Paper withBorder radius="lg" p="lg">
      <SectionTitle
        order={3}
        hint="One row per person with Rigo's columns: EID, Device ID, ATT Mode, Web Check In, Mobile Check In, Field Check In, Geofencing, Save Location, No Late E-Mail, Skip in Att Report, No Absent Deduction, Skip Penalty and the four grace columns. On or Off; an empty cell or a dash follows the company. A column left out keeps what is set."
        actions={
          <Button
            size="xs"
            variant="default"
            leftSection={<IconDownload size={14} stroke={1.6} />}
            onClick={() => attendanceTools.rulesTemplate().catch((e) => toast.err(e))}
          >
            Template
          </Button>
        }
      >
        Import rules
      </SectionTitle>
      <Stack gap="md">
        <Group gap="sm">
          <FileButton accept=".csv,text/csv" onChange={(f) => void pick(f)}>
            {(props) => (
              <Button {...props} variant="default" leftSection={<IconFileUpload size={16} stroke={1.6} />} loading={busy && !check}>
                {file ? 'Choose another file' : 'Choose CSV file'}
              </Button>
            )}
          </FileButton>
          {file ? (
            <Text size="sm" c="dimmed">
              {file.name}
            </Text>
          ) : null}
        </Group>
        {check?.errors?.length ? (
          <Alert color="red" variant="light" title="The file cannot be read">
            {check.errors.join(' ')}
          </Alert>
        ) : null}
        {rows.length ? (
          <>
            <Text size="sm">
              {check.changes} of {rows.length} people change
              {check.invalid ? `; ${check.invalid} row(s) have errors and must be fixed in the file first` : ''}.
            </Text>
            <DataTable
              rows={rows}
              rowKey={(r) => String(r.line)}
              pageSize={20}
              columns={[
                { key: 'line', header: 'Line', align: 'right', render: (r) => r.line },
                { key: 'emp', header: 'EID', render: (r) => `${r.empCode}${r.name ? `, ${r.name}` : ''}` },
                {
                  key: 'result',
                  header: 'Result',
                  render: (r) =>
                    r.errors.length ? (
                      <StatusPill tone="danger">{r.errors.join('; ')}</StatusPill>
                    ) : r.changed ? (
                      <StatusPill tone="info">Changes</StatusPill>
                    ) : (
                      <StatusPill tone="neutral">No change</StatusPill>
                    ),
                },
                { key: 'pin', header: 'Device ID', render: (r) => r.devicePin?.pin ?? '' },
              ]}
            />
            <Group align="flex-end">
              <TextInput
                label="Reason"
                description="Recorded with every change (at least 5 characters)."
                value={reason}
                onChange={(e) => setReason(e.currentTarget.value)}
                style={{ flex: 1 }}
              />
              <Button
                leftSection={<IconUpload size={16} stroke={1.6} />}
                disabled={!!check.invalid || !check.changes || reason.trim().length < 5}
                loading={busy}
                onClick={() => void importNow()}
              >
                Import {check.changes} {check.changes === 1 ? 'person' : 'people'}
              </Button>
            </Group>
          </>
        ) : null}
      </Stack>
    </Paper>
  );
}

/**
 * HR: Attendance Permission and Rules (AT-10). Each active employee's rules, with Rigo's tabs; a row opens the rules to
 * change them. URL filters: `tab`, `q` (name or EID) and `branch`.
 */
export default function AttendanceRulesPage() {
  const [f, setF] = useUrlFilters({ tab: 'all', q: '', branch: '' });
  const tab = RULE_TABS.some((t) => t.value === f.tab) ? f.tab : 'all';
  const branches = useQuery(() => settingsApi.branches(), []);
  const list = useQuery(
    () => attendanceTools.rules({ tab, ...(f.branch ? { branchId: f.branch } : {}), ...(f.q.trim() ? { q: f.q.trim() } : {}) }),
    [tab, f.branch, f.q],
  );
  const [editing, setEditing] = useState(null);
  const counts = list.data?.counts ?? {};
  const rows = list.data?.rows ?? [];
  const columns = useMemo(
    () => [
      {
        key: 'emp',
        header: 'Name',
        sticky: true,
        sortValue: (r) => r.empCode,
        render: (r) => (
          <div>
            <Text size="sm" fw={500}>
              {r.name}
            </Text>
            <Text size="xs" c="dimmed">
              {r.empCode}
              {r.branch ? ` · ${r.branch}` : ''}
            </Text>
          </div>
        ),
      },
      { key: 'device', header: 'Device ID', render: (r) => r.deviceId ?? '' },
      { key: 'mode', header: 'ATT mode', render: (r) => (r.rule.attendanceMode === 'manual' ? 'Manual' : 'Auto') },
      ...RULE_SWITCHES.map((s) => ({ key: s.key, header: s.label, render: (r) => word(r.rule, s.key), hideable: true })),
      {
        key: 'grace',
        header: 'Own grace (min)',
        hideable: true,
        render: (r) => (
          <Text size="sm" c={graceSummary(r.rule) ? undefined : 'dimmed'}>
            {graceSummary(r.rule) || 'Policy'}
          </Text>
        ),
      },
      {
        key: 'otRule',
        header: 'Auto OT Rule',
        hideable: true,
        csv: (r) => otRuleText(r.rule.otPolicy) || 'Company',
        render: (r) => (
          <Text size="sm" c={otRuleText(r.rule.otPolicy) ? undefined : 'dimmed'}>
            {otRuleText(r.rule.otPolicy) || 'Company'}
          </Text>
        ),
      },
    ],
    [],
  );
  return (
    <Stack gap="xl">
      <Stack gap="md">
        <SectionTitle hint="How each person clocks in, and what the late penalty, the reports and payroll do for them. Select a person to change their rules; never your own.">
          Attendance permission and rules
        </SectionTitle>
        <StatStrip
          stats={[
            { key: 'all', label: 'People', value: counts.all ?? 0, help: 'Active employees.', onClick: () => setF({ tab: 'all' }) },
            {
              key: 'skip',
              label: 'Skip penalty',
              value: counts.skipPenalty ?? 0,
              help: 'People no late penalty is calculated for.',
              onClick: () => setF({ tab: 'skipPenalty' }),
              active: tab === 'skipPenalty',
            },
            {
              key: 'fence',
              label: 'Geofencing',
              value: counts.geofence ?? 0,
              help: 'People whose phone or browser punch must be at the work location.',
              onClick: () => setF({ tab: 'geofence' }),
              active: tab === 'geofence',
            },
            {
              key: 'absent',
              label: 'No absent deduction',
              value: counts.noAbsentDeduction ?? 0,
              help: 'People whose absent days are not deducted from pay.',
              onClick: () => setF({ tab: 'noAbsentDeduction' }),
              active: tab === 'noAbsentDeduction',
            },
          ]}
        />
        <Group gap="sm" align="flex-end">
          <TextInput
            label="Search"
            placeholder="Name or EID"
            leftSection={<IconSearch size={14} stroke={1.6} />}
            value={f.q}
            onChange={(e) => setF({ q: e.currentTarget.value })}
          />
          <Select
            label="Branch"
            placeholder="All branches"
            clearable
            data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            value={f.branch || null}
            onChange={(v) => setF({ branch: v ?? '' })}
          />
        </Group>
        <Tabs value={tab} onChange={(v) => v && setF({ tab: v })}>
          <ScrollArea type="auto" scrollbars="x" offsetScrollbars>
            <Tabs.List style={{ flexWrap: 'nowrap' }}>
              {RULE_TABS.map((t) => (
                <Tabs.Tab key={t.value} value={t.value}>
                  {t.label}{' '}
                  <Text span c="dimmed" size="sm" className="num">
                    {counts[t.value] ?? 0}
                  </Text>
                </Tabs.Tab>
              ))}
            </Tabs.List>
          </ScrollArea>
        </Tabs>
        <DataTable
          rows={rows}
          rowKey={(r) => r.employeeId}
          loading={list.loading}
          error={list.error}
          onRetry={list.reload}
          onRowClick={(r) => setEditing(r)}
          rowLabel={(r) => `Attendance rules of ${r.name}`}
          columns={columns}
          columnsId="attendance-rules"
          pageSize={50}
          defaultSort={{ key: 'emp', dir: 'asc' }}
          emptyTitle={tab === 'all' ? 'Nobody matches' : 'Nobody in this tab'}
          emptyHint={tab === 'all' ? 'Try another search or branch.' : 'Nobody has this rule switched on.'}
        />
      </Stack>
      <RulesImport onImported={() => void list.reload()} />
      <AttendanceRuleDrawer row={editing} onClose={() => setEditing(null)} onSaved={() => void list.reload()} />
    </Stack>
  );
}
