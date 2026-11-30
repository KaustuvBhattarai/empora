import { ActionIcon, Button, Group, Modal, NumberInput, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { payroll as payApi } from '../../api';
import { todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';
import { EmployeePicker } from '../EmployeePicker';
import { FileUpload } from '../FileUpload';
import { cleanPayments, fyLabel } from './educationFee';

const blankLine = () => ({ paidOn: null, amount: '' });

/**
 * Rigo's "New Entry" for a children education fee: the child (a son or daughter from the family record), payment
 * lines with "+ Add payment", a note and the fee receipts (required). HR picks the employee and the entry is Assigned;
 * an employee's own entry goes to Approvals.
 */
export function EducationFeeSheet({ opened, onClose, onSaved, forHr = false, fiscalYears, ownChildren }) {
  const [employeeId, setEmployeeId] = useState(null);
  const [kids, setKids] = useState(ownChildren ?? []);
  const [familyId, setFamilyId] = useState(null);
  const [fy, setFy] = useState(String(fiscalYears[fiscalYears.length - 1]));
  const [lines, setLines] = useState([blankLine()]);
  const [note, setNote] = useState('');
  const [proofs, setProofs] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!opened) return;
    setEmployeeId(null);
    setFamilyId(null);
    setLines([blankLine()]);
    setNote('');
    setProofs([]);
    if (!forHr) setKids(ownChildren ?? []);
  }, [opened, forHr, ownChildren]);

  useEffect(() => {
    if (!forHr || !employeeId) return undefined;
    let live = true;
    setFamilyId(null);
    payApi
      .educationFeeChildren(employeeId)
      .then((r) => live && setKids(r.children ?? []))
      .catch((e) => live && toast.err(e));
    return () => {
      live = false;
    };
  }, [forHr, employeeId]);

  const payments = cleanPayments(lines);
  const ready = (!forHr || employeeId) && familyId && payments.length && proofs.length;
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        familyId,
        fiscalYearStart: Number(fy),
        payments,
        note: note.trim() || null,
        proofFileIds: proofs.map((p) => p.id),
      };
      if (forHr) await payApi.assignEducationFee({ ...body, employeeId });
      else await payApi.submitEducationFee(body);
      toast.ok(forHr ? 'Education fee assigned. It counts for tax from the next run.' : 'Education fee sent for approval.');
      onSaved?.();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const setLine = (i, k) => (v) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));

  return (
    <Modal opened={opened} onClose={onClose} title="Children education fee" centered size="lg">
      <Stack>
        {forHr ? <EmployeePicker value={employeeId} onChange={setEmployeeId} required /> : null}
        <Group grow align="flex-start">
          <Select
            label="Child"
            required
            placeholder={kids.length ? 'Choose' : 'No son or daughter in the family record'}
            data={kids.map((k) => ({ value: k.id, label: `${k.name} (${k.relation === 'son' ? 'Son' : 'Daughter'})` }))}
            value={familyId}
            onChange={setFamilyId}
            disabled={!kids.length}
          />
          <Select
            label="Fiscal year"
            data={fiscalYears.map((y) => ({ value: String(y), label: `FY ${fyLabel(y)}` }))}
            value={fy}
            onChange={(v) => v && setFy(v)}
            allowDeselect={false}
          />
        </Group>
        <Stack gap="xs">
          <Text size="sm" fw={500}>
            Payments
          </Text>
          {lines.map((l, i) => (
            <Group key={i} gap="xs" align="flex-end" wrap="nowrap">
              <DateField
                label={i === 0 ? 'Paid on' : undefined}
                value={l.paidOn}
                onChange={setLine(i, 'paidOn')}
                maxDate={todayNpt()}
                w={200}
              />
              <NumberInput
                label={i === 0 ? 'Amount' : undefined}
                value={l.amount}
                onChange={setLine(i, 'amount')}
                min={0}
                thousandSeparator=","
                style={{ flex: 1 }}
              />
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label="Remove payment"
                disabled={lines.length === 1}
                onClick={() => setLines(lines.filter((_, j) => j !== i))}
              >
                <IconTrash size={16} stroke={1.6} />
              </ActionIcon>
            </Group>
          ))}
          <Button
            variant="subtle"
            size="xs"
            leftSection={<IconPlus size={14} stroke={1.6} />}
            onClick={() => setLines([...lines, blankLine()])}
            w="fit-content"
          >
            Add payment
          </Button>
        </Stack>
        <Stack gap="xs">
          <Text size="sm" fw={500}>
            Fee receipts (required)
          </Text>
          {proofs.map((p) => (
            <FileUpload key={p.id} purpose="tax_proof" value={p} onChange={(v) => !v && setProofs(proofs.filter((x) => x.id !== p.id))} />
          ))}
          {proofs.length < 10 ? (
            <FileUpload
              purpose="tax_proof"
              value={null}
              onChange={(v) => v && setProofs([...proofs, v])}
              label={proofs.length ? 'Add another receipt' : 'Attach a receipt'}
            />
          ) : null}
        </Stack>
        <Textarea label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} maxLength={1000} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!ready}>
            {forHr ? 'Assign' : 'Send for approval'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
