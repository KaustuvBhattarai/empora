import { Alert, Button, FileButton, Group, Select, Stack, Text } from '@mantine/core';
import { IconDownload, IconRoute, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { flows } from '../../api/flows';
import { DataTable } from '../DataTable';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';
import { CHECK_STATES, checkQuery, checkState, levelCells, planSummary } from '../../lib/flowCheck';
import { toast } from '../../lib/toast';

const LEVEL_COLUMNS = [0, 1, 2].map((i) => ({
  key: `l${i + 1}`,
  header: `Step ${i + 1}`,
  minWidth: 160,
  render: (r) => <Text size="sm">{levelCells(r)[i]}</Text>,
}));

/** Check & preview: one row per employee and request type, with the approvers of steps 1 to 3 and a state (AD-4). */
export function VerifyTable({ types, lk }) {
  const [f, setF] = useState({ objectType: 'leave_request' });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const run = async () => {
    setBusy(true);
    try {
      setResult(await flows.verifyRows(checkQuery(f)));
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="sm">
      <Text fw={600}>Who approves for each employee</Text>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label="Request type"
          w={200}
          clearable
          placeholder="All types"
          data={types.map((t) => ({ value: t.objectType, label: t.label }))}
          value={f.objectType ?? null}
          onChange={set('objectType')}
        />
        <Select
          label="Branch"
          w={170}
          clearable
          placeholder="All"
          data={lk.branches}
          value={f.branchId ?? null}
          onChange={set('branchId')}
        />
        <Select
          label="Department"
          w={170}
          clearable
          placeholder="All"
          data={lk.units}
          value={f.orgUnitId ?? null}
          onChange={set('orgUnitId')}
        />
        <Select
          label="Designation"
          w={170}
          clearable
          placeholder="All"
          data={lk.designations}
          value={f.designationId ?? null}
          onChange={set('designationId')}
        />
        <Select
          label="State"
          w={170}
          clearable
          placeholder="All"
          data={CHECK_STATES.map((s) => ({ value: s.value, label: s.label }))}
          value={f.state ?? null}
          onChange={set('state')}
        />
        <Button loading={busy} leftSection={<IconRoute size={16} stroke={1.6} />} onClick={run}>
          Check
        </Button>
        <Button
          variant="default"
          leftSection={<IconDownload size={16} stroke={1.6} />}
          onClick={() => flows.verifyCsv(checkQuery(f)).catch(toast.err)}
        >
          Download CSV
        </Button>
      </Group>
      {result ? (
        <DataTable
          rows={result.rows}
          rowKey={(r) => `${r.employeeId}:${r.objectType}`}
          caption="Approval check"
          pageSize={50}
          emptyTitle="No employees match these filters"
          columns={[
            { key: 'name', header: 'Employee', sortValue: (r) => r.name, render: (r) => `${r.name} (${r.empCode})` },
            { key: 'type', header: 'Request type', sortValue: (r) => r.typeLabel, render: (r) => r.typeLabel },
            {
              key: 'flow',
              header: 'Flow',
              sortValue: (r) => r.flow,
              render: (r) => (
                <Stack gap={0}>
                  <Text size="sm">{r.flow}</Text>
                  {r.ties.length ? (
                    <Text size="xs" c="dimmed">
                      Tied with {r.ties.filter((n) => n !== r.flow).join(', ')}
                    </Text>
                  ) : null}
                </Stack>
              ),
            },
            ...LEVEL_COLUMNS,
            {
              key: 'state',
              header: 'State',
              nowrap: true,
              sortValue: (r) => r.state,
              render: (r) => {
                const s = checkState(r.state);
                return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
              },
            },
          ]}
        />
      ) : null}
    </Stack>
  );
}

/** "Import from Rigo": Rigo's per-employee chains as default chains and flows, previewed first; and the comparison. */
export function RigoImportSheet({ opened, onClose, onApplied }) {
  const [text, setText] = useState(null);
  const [name, setName] = useState('');
  const [plan, setPlan] = useState(null);
  const [cmp, setCmp] = useState(null);
  const [busy, setBusy] = useState(false);
  const act = async (fn) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} title="Import approval chains from Rigo" position="right" size="xl">
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Rigo&apos;s Approval Rule Verification as CSV: emp_code, request_type, l1, l2, l3. A level is an employee code, a position (line
          manager, department head, branch head, HR) or two codes separated by ; when either may approve. Load managers and heads first, and
          give every named approver an account.
        </Text>
        <Group gap="sm">
          <FileButton
            accept=".csv,text/csv"
            onChange={async (file) => {
              if (!file) return;
              const csv = await file.text();
              setName(file.name);
              setText(csv);
              setCmp(null);
              await act(async () => setPlan(await flows.migratePreview(csv)));
            }}
          >
            {(props) => (
              <Button {...props} variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} loading={busy}>
                Choose file
              </Button>
            )}
          </FileButton>
          {name ? (
            <Text size="sm" c="dimmed">
              {name}
            </Text>
          ) : null}
        </Group>
        {plan?.errors?.length ? (
          <Alert color="red" variant="light" title={`${plan.errors.length} rows need fixing`}>
            {plan.errors.slice(0, 50).map((e) => (
              <Text key={`${e.row}:${e.message}`} size="sm">
                Row {e.row}: {e.message}
              </Text>
            ))}
          </Alert>
        ) : null}
        {plan ? (
          <>
            <Text size="sm">{planSummary(plan)}</Text>
            <DataTable
              rows={plan.types.flatMap((t) => [
                { id: `${t.objectType}:default`, type: t.typeLabel, name: 'Default chain', steps: t.defaultLabel, people: t.onDefault },
                ...t.flows.map((fl) => ({
                  id: `${t.objectType}:${fl.name}`,
                  type: t.typeLabel,
                  name: fl.name,
                  steps: fl.stepsLabel,
                  people: fl.people,
                })),
              ])}
              rowKey={(r) => r.id}
              caption="What Apply sets"
              pageSize={50}
              columns={[
                { key: 'type', header: 'Request type', render: (r) => r.type },
                { key: 'name', header: 'Flow', render: (r) => r.name },
                { key: 'steps', header: 'Steps', render: (r) => r.steps },
                { key: 'people', header: 'People', align: 'right', render: (r) => <span className="num">{r.people}</span> },
              ]}
            />
          </>
        ) : null}
        {cmp ? (
          <DataTable
            rows={cmp.rows}
            rowKey={(r) => `${r.row}`}
            caption={`Compared: ${cmp.counts.match} match, ${cmp.counts.differs} differ`}
            pageSize={50}
            columns={[
              { key: 'emp', header: 'Employee', render: (r) => r.empCode },
              { key: 'type', header: 'Request type', render: (r) => r.typeLabel },
              { key: 'rigo', header: 'Rigo', render: (r) => r.rigo.filter(Boolean).join(' → ') },
              { key: 'empora', header: 'Empora', render: (r) => r.empora.join(' → ') },
              {
                key: 'result',
                header: 'Result',
                render: (r) => (
                  <StatusPill tone={r.result === 'match' ? 'success' : 'warning'}>{r.result === 'match' ? 'Match' : r.why}</StatusPill>
                ),
              },
            ]}
          />
        ) : null}
        <Group justify="flex-end" gap="xs">
          <Button variant="default" disabled={!text} loading={busy} onClick={() => act(async () => setCmp(await flows.compare(text)))}>
            Compare with Empora
          </Button>
          <Button
            loading={busy}
            disabled={!plan || plan.errors.length > 0 || !plan.types.length}
            onClick={() =>
              act(async () => {
                const r = await flows.migrateApply(text);
                toast.ok(`Applied: ${r.defaults} default chains, ${r.created} new flows, ${r.updated} updated.`);
                onApplied();
              })
            }
          >
            Apply
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
