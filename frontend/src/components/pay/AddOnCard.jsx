import { Button, Group, Modal, Paper, Radio, SimpleGrid, Stack, Switch, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { toast } from '../../lib/toast';
import { TAX_CHOICES, taxChoiceText } from './addOnPay';

function Fact({ label, children }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm">{children}</Text>
    </div>
  );
}

/**
 * An add-on run's details (PP-15; Rigo's Details box: related month, timing, payslip, note, and the additional tax
 * recovery). Before the run is approved, HR can rename it, change the note, whether its payslips are shown and the
 * tax choice; a new tax choice sends a calculated run back to be calculated again.
 */
export function AddOnCard({ run, addOn, onChanged }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [show, setShow] = useState(true);
  const [tax, setTax] = useState('distribute');
  const [busy, setBusy] = useState(false);
  if (!addOn || run.run_type === 'regular' || run.run_type === 'final_settlement') return null;
  const closed = Boolean(run.locked_at) || ['locked', 'disbursed', 'filed', 'cancelled'].includes(run.status);
  const open = () => {
    setName(addOn.name ?? '');
    setNote(run.notes ?? '');
    setShow(addOn.showOnPayslip !== false);
    setTax(addOn.taxRecovery ?? 'distribute');
    setEditing(true);
  };
  const save = async () => {
    setBusy(true);
    try {
      const r = await payApi.updateAddOn(run.id, {
        name: name.trim() || null,
        notes: note.trim() || null,
        showOnPayslip: show,
        ...(run.status === 'approved' ? {} : { taxRecovery: tax }),
      });
      toast.ok(r.recalculate ? 'Saved. Calculate the run again for the new tax choice.' : 'Saved.');
      setEditing(false);
      await onChanged?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={2}>
          <Text fw={600} size="sm">
            {addOn.label}
          </Text>
          <Text size="sm" c="dimmed">
            Add-on pay for {addOn.relatedMonth}
          </Text>
        </Stack>
        {closed ? null : (
          <Button variant="default" size="xs" onClick={open}>
            Edit
          </Button>
        )}
      </Group>
      <SimpleGrid cols={{ base: 2, sm: 4 }} mt="sm">
        <Fact label="Timing">{addOn.timingLabel ?? '—'}</Fact>
        <Fact label="Payslip">{addOn.payslip}</Fact>
        <Fact label="Additional tax recovery">{taxChoiceText(addOn.taxRecovery)}</Fact>
        <Fact label="Festival allowance">{addOn.festivalRule ? `Calculated: ${addOn.festivalRule.name}` : 'Entered or imported'}</Fact>
      </SimpleGrid>
      {run.notes ? (
        <Text size="sm" c="dimmed" mt="sm">
          {run.notes}
        </Text>
      ) : null}
      <Modal opened={editing} onClose={() => setEditing(false)} title="Add-on pay" centered>
        <Stack>
          <TextInput label="Add-on pay" value={name} maxLength={120} onChange={(e) => setName(e.currentTarget.value)} />
          <Textarea label="Note" autosize minRows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <Switch label="Show this add-on in payslip" checked={show} onChange={(e) => setShow(e.currentTarget.checked)} />
          {run.status === 'approved' ? null : (
            <Radio.Group label="Additional tax recovery" value={tax} onChange={setTax}>
              <Stack gap="xs" mt={6}>
                {TAX_CHOICES.map((c) => (
                  <Radio key={c.value} value={c.value} label={c.label} description={c.hint} />
                ))}
              </Stack>
            </Radio.Group>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={save}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
