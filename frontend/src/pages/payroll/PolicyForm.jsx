import { Group, NumberInput, Select, SimpleGrid, Stack, Textarea, TextInput } from '@mantine/core';
import { DateField } from '../../components/BsDatePicker';
import { FileUpload } from '../../components/FileUpload';
import { KINDS, PAID_BY } from '../../lib/insurance';

/** The fields of an insurance policy (PP-19); `renewing` shows only what a renewal changes. */
export function PolicyFields({ f, setF, renewing = false, request = false }) {
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const text = (k) => (e) => set(k)(e.currentTarget.value);
  return (
    <Stack gap="sm">
      {renewing ? null : (
        <Group grow align="flex-start">
          <Select label="Kind" data={KINDS} value={f.kind} onChange={(v) => v && set('kind')(v)} allowDeselect={false} />
          <Select label="Paid by" data={PAID_BY} value={f.paidBy} onChange={(v) => v && set('paidBy')(v)} allowDeselect={false} />
        </Group>
      )}
      <Group grow align="flex-start">
        {renewing ? null : <TextInput label="Insurer" required maxLength={120} value={f.insurer} onChange={text('insurer')} />}
        <TextInput label="Policy number" required maxLength={60} value={f.policyNo} onChange={text('policyNo')} />
      </Group>
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
        <DateField label="Start" required value={f.startDate} onChange={(v) => set('startDate')(v ?? '')} />
        <DateField label="End" required value={f.endDate} onChange={(v) => set('endDate')(v ?? '')} />
        <DateField label="Payment date" value={f.paymentDate || null} onChange={(v) => set('paymentDate')(v ?? '')} />
      </SimpleGrid>
      <Group grow align="flex-start">
        <NumberInput
          label="Annual premium (NPR)"
          required
          min={0}
          thousandSeparator=","
          value={f.annualPremium}
          onChange={set('annualPremium')}
        />
        <NumberInput label="Sum assured (NPR)" min={0} thousandSeparator="," value={f.sumAssured ?? ''} onChange={set('sumAssured')} />
      </Group>
      <FileUpload purpose="tax_proof" value={f.document} onChange={set('document')} label="Attach the policy document" />
      {request ? <Textarea label="Note" autosize minRows={1} maxLength={1000} value={f.reason} onChange={text('reason')} /> : null}
    </Stack>
  );
}
