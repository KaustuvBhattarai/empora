import { Button, Group, Modal, Paper, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../api/compliance';
import { StatusBadge } from '../../components/StatusBadge';
import { kindName, policyBody, policyForm, policyValid } from '../../lib/insurance';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { PolicyFields } from '../payroll/PolicyForm';

/** Rigo's Insurance Record Request from the employee's side: your policies, and New Record or Renew for approval. */
export function MyPoliciesCard() {
  const q = useQuery(() => compliance.myPolicies(), []);
  const fy = q.data?.fiscalYearStart;
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = q.data?.policies ?? [];
  const send = async () => {
    setBusy(true);
    try {
      await compliance.requestPolicy(policyBody({ ...form, employeeId: null }));
      toast.ok('Sent for approval.');
      setForm(null);
      q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const cancel = (id) =>
    compliance
      .cancelPolicyRequest(id)
      .then(q.reload)
      .catch((e) => toast.err(e));
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group justify="space-between">
          <Text fw={600}>My policies</Text>
          <Button
            size="compact-sm"
            variant="light"
            leftSection={<IconPlus size={14} stroke={1.6} />}
            disabled={!fy}
            onClick={() => setForm(policyForm(null, { fy }))}
          >
            Add
          </Button>
        </Group>
        <Text size="sm" c="dimmed">
          Life, health and housing insurance you pay for. Once approved, this year’s premiums count for tax.
        </Text>
        {rows.length === 0 ? (
          <Text size="sm" c="dimmed">
            No policies recorded.
          </Text>
        ) : (
          rows.map((p) => (
            <Group key={p.id} justify="space-between" wrap="nowrap">
              <Stack gap={0}>
                <Text size="sm" fw={500}>
                  {kindName(p.kind)} · {p.insurer} · {p.policyNo}
                </Text>
                <Text size="xs" c="dimmed">
                  {p.startDate} to {p.endDate} · NPR {fmtMoney(p.annualPremium, { decimals: 0 })} a year
                </Text>
              </Stack>
              <Group gap="xs" wrap="nowrap">
                <StatusBadge status={p.status} />
                {p.status === 'pending' ? (
                  <Button size="compact-xs" variant="subtle" color="red" onClick={() => cancel(p.id)}>
                    Cancel
                  </Button>
                ) : null}
                {p.status === 'active' && !p.renewed && p.fiscalYearStart < fy ? (
                  <Button size="compact-xs" variant="light" onClick={() => setForm(policyForm(p, { renewing: true }))}>
                    Renew
                  </Button>
                ) : null}
              </Group>
            </Group>
          ))
        )}
      </Stack>
      <Modal
        opened={!!form}
        onClose={() => setForm(null)}
        title={form?.renewedFromId ? 'Renew a policy' : 'Add a policy'}
        size="lg"
        centered
      >
        {form ? (
          <Stack gap="md">
            <PolicyFields f={form} setF={setForm} request />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!policyValid(form)} onClick={send}>
                Send for approval
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Paper>
  );
}
