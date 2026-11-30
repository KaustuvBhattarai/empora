import {
  Alert,
  Badge,
  Button,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { IconAlertTriangle, IconDownload, IconHistory, IconPlus, IconTable, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { amountLabel } from '../../components/pay/rateHeads';
import { NPT_OFFSET_MIN, addDays, fmtAd, fmtMoney, fmtTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** "[2026-01-01,2026-04-01)" → "1 Jan 2026 to 31 Mar 2026"; open-ended ranges read "From 1 Jan 2026". */
function validLabel(range) {
  const m = /^([[(])(\d{4}-\d{2}-\d{2})?,\s*(\d{4}-\d{2}-\d{2})?([)\]])$/.exec(range.trim());
  if (!m) return range;
  const from = m[2] ? (m[1] === '(' ? addDays(m[2], 1) : m[2]) : null;
  const to = m[3] ? (m[4] === ')' ? addDays(m[3], -1) : m[3]) : null;
  if (from && to) return `${fmtAd(from)} to ${fmtAd(to)}`;
  if (from) return `From ${fmtAd(from)}`;
  return to ? `Until ${fmtAd(to)}` : 'Always';
}

function Amounts({ value }) {
  if (!value)
    return (
      <Text size="sm" c="dimmed">
        Not recorded
      </Text>
    );
  return (
    <Stack gap={2} align="flex-end">
      {Object.entries(value).map(([k, v]) => (
        <Group key={k} gap={8} wrap="nowrap">
          <Text size="xs" c="dimmed">
            {k}
          </Text>
          <Text size="sm" className="num">
            {fmtMoney(v, { currency: false })}
          </Text>
        </Group>
      ))}
    </Stack>
  );
}

/** A timestamp as its Nepal date and time. */
const stamp = (iso) =>
  iso ? `${fmtAd(new Date(Date.parse(iso) + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10))} at ${fmtTime(iso)}` : '—';
const fromTo = (r) => (r.to ? `${fmtAd(r.from)} to ${fmtAd(r.to)}` : `From ${fmtAd(r.from)}`);

/** One person's salary history: versions replaced by a later assignment and every change, with its amounts (SEC-C-04). */
function SalaryHistory({ employeeId }) {
  const h = useQuery(() => payApi.assignmentHistory(employeeId), [employeeId]);
  const replaced = h.data?.replaced ?? [];
  const changes = h.data?.changes ?? [];
  return (
    <Stack gap="sm">
      <Group gap="xs">
        <IconHistory size={18} stroke={1.6} />
        <Title order={4}>Salary history</Title>
      </Group>
      <Text size="sm" c="dimmed">
        What each new assignment replaced, kept exactly as it was, and who changed the salary when. Only payroll users see this.
      </Text>
      <DataTable
        rows={replaced}
        rowKey={(r) => `${r.changedAt}-${r.from}-${r.change}`}
        loading={h.loading}
        error={h.error}
        onRetry={h.reload}
        emptyTitle="Nothing replaced yet"
        emptyHint="When a new assignment starts, the one in force is ended the day before and kept here; one that starts on or before an existing assignment replaces it, which is kept here too."
        columns={[
          {
            key: 'change',
            header: 'What happened',
            render: (r) => (
              <Stack gap={2}>
                <Badge variant="light" color={r.change === 'superseded' ? 'orange' : 'gray'}>
                  {r.change === 'superseded' ? 'Replaced' : 'Ended'}
                </Badge>
                <Text size="xs" c="dimmed">
                  by the assignment from {fmtAd(r.replacedFrom)}
                </Text>
              </Stack>
            ),
          },
          {
            key: 'range',
            header: 'Was effective',
            render: (r) => (
              <Stack gap={2}>
                <Text size="sm">{fromTo(r)}</Text>
                {r.toAfter ? (
                  <Text size="xs" c="dimmed">
                    now ends {fmtAd(r.toAfter)}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          { key: 'structure', header: 'Structure', render: (r) => `${r.structureCode} v${r.version}` },
          { key: 'amounts', header: 'Amounts (NPR)', align: 'right', render: (r) => <Amounts value={r.baseAmounts} /> },
          {
            key: 'by',
            header: 'Changed',
            render: (r) => (
              <Stack gap={2}>
                <Text size="sm">{r.changedBy ?? '—'}</Text>
                <Text size="xs" c="dimmed">
                  {stamp(r.changedAt)}
                </Text>
              </Stack>
            ),
          },
        ]}
      />
      {changes.length ? (
        <Paper withBorder p="md">
          <Text fw={600} size="sm" mb="xs">
            Changes
          </Text>
          <Stack gap="xs">
            {changes.map((c, i) => (
              <Group key={i} justify="space-between" align="flex-start" wrap="nowrap">
                <div>
                  <Text size="sm">
                    {c.from ? `Salary from ${fmtAd(c.from)}` : 'Salary change'}
                    {c.requestedBy ? `, set by ${c.requestedBy} and approved by ${c.by ?? 'another HR user'}` : c.by ? `, by ${c.by}` : ''}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {stamp(c.at)}
                    {c.reason ? `; ${c.reason}${c.importJobId ? ' (salary import)' : ''}` : ''}
                    {c.replaced?.length
                      ? `; replaced ${c.replaced.length} earlier ${c.replaced.length === 1 ? 'version' : 'versions'}`
                      : ''}
                    {c.amountsRecorded ? '' : '; amounts not recorded (changed before this version)'}
                  </Text>
                </div>
                <Amounts value={c.baseAmounts} />
              </Group>
            ))}
          </Stack>
        </Paper>
      ) : null}
    </Stack>
  );
}

export default function AssignmentsPage() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [employeeId, setEmployeeId] = useState(params.get('employeeId'));
  const q = useQuery(() => payApi.assignments(employeeId ?? undefined), [employeeId]);
  const structs = useQuery(() => payApi.structures(), []);
  const [open, setOpen] = useState(false);
  const [emp, setEmp] = useState(employeeId);
  const [ver, setVer] = useState(null);
  const [from, setFrom] = useState(todayNpt());
  const [amounts, setAmounts] = useState({});
  // A daily or hourly wage (docs/industrial-baseline.md §6): BASIC is the rate times the days or hours paid.
  const [basis, setBasis] = useState('monthly');
  const [rate, setRate] = useState('');
  const [busy, setBusy] = useState(false);
  const versions = (structs.data?.structures ?? []).flatMap((s) =>
    (s.versions ?? []).map((v) => ({ value: v.id, label: `${s.code} v${v.version}`, codes: v.components.map((c) => c.code) })),
  );
  const allCodes = versions.find((v) => v.value === ver)?.codes ?? [];
  // Rate heads (PS-21): the amount is a rate per day, hour or unit.
  const comps = useQuery(() => payApi.components(), []);
  const rateOf = (code) => (comps.data?.components ?? []).find((c) => c.code === code)?.rate_basis ?? null;
  const codes = basis === 'monthly' ? allCodes : allCodes.filter((c) => c !== 'BASIC');
  // Heads from the defined pay matrix (PS-25): paid the cell for the employee's level and grade, with no amount here.
  const [matrixCodes, setMatrixCodes] = useState([]);
  const matrixable = codes.filter((c) => {
    const h = (comps.data?.components ?? []).find((x) => x.code === c);
    return h && h.type === 'earning' && !h.formula && !h.statutory;
  });
  const lockedThrough = q.data?.lockedThrough;
  const backdated = !!(lockedThrough && from && from <= lockedThrough);
  const save = async () => {
    setBusy(true);
    try {
      const base = {};
      for (const [k, v] of Object.entries(amounts))
        if (codes.includes(k) && !matrixCodes.includes(k) && /^\d+(\.\d{1,2})?$/.test(v)) base[k] = v;
      const r = await payApi.assign({
        employeeId: emp,
        structureVersionId: ver,
        from: from,
        baseAmounts: base,
        wageBasis: basis,
        wageRate: basis === 'monthly' ? null : String(rate),
        ...(matrixCodes.length ? { matrixCodes: matrixCodes.filter((c) => codes.includes(c)) } : {}),
      });
      toast.ok(
        r?.backdated
          ? 'Backdated: sent for a second HR approval. Once approved, an arrears run pays or recovers the difference for the locked months.'
          : r?.pending
            ? 'Sent for a second HR approval. The salary applies once another HR user approves it.'
            : 'Salary assigned.',
      );
      setOpen(false);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Salary assignments"
        subtitle="Which salary structure each person is on, and their fixed monthly amounts. A new assignment ends the previous one the day before it starts; what it replaces is kept in the person's salary history."
        actions={
          <>
            <EmployeePicker value={employeeId} onChange={setEmployeeId} label="" status="all" />
            <Button
              variant="default"
              component={Link}
              to="/reports/builder?start=pay-master"
              leftSection={<IconTable size={16} stroke={1.6} />}
            >
              Pay master report
            </Button>
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => payApi.salariesCsv({}).catch((e) => toast.err(e, 'Not downloaded'))}
            >
              Download
            </Button>
            <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => nav('/payroll/import')}>
              Import
            </Button>
            <Button
              leftSection={<IconPlus size={16} stroke={1.6} />}
              onClick={() => {
                setEmp(employeeId);
                setOpen(true);
              }}
            >
              Assign salary
            </Button>
          </>
        }
      />
      <DataTable
        rows={q.data?.assignments ?? []}
        rowKey={(a) => `${a.employee_id}-${a.valid}`}
        loading={q.loading}
        error={q.error}
        emptyTitle="No salary assignments yet"
        emptyHint="Assign a salary structure and base amounts to each employee before running payroll."
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (a) => (
              <>
                <Text size="sm" fw={500}>
                  {a.name_en}
                </Text>
                <Text size="xs" c="dimmed">
                  {a.emp_code}
                </Text>
              </>
            ),
          },
          {
            key: 'structure',
            header: 'Structure',
            render: (a) => (
              <Text size="sm">
                {a.structure_code}{' '}
                <Text span c="dimmed" size="sm">
                  v{a.version}
                </Text>
              </Text>
            ),
          },
          {
            key: 'valid',
            header: 'Effective',
            render: (a) => (
              <Text size="sm" c="dimmed">
                {validLabel(a.valid)}
              </Text>
            ),
          },
          {
            key: 'amounts',
            header: 'Base amounts (NPR)',
            align: 'right',
            render: (a) => (
              <Stack gap={2} align="flex-end">
                {a.wage_basis && a.wage_basis !== 'monthly' ? (
                  <Text size="sm" fw={500}>
                    {a.wage_basis === 'daily' ? 'Daily' : 'Hourly'} wage {fmtMoney(a.wage_rate, { currency: false })}
                  </Text>
                ) : null}
                {Object.keys(a.base_amounts ?? {}).length || a.wage_basis === 'monthly' ? <Amounts value={a.base_amounts} /> : null}
              </Stack>
            ),
          },
        ]}
      />
      {employeeId ? <SalaryHistory employeeId={employeeId} /> : null}
      <Modal opened={open} onClose={() => setOpen(false)} title="Assign salary structure" size="lg" centered>
        <Stack>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <EmployeePicker value={emp} onChange={setEmp} required />
            <Select
              label="Structure version"
              value={ver}
              onChange={setVer}
              data={versions.map((v) => ({ value: v.value, label: v.label }))}
              required
            />
            <DateField label="Effective from" value={from} onChange={setFrom} required />
          </SimpleGrid>
          {backdated ? (
            <Alert variant="light" color="orange" icon={<IconAlertTriangle size={16} stroke={1.6} />} title="Backdated salary">
              It starts on or before {fmtAd(lockedThrough)}, the end of pay already locked. Another HR user must approve it, even with
              second approval switched off. Locked payslips stay as they are; once it applies, an arrears run pays or recovers the
              difference.
            </Alert>
          ) : null}
          <SegmentedControl
            value={basis}
            onChange={setBasis}
            data={[
              { value: 'monthly', label: 'Monthly salary' },
              { value: 'daily', label: 'Daily wage' },
              { value: 'hourly', label: 'Hourly wage' },
            ]}
          />
          {basis !== 'monthly' ? (
            <NumberInput
              label={basis === 'daily' ? 'Wage a day (NPR)' : 'Wage an hour (NPR)'}
              description={
                basis === 'daily'
                  ? 'BASIC is this rate times the days paid (Settings > Payroll says which days); overtime uses it divided by the hours of a wage day.'
                  : 'BASIC is this rate times the hours worked in normal time plus paid leave; overtime uses the same rate.'
              }
              required
              min={0}
              decimalScale={2}
              allowNegative={false}
              hideControls
              value={rate}
              onChange={(v) => setRate(v === '' ? '' : String(v))}
            />
          ) : null}
          {codes.length ? (
            <>
              <div>
                <Text size="sm" fw={500}>
                  Monthly amounts (NPR)
                </Text>
                <Text size="xs" c="dimmed">
                  Fill in fixed amounts such as BASIC, DA and ALLOWANCE. Leave calculated components (SSF, TDS, overtime) blank. A basic, or
                  basic plus DA, below the minimum wage in force (Payroll rules) is flagged when the payroll is calculated.
                </Text>
              </div>
              {matrixable.length ? (
                <MultiSelect
                  label="Paid from the pay matrix"
                  description="The cell for the employee's level and grade, in the version in force each month."
                  data={matrixable}
                  value={matrixCodes}
                  onChange={setMatrixCodes}
                  clearable
                />
              ) : null}
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                {codes.map((c) => (
                  <NumberInput
                    key={c}
                    disabled={matrixCodes.includes(c)}
                    placeholder={matrixCodes.includes(c) ? 'From the pay matrix' : 'e.g. 40,000.00'}
                    label={amountLabel(c, rateOf(c))}
                    value={amounts[c] ?? ''}
                    onChange={(v) => setAmounts({ ...amounts, [c]: v === '' ? '' : String(v) })}
                    min={0}
                    decimalScale={2}
                    allowNegative={false}
                    thousandSeparator=","
                    thousandsGroupStyle="lakh"
                    hideControls
                  />
                ))}
              </SimpleGrid>
            </>
          ) : (
            <Text size="sm" c="dimmed">
              Pick a structure version to enter its amounts.
            </Text>
          )}
          <Group justify="flex-end" mt="xs">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!emp || !ver || !from || (basis !== 'monthly' && !rate)} onClick={save}>
              Assign salary
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
