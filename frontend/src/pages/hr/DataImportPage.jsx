import {
  Alert,
  Button,
  FileButton,
  Group,
  List,
  MultiSelect,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Stepper,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { IconArrowLeft, IconDownload, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { imports as importApi } from '../../api';
import { people } from '../../api/people';
import { workforce } from '../../api/workforce';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import {
  DATED_KINDS,
  DATE_SYSTEMS,
  SELECTIVE_CATEGORIES,
  STEPS,
  changeText,
  defaultOptions,
  fileProblem,
  groupKinds,
  importAction,
  jobStatus,
  missingChoice,
  nextStepText,
  rowFilters,
  rowStatus,
  stepOf,
  templateFilename,
  templateQuery,
  uploadOptions,
} from '../../lib/dataImport';
import { fmtAd, nptDateOf, plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

function Status({ s }) {
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

/** The options a kind asks for before its template downloads (Rigo's import options and the pay filters). */
function KindOptions({ kind, value, onChange }) {
  const set = (k) => (v) => onChange({ ...value, [k]: v });
  const fieldsCategory = kind === 'selective' ? value.category : kind === 'pay' ? 'fixed_income' : null;
  const fields = useQuery(() => (fieldsCategory ? importApi.fields(fieldsCategory) : Promise.resolve({ fields: [] })), [fieldsCategory]);
  const structure = useQuery(() => (kind === 'pay' ? people.structure() : Promise.resolve(null)), [kind]);
  const categories = useQuery(() => (kind === 'pay' ? workforce.categories() : Promise.resolve(null)), [kind]);
  const options = (fields.data?.fields ?? []).map((f) => ({ value: f.key, label: f.label }));
  const dates = (
    <SegmentedControl size="xs" data={DATE_SYSTEMS} value={value.dateSystem} onChange={set('dateSystem')} aria-label="Dates in the sheet" />
  );
  if (kind === 'basic')
    return (
      <Group gap="sm" wrap="wrap">
        {dates}
        <SegmentedControl
          size="xs"
          aria-label="Employees in the sheet"
          data={[
            { value: 'active', label: 'Active employees' },
            { value: 'retired', label: 'Retired employees' },
          ]}
          value={value.employees}
          onChange={set('employees')}
        />
      </Group>
    );
  if (kind === 'selective')
    return (
      <Stack gap="xs">
        <Select
          label="Category"
          data={SELECTIVE_CATEGORIES}
          value={value.category}
          allowDeselect={false}
          onChange={(v) => onChange({ ...value, category: v, fields: [] })}
        />
        <MultiSelect
          label={value.category === 'fixed_income' ? 'Pay heads' : 'Fields'}
          data={options}
          value={value.fields}
          onChange={set('fields')}
          searchable
          placeholder="Choose what the sheet holds"
        />
        {dates}
      </Stack>
    );
  if (kind === 'pay') {
    const branches = (structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
    const units = (structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }));
    const cats = (categories.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name_en }));
    return (
      <Stack gap="xs">
        <Text size="xs" c="dimmed">
          The template lists the people you filter, with their current amounts.
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          <Select label="Branch" data={branches} value={value.branchId || null} onChange={(v) => set('branchId')(v ?? '')} clearable />
          <Select label="Department" data={units} value={value.orgUnitId || null} onChange={(v) => set('orgUnitId')(v ?? '')} clearable />
          <Select label="Job status" data={cats} value={value.categoryId || null} onChange={(v) => set('categoryId')(v ?? '')} clearable />
          <TextInput label="Level" value={value.level} onChange={(e) => set('level')(e.currentTarget.value)} />
        </SimpleGrid>
        <MultiSelect
          label="Pay heads"
          description="Leave empty for the heads people are paid today."
          data={options}
          value={value.heads}
          onChange={set('heads')}
          searchable
        />
        <TextInput
          label="Reason"
          description="Kept in each person’s salary history."
          placeholder="Pay information import"
          value={value.reason}
          onChange={(e) => set('reason')(e.currentTarget.value)}
        />
        {dates}
      </Stack>
    );
  }
  if (DATED_KINDS.includes(kind)) return dates;
  return null;
}

function KindCard({ kind, onOpen, onChanged }) {
  const [opts, setOpts] = useState(() => defaultOptions(kind.key));
  const [busy, setBusy] = useState(false);
  const [cancel, setCancel] = useState(false);
  const open = kind.openJob;
  const missing = missingChoice(kind.key, opts);
  const download = async () => {
    try {
      await importApi.template(kind.key, templateQuery(kind.key, opts), templateFilename(kind.key));
    } catch (e) {
      toast.err(e, 'Not downloaded');
    }
  };
  const upload = async (file) => {
    const problem = fileProblem(file);
    if (problem) {
      toast.err(new Error(problem), 'Not uploaded');
      return;
    }
    setBusy(true);
    try {
      const r = await importApi.upload(kind.key, uploadOptions(kind.key, opts), file);
      onOpen(r.job.id);
    } catch (e) {
      toast.err(e, 'Not uploaded');
      onChanged();
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <div>
          <Title order={3} size="h5">
            {kind.label}
          </Title>
          <Text size="sm" c="dimmed">
            {kind.description}
          </Text>
        </div>
        {open ? (
          <Stack gap={6}>
            <Group gap="xs">
              <Text size="sm" fw={500}>
                Import in progress
              </Text>
              <Status s={jobStatus(open.status)} />
            </Group>
            <Text size="xs" c="dimmed">
              {open.filename} · {open.total} {plural(open.total, 'row', 'rows')} · uploaded by {open.createdBy?.name ?? 'someone'} on{' '}
              {fmtAd(nptDateOf(open.createdAt))}
            </Text>
            <Group gap="xs">
              <Button size="xs" onClick={() => onOpen(open.id)}>
                Open
              </Button>
              <Button size="xs" variant="default" onClick={() => setCancel(true)}>
                Cancel import
              </Button>
            </Group>
            <ConfirmDialog
              opened={cancel}
              title="Cancel this import?"
              message="Nothing from this sheet has been imported. Cancelling lets you upload another sheet of this kind."
              confirmLabel="Cancel import"
              onClose={() => setCancel(false)}
              onConfirm={async () => {
                try {
                  await importApi.cancel(open.id);
                  setCancel(false);
                  onChanged();
                } catch (e) {
                  toast.err(e);
                }
              }}
            />
          </Stack>
        ) : (
          <>
            <KindOptions kind={kind.key} value={opts} onChange={setOpts} />
            {missing ? (
              <Text size="xs" c="dimmed">
                {missing}
              </Text>
            ) : null}
            <Group gap="xs">
              <Button
                size="xs"
                variant="default"
                leftSection={<IconDownload size={14} stroke={1.6} />}
                disabled={!!missing}
                onClick={download}
              >
                Download template
              </Button>
              <FileButton accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={upload}>
                {(props) => (
                  <Button {...props} size="xs" loading={busy} disabled={!!missing} leftSection={<IconUpload size={14} stroke={1.6} />}>
                    Upload sheet
                  </Button>
                )}
              </FileButton>
            </Group>
          </>
        )}
      </Stack>
    </Paper>
  );
}

function rowDetails(r) {
  if (r.issues.length) return r.issues;
  return [...r.changes.map(changeText), ...r.warnings];
}

function JobView({ id, onBack }) {
  const [rows, setRows] = useState('all');
  const q = useQuery(() => importApi.job(id, rows), [id, rows]);
  const [busy, setBusy] = useState(false);
  const [cancel, setCancel] = useState(false);
  const job = q.data?.job;
  const action = importAction(job);
  const run = async () => {
    setBusy(true);
    try {
      const r = await importApi.apply(id);
      const j = r.job;
      if (j.status === 'submitted') toast.ok('Sent for approval. Another user imports it.');
      else toast.ok(`${j.applied} ${plural(j.applied, 'row', 'rows')} imported.`);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not imported');
      await q.reload();
    } finally {
      setBusy(false);
    }
  };
  const columns = [
    { key: 'row', header: 'Row', render: (r) => <span className="num">{r.row}</span>, sortValue: (r) => r.row },
    ...(job?.columns ?? []).map((c) => ({ key: c.key, header: c.label, render: (r) => r.display?.[c.key] || '—' })),
    { key: 'status', header: 'Status', render: (r) => <Status s={rowStatus(r.status)} /> },
    {
      key: 'details',
      header: 'Issues and changes',
      render: (r) => {
        const lines = rowDetails(r);
        if (!lines.length) return '—';
        return (
          <List size="xs" spacing={2}>
            {lines.map((l, i) => (
              <List.Item key={i}>{l}</List.Item>
            ))}
          </List>
        );
      },
    },
  ];
  return (
    <Stack gap="md">
      <Group>
        <Button variant="subtle" size="xs" leftSection={<IconArrowLeft size={14} stroke={1.6} />} onClick={onBack}>
          All imports
        </Button>
      </Group>
      {job ? (
        <>
          <Stepper active={stepOf(job)} size="sm" iconSize={28} allowNextStepsSelect={false}>
            {STEPS.map((s) => (
              <Stepper.Step key={s} label={s} />
            ))}
          </Stepper>
          <Paper withBorder radius="md" p="md">
            <Stack gap="xs">
              <Group justify="space-between" wrap="wrap">
                <div>
                  <Title order={3} size="h5">
                    {job.kindLabel}
                  </Title>
                  <Text size="xs" c="dimmed">
                    {job.filename} · uploaded by {job.createdBy?.name ?? 'someone'} on {fmtAd(nptDateOf(job.createdAt))}
                    {job.optionText.length ? ` · ${job.optionText.join(' · ')}` : ''}
                  </Text>
                </div>
                <Status s={jobStatus(job.status)} />
              </Group>
              <Group gap="xl" className="num">
                <Text size="sm">Total {job.total}</Text>
                <Text size="sm">OK {job.ok}</Text>
                {job.unchanged ? <Text size="sm">No change {job.unchanged}</Text> : null}
                <Text size="sm">Issues {job.issues}</Text>
              </Group>
              <Text size="sm">{nextStepText(job)}</Text>
              {job.notes.length ? (
                <Alert variant="light" color="gray">
                  {job.notes.join(' ')}
                </Alert>
              ) : null}
              <Group gap="xs">
                {action ? (
                  <Button loading={busy} onClick={run}>
                    {action.label}
                  </Button>
                ) : null}
                {job.canCancel ? (
                  <Button variant="default" onClick={() => setCancel(true)}>
                    Cancel import
                  </Button>
                ) : null}
              </Group>
            </Stack>
          </Paper>
          <SegmentedControl data={rowFilters(job)} value={rows} onChange={setRows} aria-label="Rows to show" />
        </>
      ) : null}
      <DataTable
        rows={q.data?.rows ?? []}
        rowKey={(r) => r.row}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={rows === 'issues' ? 'No issues' : 'No rows'}
        emptyHint={rows === 'issues' ? 'Every row of the sheet reads well.' : 'No row of the sheet is in this view.'}
        columns={columns}
      />
      <ConfirmDialog
        opened={cancel}
        title="Cancel this import?"
        message="Nothing from this sheet has been imported. Cancelling lets you upload another sheet of this kind."
        confirmLabel="Cancel import"
        onClose={() => setCancel(false)}
        onConfirm={async () => {
          try {
            await importApi.cancel(id);
            setCancel(false);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}

/**
 * Settings › Data import (docs/rigo-parity EV-1): one card per kind with its template and upload, then the job's Verify
 * and Import steps. `only` limits the page to some kinds (Payroll › Import salaries shows the pay import alone).
 */
export default function DataImportPage({ only = null }) {
  const [params, setParams] = useSearchParams();
  const jobId = params.get('job');
  const kinds = useQuery(() => importApi.kinds(), [jobId]);
  const list = (kinds.data?.kinds ?? []).filter((k) => !only || only.includes(k.key));
  const openJob = (id) => setParams({ job: id });
  const back = () => setParams({});
  const pay = !!only && only.includes('pay');
  return (
    <Stack gap="lg">
      <PageHeader
        title={pay ? 'Import salaries' : 'Data import'}
        subtitle={
          pay
            ? 'Each person’s salary structure and pay heads from a sheet: for the go-live load and for changes to many people at once.'
            : 'Bring people, their history and the company’s structure into Empora from a spreadsheet: download the template, fill it in, upload it, check every row, then import.'
        }
      />
      {jobId ? (
        <JobView id={jobId} onBack={back} />
      ) : (
        <>
          {kinds.error ? (
            <Alert variant="light" color="red">
              {kinds.error.message}
            </Alert>
          ) : null}
          {groupKinds(list).map((g) => (
            <Stack key={g.group} gap="sm">
              {only ? null : (
                <Title order={2} size="h4">
                  {g.group}
                </Title>
              )}
              <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
                {g.kinds.map((k) => (
                  <KindCard key={k.key} kind={k} onOpen={openJob} onChanged={kinds.reload} />
                ))}
              </SimpleGrid>
            </Stack>
          ))}
        </>
      )}
    </Stack>
  );
}
