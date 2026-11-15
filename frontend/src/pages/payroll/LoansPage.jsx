import { Alert, Button, Group, Modal, NumberInput, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { bsMonthLabel, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

export default function LoansPage() {
  const [params] = useSearchParams();
  const [employeeId, setEmployeeId] = useState(params.get('employeeId'));
  const q = useQuery(() => payApi.loans(employeeId ?? undefined), [employeeId]);
  const bs = safeAdToBs(todayNpt());
  const [open, setOpen] = useState(false);
  const [emp, setEmp] = useState(null);
  const [kind, setKind] = useState('loan');
  const [principal, setPrincipal] = useState(0);
  const [emi, setEmi] = useState(0);
  const [y, setY] = useState(bs?.year ?? 2083);
  const [m, setM] = useState(bs?.month ?? 1);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const instalments = Number(principal) > 0 && Number(emi) > 0 ? Math.ceil(Number(principal) / Number(emi)) : null;
  // Change an existing loan: the instalment, pause or resume, or close (a reason when money is still owed).
  const [change, setChange] = useState(null);
  const owed = change ? Math.max(0, Number(change.loan.principal) - Number(change.loan.repaid)) : 0;
  const saveChange = async () => {
    if (!change) return;
    const { loan, action } = change;
    const body =
      action === 'emi'
        ? { emi: Number(change.emi).toFixed(2), ...(change.note !== (loan.note ?? '') ? { note: change.note } : {}) }
        : { status: action, ...(change.reason.trim() ? { reason: change.reason.trim() } : {}) };
    setBusy(true);
    try {
      await payApi.updateLoan(loan.id, body);
      toast.ok(
        action === 'emi'
          ? 'Instalment changed.'
          : action === 'paused'
            ? 'Recovery paused: no instalment is taken until it is resumed.'
            : action === 'active'
              ? 'Recovery resumed.'
              : 'Loan closed.',
      );
      setChange(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const openChange = (loan, action) => setChange({ loan, action, emi: Number(loan.emi), note: loan.note ?? '', reason: '' });
  const create = async () => {
    setBusy(true);
    try {
      const r = await payApi.createLoan({
        employeeId: emp,
        kind,
        principal: Number(principal).toFixed(2),
        emi: Number(emi).toFixed(2),
        startBsYear: Number(y),
        startBsMonth: Number(m),
        ...(note ? { note } : {}),
      });
      toast.ok(`${kind === 'advance' ? 'Advance' : 'Loan'} created with ${r.installments} instalments.`);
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
        title="Loans & advances"
        subtitle="Monthly instalments are deducted on each payslip after statutory deductions (Labour Act, section 38)."
        actions={
          <>
            <EmployeePicker value={employeeId} onChange={setEmployeeId} label="" status="all" />
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setOpen(true)}>
              New loan or advance
            </Button>
          </>
        }
      />
      <DataTable
        rows={q.data?.loans ?? []}
        rowKey={(l) => l.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No loans or advances"
        emptyHint="When you lend money or pay salary in advance, record it here and the instalments come off payroll automatically."
        columns={[
          {
            key: 'emp_code',
            header: 'Employee',
            render: (l) => (
              <>
                <Text size="sm" fw={500}>
                  {l.emp_code}
                </Text>
                {l.note ? (
                  <Text size="xs" c="dimmed" lineClamp={1}>
                    {l.note}
                  </Text>
                ) : null}
              </>
            ),
          },
          { key: 'kind', header: 'Type', render: (l) => (l.kind === 'advance' ? 'Advance' : l.kind === 'loan' ? 'Loan' : l.kind) },
          { key: 'principal', header: 'Principal', align: 'right', render: (l) => <span className="num">{fmtMoney(l.principal)}</span> },
          { key: 'emi', header: 'Monthly instalment', align: 'right', render: (l) => <span className="num">{fmtMoney(l.emi)}</span> },
          { key: 'start', header: 'Starts', render: (l) => bsMonthLabel(l.start_bs_year, l.start_bs_month) },
          {
            key: 'repaid',
            header: 'Repaid',
            align: 'right',
            render: (l) => (
              <>
                <Text size="sm" className="num">
                  {fmtMoney(l.repaid)}
                </Text>
                <Text size="xs" c="dimmed">
                  {l.installments} instalments
                </Text>
              </>
            ),
          },
          { key: 'status', header: 'Status', render: (l) => <StatusBadge status={l.status} /> },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (l) =>
              l.status === 'closed' ? null : (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button size="xs" variant="default" onClick={() => openChange(l, 'emi')}>
                    Change instalment
                  </Button>
                  <Button size="xs" variant="default" onClick={() => openChange(l, l.status === 'paused' ? 'active' : 'paused')}>
                    {l.status === 'paused' ? 'Resume' : 'Pause'}
                  </Button>
                  <Button size="xs" variant="default" color="red" onClick={() => openChange(l, 'closed')}>
                    Close
                  </Button>
                </Group>
              ),
          },
        ]}
      />
      <Modal
        opened={!!change}
        onClose={() => setChange(null)}
        title={
          change?.action === 'emi'
            ? 'Change the monthly instalment'
            : change?.action === 'paused'
              ? 'Pause recovery'
              : change?.action === 'active'
                ? 'Resume recovery'
                : 'Close loan'
        }
        centered
      >
        {change ? (
          <Stack>
            <Text size="sm" c="dimmed">
              {change.loan.emp_code}: {fmtMoney(change.loan.principal)} lent, {fmtMoney(change.loan.repaid)} repaid,{' '}
              {fmtMoney(owed.toFixed(2))} still owed. Instalments already taken are never changed.
            </Text>
            {change.action === 'emi' ? (
              <>
                <NumberInput
                  label="Monthly instalment (NPR)"
                  value={change.emi}
                  onChange={(v) => setChange({ ...change, emi: v })}
                  min={1}
                  thousandSeparator=","
                  description={Number(change.emi) > 0 && owed > 0 ? `${Math.ceil(owed / Number(change.emi))} more instalments` : undefined}
                />
                <TextInput label="Note" value={change.note} onChange={(e) => setChange({ ...change, note: e.currentTarget.value })} />
              </>
            ) : change.action === 'closed' ? (
              <>
                {owed > 0 ? (
                  <Alert color="yellow" variant="light">
                    {fmtMoney(owed.toFixed(2))} is still owed. Closing stops the instalments for good, so say why (written off, or repaid
                    outside payroll).
                  </Alert>
                ) : null}
                <TextInput
                  label="Reason"
                  required={owed > 0}
                  value={change.reason}
                  onChange={(e) => setChange({ ...change, reason: e.currentTarget.value })}
                />
              </>
            ) : (
              <TextInput
                label="Reason"
                description="Optional; kept in the audit log."
                value={change.reason}
                onChange={(e) => setChange({ ...change, reason: e.currentTarget.value })}
              />
            )}
            <Text size="xs" c="dimmed">
              If a pay run that is calculated but not locked already takes an instalment, reopen or cancel it first, then calculate it
              again.
            </Text>
            <Group justify="flex-end" mt="xs">
              <Button variant="default" onClick={() => setChange(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                color={change.action === 'closed' ? 'red' : undefined}
                disabled={
                  (change.action === 'emi' && !(Number(change.emi) > 0)) ||
                  (change.action === 'closed' && owed > 0 && !change.reason.trim())
                }
                onClick={saveChange}
              >
                {change.action === 'emi'
                  ? 'Save'
                  : change.action === 'paused'
                    ? 'Pause'
                    : change.action === 'active'
                      ? 'Resume'
                      : 'Close loan'}
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <Modal opened={open} onClose={() => setOpen(false)} title="New loan or advance" size="lg" centered>
        <Stack>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <EmployeePicker value={emp} onChange={setEmp} required />
            <Select
              label="Type"
              value={kind}
              onChange={(v) => v && setKind(v)}
              allowDeselect={false}
              data={[
                { value: 'loan', label: 'Loan' },
                { value: 'advance', label: 'Salary advance' },
              ]}
            />
            <NumberInput label="Principal (NPR)" value={principal} onChange={setPrincipal} min={1} thousandSeparator="," />
            <NumberInput
              label="Monthly instalment (NPR)"
              value={emi}
              onChange={setEmi}
              min={1}
              thousandSeparator=","
              description={instalments ? `${instalments} instalments` : 'Instalments = principal ÷ monthly amount, rounded up'}
            />
            <Select
              label="First deduction month"
              value={String(m)}
              onChange={(v) => v && setM(Number(v))}
              allowDeselect={false}
              data={BS_MONTH_NAMES_EN.map((name, i) => ({ value: String(i + 1), label: name }))}
            />
            <NumberInput label="Year" description="Nepali year, e.g. 2083" value={y} onChange={setY} />
          </SimpleGrid>
          <TextInput label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} placeholder="Optional" />
          <Group justify="flex-end" mt="xs">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!emp || !Number(principal) || !Number(emi)} onClick={create}>
              Create
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
