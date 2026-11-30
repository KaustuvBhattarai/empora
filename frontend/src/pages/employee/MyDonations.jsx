import { Button, Group, NumberInput, Paper, SimpleGrid, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { FileUpload } from '../../components/FileUpload';
import { SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { Drawer } from '@/components/Panel';
import { fmtAd, fmtMoney, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { KindCard } from '../payroll/DonationsRegister';

const money = (v) => fmtMoney(v ?? 0, { currency: false });

/** The employee's own donations for the year (PP-20): each one sent with its receipt waits for HR in the approvals inbox. */
export function MyDonations({ fy }) {
  const q = useQuery(() => payApi.myDonations(fy), [fy]);
  const [adding, setAdding] = useState(null);
  const [busy, setBusy] = useState(false);
  const limits = q.data?.limits;
  const pct = limits ? Number(limits.donationFraction) * 100 : 5;
  const rows = q.data?.donations ?? [];
  const canSave = adding && adding.date && adding.institution?.trim() && adding.amount > 0;

  const send = async () => {
    setBusy(true);
    try {
      await payApi.requestDonation({
        date: adding.date,
        kind: adding.kind,
        institution: adding.institution.trim(),
        amount: Number(adding.amount).toFixed(2),
        ...(adding.note?.trim() ? { note: adding.note.trim() } : {}),
        ...(adding.file ? { fileId: adding.file.id } : {}),
      });
      toast.ok('Sent to HR. It counts toward your tax once they approve it.', 'Donation sent');
      setAdding(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not sent');
    } finally {
      setBusy(false);
    }
  };
  const withdraw = async (id) => {
    try {
      await payApi.withdrawDonation(id);
      toast.ok('Donation withdrawn.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };

  return (
    <Paper withBorder p="lg">
      <SectionTitle
        hint="Each donation with its receipt. Approved ones replace the yearly figure above."
        actions={
          <Button
            size="xs"
            leftSection={<IconPlus size={14} stroke={1.6} />}
            onClick={() => setAdding({ date: todayNpt(), kind: 'exempt_entity', institution: '', amount: 0 })}
          >
            Add donation
          </Button>
        }
      >
        Donations
      </SectionTitle>
      {rows.length ? (
        <Table.ScrollContainer minWidth={560} mt="md">
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Date</Table.Th>
                <Table.Th>Paid to</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th ta="right">Amount</Table.Th>
                <Table.Th>State</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{fmtAd(r.date)}</Table.Td>
                  <Table.Td>
                    {r.institution}
                    {r.status === 'rejected' && r.reviewNote ? (
                      <Text size="xs" c="dimmed">
                        {r.reviewNote}
                      </Text>
                    ) : null}
                  </Table.Td>
                  <Table.Td>{r.kindLabel}</Table.Td>
                  <Table.Td ta="right" className="num">
                    {money(r.amount)}
                  </Table.Td>
                  <Table.Td>
                    <StatusBadge status={r.status} />
                  </Table.Td>
                  <Table.Td>
                    {r.status === 'pending' ? (
                      <Button size="compact-xs" variant="subtle" color="gray" onClick={() => withdraw(r.id)}>
                        Withdraw
                      </Button>
                    ) : null}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      ) : (
        <EmptyState compact title="No donations this year" hint="Add each donation with its receipt for HR to approve." />
      )}
      <Drawer opened={!!adding} onClose={() => setAdding(null)} title="Add donation" size="md">
        {adding ? (
          <Stack>
            <DateField label="Date" value={adding.date} onChange={(v) => setAdding({ ...adding, date: v })} required />
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
              <KindCard
                active={adding.kind === 'exempt_entity'}
                title="Tax-exempt organisation"
                rule={`Deducted up to the lower of ${pct}% of adjusted taxable income or NPR ${money(limits?.donationCap)}.`}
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
            <TextInput
              label="Note for HR"
              value={adding.note ?? ''}
              onChange={(e) => setAdding({ ...adding, note: e.currentTarget.value })}
            />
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
              <Button loading={busy} disabled={!canSave} onClick={send}>
                Send to HR
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Paper>
  );
}
