import {
  Button,
  Group,
  Modal,
  NumberInput,
  Paper,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { IconCheck, IconPlus, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { FileUpload } from '../../components/FileUpload';
import { Field } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { Drawer } from '@/components/Panel';
import { fmtAd, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const money = (v) => fmtMoney(v ?? 0, { currency: false });

/** The two kinds of donation, with the rule written out (Rigo's Add Donation sheet). */
export function KindCard({ active, title, rule, onClick }) {
  return (
    <UnstyledButton onClick={onClick} style={{ display: 'block', width: '100%' }}>
      <Paper withBorder p="md" style={active ? { borderColor: 'var(--mantine-color-text)', borderWidth: 2 } : undefined}>
        <Text fw={600} size="sm">
          {title}
        </Text>
        <Text size="xs" c="dimmed">
          {rule}
        </Text>
      </Paper>
    </UnstyledButton>
  );
}

/** Rigo's Charity and Donation (PP-20): the year's donations, HR's Add Donation, and review of employees' requests. */
export function DonationsRegister({ fy, employeeId }) {
  const q = useQuery(() => payApi.donations(fy), [fy]);
  const [adding, setAdding] = useState(null);
  const [rejecting, setRejecting] = useState(null);
  const [busy, setBusy] = useState(false);
  const limits = q.data?.limits;
  const pct = limits ? Number(limits.donationFraction) * 100 : 5;
  const exemptRule = `Deducted up to the lower of ${pct}% of adjusted taxable income or NPR ${money(limits?.donationCap)}.`;

  const save = async () => {
    setBusy(true);
    try {
      await payApi.addDonation({
        employeeId: adding.employeeId,
        date: adding.date,
        kind: adding.kind,
        institution: adding.institution.trim(),
        amount: Number(adding.amount).toFixed(2),
        ...(adding.note?.trim() ? { note: adding.note.trim() } : {}),
        ...(adding.file ? { fileId: adding.file.id } : {}),
      });
      toast.ok('Donation recorded.');
      setAdding(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const decide = async (id, status, reviewNote) => {
    try {
      await payApi.decideDonation(id, { status, ...(reviewNote ? { reviewNote } : {}) });
      toast.ok(status === 'approved' ? 'Donation approved.' : 'Donation rejected.');
      setRejecting(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const rows = q.data?.donations ?? [];
  const canSave = adding && adding.employeeId && adding.date && adding.institution?.trim() && adding.amount > 0;

  return (
    <Paper withBorder p="lg">
      <SectionTitle
        hint="Approved donations replace the declared donation in the employee's tax."
        actions={
          <Button
            size="xs"
            leftSection={<IconPlus size={14} stroke={1.6} />}
            onClick={() => setAdding({ employeeId, date: todayNpt(), kind: 'exempt_entity', institution: '', amount: 0 })}
          >
            Add donation
          </Button>
        }
      >
        Donations
      </SectionTitle>
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md" mt="sm">
        <Field label="Approved, tax-exempt organisations">{money(q.data?.approvedExempt)}</Field>
        <Field label="Approved, PM Disaster Relief Fund">{money(q.data?.approvedPmFund)}</Field>
        <Field label="Cap this year">{money(limits?.donationCap)}</Field>
      </SimpleGrid>
      {rows.length ? (
        <Table.ScrollContainer minWidth={820} mt="md">
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Employee</Table.Th>
                <Table.Th>Date</Table.Th>
                <Table.Th>FY</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th>Paid to</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th>Requested</Table.Th>
                <Table.Th>Reviewed by</Table.Th>
                <Table.Th>State</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>
                    {r.name}{' '}
                    <Text span c="dimmed" size="xs">
                      {r.empCode}
                    </Text>
                  </Table.Td>
                  <Table.Td>{fmtAd(r.date)}</Table.Td>
                  <Table.Td>{`${r.fiscalYearStart}/${String(r.fiscalYearStart + 1).slice(-2)}`}</Table.Td>
                  <Table.Td>{r.kindLabel}</Table.Td>
                  <Table.Td>{r.institution}</Table.Td>
                  <Table.Td ta="right" className="num">
                    {money(r.amount)}
                  </Table.Td>
                  <Table.Td>{fmtAd(r.requestedAt)}</Table.Td>
                  <Table.Td>{r.reviewedBy ?? '—'}</Table.Td>
                  <Table.Td>
                    <StatusBadge status={r.status} />
                  </Table.Td>
                  <Table.Td>
                    {r.status === 'pending' ? (
                      <Group gap={4} wrap="nowrap">
                        <Button
                          size="compact-xs"
                          variant="subtle"
                          leftSection={<IconCheck size={12} />}
                          onClick={() => decide(r.id, 'approved')}
                        >
                          Approve
                        </Button>
                        <Button
                          size="compact-xs"
                          variant="subtle"
                          color="red"
                          leftSection={<IconX size={12} />}
                          onClick={() => setRejecting({ id: r.id, note: '' })}
                        >
                          Reject
                        </Button>
                      </Group>
                    ) : null}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      ) : (
        <EmptyState compact title="No donations this year" hint="Record each donation with its receipt." />
      )}
      <Drawer opened={!!adding} onClose={() => setAdding(null)} title="Add donation" size="md">
        {adding ? (
          <Stack>
            <EmployeePicker value={adding.employeeId} onChange={(v) => setAdding({ ...adding, employeeId: v })} required />
            <DateField label="Date" value={adding.date} onChange={(v) => setAdding({ ...adding, date: v })} required />
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
              <KindCard
                active={adding.kind === 'exempt_entity'}
                title="Tax-exempt organisation"
                rule={exemptRule}
                onClick={() => setAdding({ ...adding, kind: 'exempt_entity' })}
              />
              <KindCard
                active={adding.kind === 'pm_relief_fund'}
                title="PM Disaster Relief Fund"
                rule="Deducted in full."
                onClick={() => setAdding({ ...adding, kind: 'pm_relief_fund' })}
              />
            </SimpleGrid>
            <TextInput
              label="Paid to"
              value={adding.institution}
              onChange={(e) => setAdding({ ...adding, institution: e.currentTarget.value })}
              required
            />
            <NumberInput
              label="Amount"
              min={0}
              thousandSeparator=","
              value={adding.amount}
              onChange={(v) => setAdding({ ...adding, amount: Number(v) || 0 })}
              required
            />
            <TextInput label="Note" value={adding.note ?? ''} onChange={(e) => setAdding({ ...adding, note: e.currentTarget.value })} />
            <FileUpload
              purpose="tax_proof"
              label="Attach the receipt"
              value={adding.file}
              onChange={(f) => setAdding({ ...adding, file: f })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAdding(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!canSave} onClick={save}>
                Save donation
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <Modal opened={!!rejecting} onClose={() => setRejecting(null)} title="Reject donation" centered>
        {rejecting ? (
          <Stack>
            <Textarea
              label="Reason"
              required
              autosize
              minRows={2}
              maxLength={500}
              value={rejecting.note}
              onChange={(e) => setRejecting({ ...rejecting, note: e.currentTarget.value })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRejecting(null)}>
                Cancel
              </Button>
              <Button color="red" disabled={!rejecting.note.trim()} onClick={() => decide(rejecting.id, 'rejected', rejecting.note.trim())}>
                Reject
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Paper>
  );
}
