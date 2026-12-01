import { Button, Group, MultiSelect, NumberInput, Paper, Select, SegmentedControl, Stack, Switch, Text, TextInput } from '@mantine/core';
import { IconDownload, IconPlus } from '@tabler/icons-react';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { festival } from '../../api/festival';
import { workforce } from '../../api/workforce';
import { Drawer } from '@/components/Panel';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { countFromText, deductedSentence, eligibilityText } from '../../lib/festivalRule';
import { fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const EMPTY = {
  code: 'DASHAIN',
  name: 'Dashain allowance',
  baseCodes: ['BASIC'],
  rate: 1,
  bsMonth: '6',
  eligibilityDay: 1,
  eligibilityMonth: null,
  eligibilityFestival: null,
  countFrom: 'join',
  counting: 'service_days',
  fullAfterDays: 365,
  divisorDays: 365,
  minDays: 0,
  deductUnpaid: false,
  deductAbsent: false,
  deductStopPay: false,
  excludeLeavingBefore: true,
  categoryIds: [],
  payMode: 'separate',
  active: true,
};
const MONTHS = BS_MONTH_NAMES_EN.map((m, i) => ({ value: String(i + 1), label: m }));
const ELIGIBILITY_MONTHS = [{ value: '0', label: 'The payment month' }, ...MONTHS];
const REMARK_TONE = { Full: 'success', 'Pro rata': 'info', Excluded: 'neutral' };

function currentFy() {
  const bs = safeAdToBs(todayNpt());
  return bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
}

/** A rule's settings as sentences, the way the form reads. */
function sentences(r, festivalDays) {
  const month = BS_MONTH_NAMES_EN[r.bsMonth - 1];
  const on = eligibilityText(r, festivalDays);
  const inMonth = !r.eligibilityMonth || r.eligibilityMonth === r.bsMonth;
  const share = Number(r.rate) === 1 ? 'one month of' : `${Number(r.rate) * 100}% of`;
  const when =
    inMonth && !r.eligibilityFestival ? on : `the eligibility date, or on the last day of ${month} when that date falls outside ${month}`;
  const out = [`Pays ${share} ${r.baseCodes.join(' + ')}, as it stands on ${when}.`];
  if (r.counting === 'service_days') {
    out.push(
      `Counts days of service from ${countFromText(r)} up to ${on}: in full from ${r.fullAfterDays} days, otherwise days ÷ ${r.divisorDays}.`,
    );
    if (r.minDays > 0) out.push(`Nobody with fewer than ${r.minDays} days gets it.`);
    out.push(deductedSentence(r));
  } else {
    out.push('Counts months of service in the fiscal year ÷ 12 (Labour Act s.37(3)).');
  }
  out.push(r.excludeLeavingBefore ? `People leaving before ${on} get nothing.` : 'Leavers are paid for their days.');
  out.push(r.payMode === 'separate' ? 'Paid in a pay run of its own.' : `Paid with the ${month} salary.`);
  return out.join(' ');
}

function RuleDrawer({ rule, onClose, onSaved, categories, festivalDays }) {
  const [f, setF] = useState(() => ({
    ...(rule?.id ? rule : EMPTY),
    bsMonth: String(rule?.id ? rule.bsMonth : EMPTY.bsMonth),
    eligibilityMonth: rule?.eligibilityMonth ? String(rule.eligibilityMonth) : '0',
  }));
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        name: f.name.trim(),
        baseCodes: f.baseCodes,
        rate: String(f.rate),
        bsMonth: Number(f.bsMonth),
        eligibilityDay: Number(f.eligibilityDay),
        eligibilityMonth: Number(f.eligibilityMonth) || null,
        eligibilityFestival: f.eligibilityFestival || null,
        countFrom: f.countFrom,
        counting: f.counting,
        fullAfterDays: Number(f.fullAfterDays),
        divisorDays: Number(f.divisorDays),
        minDays: Number(f.minDays),
        deductUnpaid: f.deductUnpaid,
        deductAbsent: f.deductAbsent,
        deductStopPay: f.deductStopPay,
        excludeLeavingBefore: f.excludeLeavingBefore,
        categoryIds: f.categoryIds,
        payMode: f.payMode,
        active: f.active,
      };
      if (rule?.id) await festival.update(rule.id, body);
      else await festival.create({ ...body, code: f.code.trim().toUpperCase() });
      toast.ok('Festival rule saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} position="right" size="md" title={rule?.id ? `Edit ${rule.name}` : 'Add a festival rule'}>
      <Stack gap="md">
        <TextInput label="Name" required value={f.name} onChange={(e) => set('name')(e.currentTarget.value)} />
        {rule?.id ? null : (
          <TextInput label="Code" required value={f.code} onChange={(e) => set('code')(e.currentTarget.value.toUpperCase())} />
        )}
        <MultiSelect
          label="Rate of these heads"
          description="Their full monthly amounts, not prorated: on the eligibility date when it is in the payment month, else on the payment month's last day."
          data={['BASIC', 'DA', 'ALLOWANCE', ...f.baseCodes].filter((v, i, a) => a.indexOf(v) === i)}
          searchable
          value={f.baseCodes}
          onChange={set('baseCodes')}
        />
        <NumberInput
          label="Rate"
          description="1 is one month of them."
          min={0.0001}
          max={10}
          decimalScale={4}
          value={f.rate}
          onChange={set('rate')}
        />
        <Select label="Payment month" data={MONTHS} value={f.bsMonth} onChange={(v) => v && set('bsMonth')(v)} allowDeselect={false} />
        <Group grow>
          <Select
            label="Eligibility month"
            data={ELIGIBILITY_MONTHS}
            value={f.eligibilityMonth}
            onChange={(v) => set('eligibilityMonth')(v ?? '0')}
            allowDeselect={false}
          />
          <NumberInput label="Eligibility day" min={1} max={32} value={f.eligibilityDay} onChange={set('eligibilityDay')} />
        </Group>
        <Select
          label="Or a festival day"
          description="Where the holiday calendar dates it, it is the eligibility date; in other years the month and day above are."
          clearable
          searchable
          data={festivalDays.map((d) => ({ value: d.key, label: d.name }))}
          value={f.eligibilityFestival}
          onChange={set('eligibilityFestival')}
        />
        <SegmentedControl
          value={f.counting}
          onChange={set('counting')}
          data={[
            { value: 'service_days', label: 'Days of service' },
            { value: 'fy_months', label: 'Months in the year' },
          ]}
        />
        {f.counting === 'service_days' ? (
          <Select
            label="Count service from"
            data={[
              { value: 'join', label: 'Date of joining' },
              { value: 'last_transfer', label: 'Last branch transfer or rejoining, when later' },
            ]}
            value={f.countFrom}
            onChange={(v) => v && set('countFrom')(v)}
            allowDeselect={false}
          />
        ) : null}
        {f.counting === 'service_days' ? (
          <Group grow>
            <NumberInput label="Full after (days)" min={1} value={f.fullAfterDays} onChange={set('fullAfterDays')} />
            <NumberInput label="Divide by (days)" min={1} value={f.divisorDays} onChange={set('divisorDays')} />
            <NumberInput label="Exclude under (days)" min={0} value={f.minDays} onChange={set('minDays')} />
          </Group>
        ) : null}
        {f.counting === 'service_days' ? (
          <Stack gap={6}>
            <Text size="sm" fw={500}>
              Days to deduct from the days counted
            </Text>
            <Switch label="Unpaid leave days" checked={f.deductUnpaid} onChange={(e) => set('deductUnpaid')(e.currentTarget.checked)} />
            <Switch label="Absent days" checked={f.deductAbsent} onChange={(e) => set('deductAbsent')(e.currentTarget.checked)} />
            <Switch label="Stop payment days" checked={f.deductStopPay} onChange={(e) => set('deductStopPay')(e.currentTarget.checked)} />
          </Stack>
        ) : null}
        <Switch
          label="Exclude people leaving before the eligibility date"
          checked={f.excludeLeavingBefore}
          onChange={(e) => set('excludeLeavingBefore')(e.currentTarget.checked)}
        />
        <MultiSelect
          label="Worker categories"
          description="Leave empty for everyone."
          clearable
          data={categories.map((c) => ({ value: c.id, label: c.name_en }))}
          value={f.categoryIds}
          onChange={set('categoryIds')}
        />
        <SegmentedControl
          value={f.payMode}
          onChange={set('payMode')}
          data={[
            { value: 'separate', label: 'Pay separately' },
            { value: 'with_salary', label: 'With the salary' },
          ]}
        />
        {rule?.id ? <Switch label="In use" checked={f.active} onChange={(e) => set('active')(e.currentTarget.checked)} /> : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!f.name.trim() || !f.code.trim() || !f.baseCodes.length}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

function Estimate({ rule, fy }) {
  const [search, setSearch] = useState('');
  const [branch, setBranch] = useState(null);
  const [dept, setDept] = useState(null);
  const q = useQuery(() => festival.estimate(rule.id, fy, search.trim()), [rule.id, fy, search]);
  const all = q.data?.rows ?? [];
  const rows = all.filter((r) => (!branch || r.branch === branch) && (!dept || r.department === dept));
  const choices = (k) => [...new Set(all.map((r) => r[k]).filter(Boolean))].sort();
  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group gap="sm" align="flex-end" wrap="wrap">
          <TextInput
            label="Employee"
            placeholder="Name or code"
            value={search}
            onChange={(e) => setSearch(e.currentTarget.value)}
            w={200}
          />
          <Select label="Branch" clearable data={choices('branch')} value={branch} onChange={setBranch} w={180} />
          <Select label="Department" clearable data={choices('department')} value={dept} onChange={setDept} w={180} />
        </Group>
        <Button
          variant="default"
          leftSection={<IconDownload size={16} stroke={1.6} />}
          onClick={() => festival.estimateCsv(rule.id, rule.code, fy).catch((e) => toast.err(e))}
        >
          Download
        </Button>
      </Group>
      {q.data ? (
        <Text size="sm" c="dimmed">
          Eligibility date {fmtAd(q.data.eligibilityDate)}
          {q.data.eligibilityFestival ? ` (${q.data.eligibilityFestival})` : ''}. {fmtMoney(q.data.total)} in all.
        </Text>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        emptyTitle="Nobody to estimate"
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                  {r.department ? ` · ${r.department}` : ''}
                </Text>
              </>
            ),
          },
          {
            key: 'joinDate',
            header: 'Joined',
            render: (r) => (
              <>
                {r.joinDate ? fmtAd(r.joinDate) : '—'}
                {r.countedFrom && r.countedFrom !== r.joinDate ? (
                  <Text size="xs" c="dimmed">
                    Counted from {fmtAd(r.countedFrom)}
                  </Text>
                ) : null}
              </>
            ),
          },
          { key: 'exitDate', header: 'Leaves', render: (r) => (r.exitDate ? fmtAd(r.exitDate) : '—') },
          { key: 'fullDays', header: 'Days of service', align: 'right', render: (r) => <span className="num">{r.fullDays}</span> },
          { key: 'unpaidDays', header: 'Unpaid', align: 'right', render: (r) => <span className="num">{Number(r.unpaidDays)}</span> },
          { key: 'absentDays', header: 'Absent', align: 'right', render: (r) => <span className="num">{Number(r.absentDays)}</span> },
          {
            key: 'stopPayDays',
            header: 'Stop pay',
            align: 'right',
            render: (r) => <span className="num">{Number(r.stopPayDays)}</span>,
          },
          { key: 'eligibleDays', header: 'Eligible', align: 'right', render: (r) => <span className="num">{Number(r.eligibleDays)}</span> },
          {
            key: 'remark',
            header: 'Remark',
            render: (r) => (
              <Stack gap={0}>
                <StatusPill tone={REMARK_TONE[r.remark]}>{r.remark}</StatusPill>
                {r.reason ? (
                  <Text size="xs" c="dimmed">
                    {r.reason}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          { key: 'amount', header: 'Amount', align: 'right', render: (r) => <span className="num">{fmtMoney(r.amount)}</span> },
        ]}
      />
    </Stack>
  );
}

function PayDrawer({ rule, fy, onClose }) {
  const nav = useNavigate();
  const bs = safeAdToBs(todayNpt());
  const [ym, setYm] = useState({ year: bs?.year ?? 2083, month: rule.bsMonth });
  const [busy, setBusy] = useState(false);
  const make = async () => {
    setBusy(true);
    try {
      const p = await payApi.createPeriod(ym.year, ym.month);
      const r = await festival.run(rule.id, { periodId: p.period.id, fiscalYearStart: fy });
      toast.ok(`Pay run created for ${r.employees} people, ${fmtMoney(r.total)} in all.`);
      nav(`/payroll/runs/${r.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} position="right" size="sm" title={`Pay ${rule.name}`}>
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          A pay run of its own pays everyone the estimate as the festival allowance. It withholds the tax the payment causes, and the
          regular run then sees the allowance paid.
        </Text>
        <BsMonthPicker label="Pay period" value={ym} onChange={setYm} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={make} loading={busy}>
            Create the pay run
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Festival allowance rules (PS-4), as Rigo's Festival income form has them, and the Festival Bonus Estimation. */
export default function FestivalRulesPage() {
  const q = useQuery(() => festival.rules(), []);
  const cats = useQuery(() => workforce.categories(), []);
  const [editing, setEditing] = useState(null);
  const [paying, setPaying] = useState(null);
  const [shown, setShown] = useState(null);
  const [fy, setFy] = useState(currentFy());
  const rules = q.data?.rules ?? [];
  const open = rules.find((r) => r.id === shown) ?? null;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Festival allowance"
        subtitle="How the festival allowance is worked out, and what it comes to for each person this year."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setEditing({})}>
            Add a rule
          </Button>
        }
      />
      {!q.loading && rules.length === 0 ? (
        <EmptyState
          title="No festival rule yet"
          hint="Pay runs pay one month of basic, pro-rated by months of service (Labour Act s.37). Add a rule to change that."
          action={{ label: 'Add a rule', onClick: () => setEditing({}) }}
        />
      ) : null}
      {rules.map((r) => (
        <Paper key={r.id} withBorder p="md" radius="md">
          <Stack gap="xs">
            <Group justify="space-between" wrap="wrap">
              <Text fw={600}>
                {r.name}{' '}
                <Text span size="sm" c="dimmed">
                  {r.code}
                  {r.active ? '' : ' · not in use'}
                </Text>
              </Text>
              <Group gap="xs">
                <Button size="compact-sm" variant="default" onClick={() => setShown(shown === r.id ? null : r.id)}>
                  {shown === r.id ? 'Hide estimate' : 'Estimate'}
                </Button>
                <Button size="compact-sm" variant="default" onClick={() => setEditing(r)}>
                  Edit
                </Button>
                {r.payMode === 'separate' && r.active ? (
                  <Button size="compact-sm" onClick={() => setPaying(r)}>
                    Pay
                  </Button>
                ) : null}
              </Group>
            </Group>
            <Text size="sm">{sentences(r, q.data?.festivalDays ?? [])}</Text>
          </Stack>
        </Paper>
      ))}
      {open ? (
        <Stack gap="sm">
          <Group justify="space-between" align="flex-end">
            <Text fw={600}>Estimate: {open.name}</Text>
            <NumberInput label="Fiscal year starting" min={2070} max={2200} value={fy} onChange={(v) => v && setFy(Number(v))} w={160} />
          </Group>
          <Estimate rule={open} fy={fy} />
        </Stack>
      ) : null}
      {editing ? (
        <RuleDrawer
          rule={editing}
          categories={cats.data?.categories ?? []}
          festivalDays={q.data?.festivalDays ?? []}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            q.reload();
          }}
        />
      ) : null}
      {paying ? <PayDrawer rule={paying} fy={fy} onClose={() => setPaying(null)} /> : null}
    </Stack>
  );
}
