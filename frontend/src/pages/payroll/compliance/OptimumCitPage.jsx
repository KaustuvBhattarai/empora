import { Button, Group, Modal, NumberInput, Select, Stack, Text } from '@mantine/core';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { useEffect, useMemo, useState } from 'react';
import { get } from '../../../api/client';
import { compliance } from '../../../api/compliance';
import { DataTable } from '../../../components/DataTable';
import { StatStrip } from '../../../components/Kpi';
import { PageHeader } from '../../../components/PageHeader';
import { fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

const money = (v) => fmtMoney(v, { decimals: 0 });
const REASON = {
  already_optimal: 'Already lowest tax',
  no_tax_left: 'No tax left to save',
  net_pay: 'Limited by net pay',
  limit: 'Fills the deduction limit',
};

/** HR: for each employee, the monthly CIT that minimises this year's tax, and applying it from a chosen month. */
export default function OptimumCitPage() {
  // Branch and department narrow the list; ticked employees take their optimum together (PP-18, Rigo's bulk Save).
  const [where, setWhere] = useState({ branchId: '', orgUnitId: '' });
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  const [selected, setSelected] = useState(new Set());
  const [many, setMany] = useState(false);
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
  const q = useQuery(() => compliance.optimumAll(where), [where.branchId, where.orgUnitId]);
  const bs = safeAdToBs(todayNpt());
  const [row, setRow] = useState(null);
  const [amount, setAmount] = useState(0);
  const [month, setMonth] = useState(String(bs?.month ?? 4));
  const [busy, setBusy] = useState(false);
  // 'Can save tax' and 'Tax that could be saved' show only the people who can save (audit 03 §4.2 #24).
  const [savingOnly, setSavingOnly] = useState(false);
  const rows = q.data?.employees ?? [];
  const withSaving = rows.filter((r) => Number(r.annualSaving ?? 0) > 0);
  const total = withSaving.reduce((a, r) => a + Number(r.annualSaving ?? 0), 0);
  // Months from now to Ashadh, in fiscal-year order.
  const months = useMemo(() => {
    const out = [];
    if (!bs) return out;
    for (let m = bs.month, i = 0; i < 12; i++) {
      out.push({ value: String(m), label: BS_MONTH_NAMES_EN[m - 1] });
      if (m === 3) break;
      m = m === 12 ? 1 : m + 1;
    }
    return out;
  }, [bs?.month]); // eslint-disable-line react-hooks/exhaustive-deps

  const applyMany = async () => {
    setBusy(true);
    try {
      const r = await compliance.applyCitMany({ employeeIds: [...selected], fromBsMonth: Number(month) });
      toast.ok(`Optimum CIT applied to ${r.applied} from ${BS_MONTH_NAMES_EN[Number(month) - 1]}.`);
      setMany(false);
      setSelected(new Set());
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!row) return;
    setBusy(true);
    try {
      await compliance.applyCit({ employeeId: row.employeeId, monthlyCit: Number(amount).toFixed(2), fromBsMonth: Number(month) });
      toast.ok(
        `${row.name}'s CIT is now ${money(String(amount))} a month from ${BS_MONTH_NAMES_EN[Number(month) - 1]}. They were notified.`,
      );
      setRow(null);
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
        title="Optimum CIT"
        subtitle="The Citizen Investment Trust contribution that brings each person's tax lowest this year. Retirement savings (SSF, PF, CIT) reduce taxable income up to one third of income or NPR 5,00,000. Confirm the limits with your accountant."
      />
      <StatStrip
        stats={[
          {
            key: 'n',
            label: 'Can save tax',
            value: String(withSaving.length),
            hint: `of ${rows.length} employees`,
            help: 'Employees whose tax this year would be lower with a different monthly CIT. Click to list only them.',
            ...(withSaving.length ? { onClick: () => setSavingOnly((v) => !v), active: savingOnly } : {}),
          },
          {
            key: 'total',
            label: 'Tax that could be saved',
            value: money(String(total)),
            hint: `FY ${q.data?.fiscalYearStart ?? ''}`,
            help: 'The tax those employees would save this fiscal year at the suggested CIT. Click to list them.',
            ...(total > 0 ? { tone: 'ok' } : {}),
            ...(withSaving.length ? { onClick: () => setSavingOnly((v) => !v), active: savingOnly } : {}),
          },
        ]}
      />
      <Group gap="sm" align="flex-end" justify="space-between" wrap="wrap">
        <Group gap="sm" align="flex-end">
          <Select
            label="Branch"
            placeholder="All branches"
            data={lookups.branches}
            value={where.branchId || null}
            onChange={(v) => setWhere((w) => ({ ...w, branchId: v ?? '' }))}
            clearable
            searchable
            w={180}
          />
          <Select
            label="Department"
            placeholder="All departments"
            data={lookups.units}
            value={where.orgUnitId || null}
            onChange={(v) => setWhere((w) => ({ ...w, orgUnitId: v ?? '' }))}
            clearable
            searchable
            w={200}
          />
        </Group>
        {selected.size ? (
          <Button
            onClick={() => {
              setMonth(String(bs?.month ?? 4));
              setMany(true);
            }}
          >
            Apply to selected ({selected.size})
          </Button>
        ) : null}
      </Group>
      <DataTable
        rows={[...(savingOnly ? withSaving : rows)].sort((a, b) => Number(b.annualSaving ?? 0) - Number(a.annualSaving ?? 0))}
        rowKey={(r) => r.employeeId}
        selectable
        selected={selected}
        onSelect={setSelected}
        loading={q.loading}
        error={q.error}
        emptyTitle="No salaries set up"
        emptyHint="Assign salaries under Employee salaries, then come back to see CIT suggestions."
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
                </Text>
              </>
            ),
          },
          {
            key: 'current',
            header: 'CIT now (monthly)',
            align: 'right',
            render: (r) =>
              r.available ? (
                <span className="num">{money(r.currentMonthly)}</span>
              ) : (
                <Text size="xs" c="dimmed">
                  {r.reason}
                </Text>
              ),
          },
          {
            key: 'optimum',
            header: 'Suggested (monthly)',
            align: 'right',
            render: (r) =>
              r.available ? (
                <Text size="sm" fw={600} className="num">
                  {money(r.optimumMonthly)}
                </Text>
              ) : null,
          },
          {
            key: 'tax',
            header: 'Tax for the year',
            align: 'right',
            render: (r) =>
              r.available ? (
                <>
                  <Text size="sm" className="num">
                    {money(r.optimumAnnualTax)}
                  </Text>
                  {Number(r.annualSaving) > 0 ? (
                    <Text size="xs" c="dimmed" className="num">
                      now {money(r.currentAnnualTax)}
                    </Text>
                  ) : null}
                </>
              ) : null,
          },
          {
            key: 'saving',
            header: 'Saving',
            align: 'right',
            render: (r) =>
              r.available ? (
                <Text size="sm" fw={600} c={Number(r.annualSaving) > 0 ? 'teal' : 'dimmed'} className="num">
                  {money(r.annualSaving)}
                </Text>
              ) : null,
          },
          {
            key: 'why',
            header: 'Note',
            render: (r) =>
              r.available ? (
                <Text size="xs" c="dimmed">
                  {REASON[r.reason ?? ''] ?? ''}
                </Text>
              ) : null,
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) =>
              r.available && Number(r.annualSaving) > 0 ? (
                <Button
                  size="xs"
                  variant="light"
                  onClick={() => {
                    setRow(r);
                    setAmount(Number(r.optimumMonthly));
                    setMonth(String(bs?.month ?? 4));
                  }}
                >
                  Apply
                </Button>
              ) : null,
          },
        ]}
      />
      <Modal opened={many} onClose={() => setMany(false)} title={`Optimum CIT for ${selected.size} employees`} centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Each selected employee’s CIT plan takes their optimum monthly CIT from the month you choose until the end of the fiscal year.
            Earlier months stay as they are. They are notified.
          </Text>
          <Select label="Starting from" value={month} onChange={(v) => v && setMonth(v)} data={months} allowDeselect={false} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setMany(false)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={applyMany}>
              Apply to {selected.size}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={!!row} onClose={() => setRow(null)} title={`Set CIT for ${row?.name ?? ''}`} centered>
        <Stack>
          <Text size="sm" c="dimmed">
            This changes the CIT deducted from {row?.name}'s pay from the month you choose until the end of the fiscal year. Talk to them
            first: the money goes to their CIT account and lowers their take-home pay, but saves {money(row?.annualSaving)} in tax this
            year.
          </Text>
          <NumberInput label="Monthly CIT (NPR)" value={amount} onChange={setAmount} min={0} thousandSeparator="," />
          <Select label="Starting from" value={month} onChange={(v) => v && setMonth(v)} data={months} allowDeselect={false} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRow(null)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={apply}>
              Apply
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
