import { Button, Group, Modal, NumberInput, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconDownload, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { paySetup } from '../../api/paySetup';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { allocationBody, allocationProblem, linesText, shareTotal, ym } from './projectPay';

function thisMonth() {
  const bs = safeAdToBs(todayNpt());
  return { year: bs?.year ?? 2083, month: bs?.month ?? 1 };
}

/**
 * Payroll > Project pay distribution (PR-26; Rigo: Project Pay Distribution). Each employee's pay is shared between
 * projects from a month on; the report splits locked gross pay by those shares, with the rest Unallocated.
 */
export default function ProjectPayPage() {
  const alloc = useQuery(() => paySetup.projectAllocations(), []);
  const projects = alloc.data?.projects ?? [];
  const [open, setOpen] = useState(false);
  const [emp, setEmp] = useState(null);
  const [month, setMonth] = useState(thisMonth);
  const [lines, setLines] = useState([{ projectId: null, share: '' }]);
  const [busy, setBusy] = useState(false);
  const [range, setRange] = useState({ from: thisMonth(), to: thisMonth() });
  const [view, setView] = useState('summary');
  const rep = useQuery(() => paySetup.projectPay(ym(range.from), ym(range.to), view), [range, view]);
  const problem = allocationProblem(lines);
  const setLine = (i, k, v) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));

  const save = async () => {
    setBusy(true);
    try {
      await paySetup.saveProjectAllocation(allocationBody(emp, month, lines));
      toast.ok('Allocation saved');
      setOpen(false);
      await Promise.all([alloc.reload(), rep.reload()]);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Project pay distribution"
        subtitle="Share each person's pay between projects from a month on. Pay not shared out is listed as Unallocated."
        actions={
          <Button
            leftSection={<IconPlus size={16} stroke={1.6} />}
            onClick={() => {
              setLines([{ projectId: null, share: '' }]);
              setOpen(true);
            }}
          >
            Allocate pay
          </Button>
        }
      />
      <div>
        <SectionTitle hint="Each allocation applies from its month until a later one for the same person.">Allocations</SectionTitle>
        <DataTable
          rows={alloc.data?.allocations ?? []}
          rowKey={(r) => `${r.employeeId}-${r.bsYear}-${r.bsMonth}`}
          loading={alloc.loading}
          error={alloc.error}
          emptyTitle="No allocations yet"
          emptyHint={projects.length ? 'Allocate pay to share it between projects.' : 'Add projects in Timesheets first.'}
          columns={[
            { key: 'empCode', header: 'Code' },
            { key: 'name', header: 'Name' },
            { key: 'from', header: 'From' },
            { key: 'lines', header: 'Projects', render: (r) => linesText(r.lines) },
            { key: 'unallocated', header: 'Unallocated', align: 'right', render: (r) => `${Number(r.unallocated)}%` },
          ]}
        />
      </div>
      <div>
        <SectionTitle hint="Gross pay of locked payslips, split by the allocation in force in each month.">Report</SectionTitle>
        <Group gap="md" align="flex-end" wrap="wrap" mb="md">
          <BsMonthPicker label="From" value={range.from} onChange={(v) => setRange((r) => ({ ...r, from: v }))} />
          <BsMonthPicker label="To" value={range.to} onChange={(v) => setRange((r) => ({ ...r, to: v }))} />
          <SegmentedControl
            data={[
              { value: 'summary', label: 'Summary' },
              { value: 'detail', label: 'Detail' },
            ]}
            value={view}
            onChange={setView}
          />
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => paySetup.projectPayCsv(ym(range.from), ym(range.to), 'summary').catch(toast.err)}
          >
            Summary
          </Button>
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => paySetup.projectPayCsv(ym(range.from), ym(range.to), 'detail').catch(toast.err)}
          >
            Detail
          </Button>
        </Group>
        <DataTable
          rows={rep.data?.rows ?? []}
          rowKey={(r) => `${r.code}-${r.empCode ?? ''}-${r.month ?? ''}`}
          loading={rep.loading}
          error={rep.error}
          emptyTitle="No locked pay in these months"
          columns={(rep.data?.columns ?? []).map((c) => ({
            key: c.key,
            header: c.header,
            ...(['amount', 'gross'].includes(c.key)
              ? { align: 'right', render: (r) => <span className="num">{fmtMoney(r[c.key])}</span> }
              : {}),
          }))}
        />
        {rep.data ? (
          <Text size="sm" c="dimmed" mt="xs">
            Total {fmtMoney(rep.data.total)}.{' '}
            {rep.data.unallocated?.length
              ? `Unallocated: ${rep.data.unallocated.map((u) => `${u.empCode} ${u.name}`).join(', ')}.`
              : 'Everyone is fully allocated.'}
          </Text>
        ) : null}
      </div>
      <Modal opened={open} onClose={() => setOpen(false)} title="Allocate pay to projects" centered size="lg">
        <Stack>
          <EmployeePicker value={emp} onChange={setEmp} required />
          <BsMonthPicker label="From" value={month} onChange={setMonth} />
          {lines.map((l, i) => (
            <Group key={i} gap="sm" align="flex-end" wrap="nowrap">
              <Select
                label={i === 0 ? 'Project' : undefined}
                aria-label="Project"
                data={projects.map((p) => ({ value: p.id, label: `${p.code}, ${p.name}` }))}
                value={l.projectId}
                onChange={(v) => setLine(i, 'projectId', v)}
                searchable
                style={{ flex: 1 }}
              />
              <NumberInput
                label={i === 0 ? 'Share %' : undefined}
                aria-label="Share %"
                value={l.share}
                onChange={(v) => setLine(i, 'share', v === '' ? '' : String(v))}
                min={0}
                max={100}
                decimalScale={2}
                w={110}
              />
              <Button variant="subtle" color="red" aria-label="Remove line" onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
                <IconTrash size={16} stroke={1.6} />
              </Button>
            </Group>
          ))}
          <Group justify="space-between">
            <Button
              variant="default"
              leftSection={<IconPlus size={16} stroke={1.6} />}
              onClick={() => setLines((ls) => [...ls, { projectId: null, share: '' }])}
            >
              Add project
            </Button>
            <Text size="sm" c="dimmed">
              {shareTotal(lines.filter((l) => l.projectId))}% allocated,{' '}
              {Math.round((100 - shareTotal(lines.filter((l) => l.projectId))) * 100) / 100}% unallocated
            </Text>
          </Group>
          {problem ? (
            <Text size="sm" c="dimmed">
              {problem}
            </Text>
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!emp || !!problem} onClick={save}>
              Save allocation
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
