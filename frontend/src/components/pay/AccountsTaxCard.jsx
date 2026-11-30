import { Button, Group, Modal, NumberInput, Paper, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { FLAG_FIELDS, PAY_THROUGH, TAX_PAID_AS, flagText, flagToSelect, selectToFlag } from './accountsTax';

const FLAG_OPTIONS = [
  { value: '', label: 'Blank' },
  { value: 'yes', label: 'Yes' },
  { value: 'no', label: 'No' },
];

function Field({ label, children }) {
  return (
    <Stack gap={0}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm">{children ?? '—'}</Text>
    </Stack>
  );
}

/**
 * The employee's Accounts & Tax, as Rigo shows it (PS-13): tax paid as, pay through, bank accounts (with an additional
 * account), the yes/no flags (blank when never set) and the CIT, SSF and PF enrolment. Payroll edits it here.
 */
export function AccountsTaxCard({ employeeId }) {
  const q = useQuery(() => payApi.accountsTax(employeeId), [employeeId]);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  if (q.error || !q.data) return null;
  const v = q.data;
  const e = v.employee ?? {};
  const edit = () =>
    setForm({
      taxPaidAs: v.taxPaidAs ?? '',
      payThrough: v.payThrough ?? '',
      fixedTaxRate: v.fixedTaxRate ?? '',
      gratuityNo: v.gratuityNo ?? '',
      additionalBank: v.additionalBank ?? '',
      additionalBankBranch: v.additionalBankBranch ?? '',
      additionalAccount: '',
      ...Object.fromEntries(FLAG_FIELDS.map(([k]) => [k, flagToSelect(v[k])])),
    });
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        taxPaidAs: form.taxPaidAs || null,
        payThrough: form.payThrough || null,
        fixedTaxRate: form.fixedTaxRate === '' ? null : String(form.fixedTaxRate),
        gratuityNo: form.gratuityNo || null,
        additionalBank: form.additionalBank || null,
        additionalBankBranch: form.additionalBankBranch || null,
        ...Object.fromEntries(FLAG_FIELDS.map(([k]) => [k, selectToFlag(form[k])])),
        ...(form.additionalAccount ? { additionalAccount: form.additionalAccount } : {}),
      };
      await payApi.saveAccountsTax(employeeId, body);
      toast.ok('Accounts & Tax saved.');
      setForm(null);
      await q.reload();
    } catch (err) {
      toast.err(err);
    } finally {
      setBusy(false);
    }
  };
  const set = (k) => (val) => setForm((f) => ({ ...f, [k]: val ?? '' }));
  return (
    <Paper withBorder p="md">
      <Stack gap="md">
        <Group justify="space-between">
          <Text fw={600}>Accounts & Tax</Text>
          <Button size="xs" variant="default" onClick={edit}>
            Edit
          </Button>
        </Group>
        {v.taxModePending ? (
          <Text size="sm" c="dimmed">
            A change to Do not calculate tax or Fixed tax rate is waiting for a second HR user to approve it.
          </Text>
        ) : null}
        <SimpleGrid cols={{ base: 1, sm: 2, md: 3 }} spacing="md">
          <Field label="Pay through">{PAY_THROUGH[v.payThrough ?? 'bank']}</Field>
          <Field label="Bank">{[e.bank, e.bankBranch].filter(Boolean).join(', ') || null}</Field>
          <Field label="Account">{e.account}</Field>
          <Field label="Additional bank">{[v.additionalBank, v.additionalBankBranch].filter(Boolean).join(', ') || null}</Field>
          <Field label="Additional account">{v.additionalAccount}</Field>
          <Field label="Residential status">{e.residentialStatus === 'non_resident' ? 'Non-resident' : 'Resident'}</Field>
          <Field label="Tax paid as">
            {v.taxPaidAs ? TAX_PAID_AS[v.taxPaidAs] : v.taxPaidAsEffective ? `${TAX_PAID_AS[v.taxPaidAsEffective]} (marital status)` : null}
          </Field>
          <Field label="Remote area">{e.remoteArea ?? 'No'}</Field>
          <Field label="Fixed tax rate">{v.fixedTaxRate ? `${v.fixedTaxRate}%` : 'No'}</Field>
          <Field label="Handicapped">{e.handicapped ? 'Yes' : 'No'}</Field>
          {FLAG_FIELDS.map(([k, label]) => (
            <Field key={k} label={label}>
              {flagText(k, v[k])}
            </Field>
          ))}
          <Field label="SSF number">{e.ssfNo}</Field>
          <Field label="PF number">{e.pfNo}</Field>
          <Field label="CIT number">{e.citNo}</Field>
          <Field label="Gratuity number">{v.gratuityNo}</Field>
        </SimpleGrid>
      </Stack>

      <Modal opened={!!form} onClose={() => setForm(null)} title="Accounts & Tax" centered size="lg">
        {form ? (
          <Stack>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <Select
                label="Tax paid as"
                data={[
                  { value: '', label: 'Blank (marital status)' },
                  ...Object.entries(TAX_PAID_AS).map(([value, label]) => ({ value, label })),
                ]}
                value={form.taxPaidAs}
                onChange={set('taxPaidAs')}
              />
              <Select
                label="Pay through"
                data={[
                  { value: '', label: 'Blank (bank deposit)' },
                  ...Object.entries(PAY_THROUGH).map(([value, label]) => ({ value, label })),
                ]}
                value={form.payThrough}
                onChange={set('payThrough')}
              />
              <NumberInput label="Fixed tax rate (%)" min={0} max={100} value={form.fixedTaxRate} onChange={set('fixedTaxRate')} />
              <TextInput label="Gratuity number" value={form.gratuityNo} onChange={(ev) => set('gratuityNo')(ev.currentTarget.value)} />
              <TextInput
                label="Additional bank"
                value={form.additionalBank}
                onChange={(ev) => set('additionalBank')(ev.currentTarget.value)}
              />
              <TextInput
                label="Additional bank branch"
                value={form.additionalBankBranch}
                onChange={(ev) => set('additionalBankBranch')(ev.currentTarget.value)}
              />
              <TextInput
                label="Additional account number"
                placeholder={v.additionalAccount ?? ''}
                description="Leave empty to keep the stored number."
                value={form.additionalAccount}
                onChange={(ev) => set('additionalAccount')(ev.currentTarget.value)}
              />
              {FLAG_FIELDS.map(([k, label]) => (
                <Select key={k} label={label} data={FLAG_OPTIONS} value={form[k]} onChange={set(k)} />
              ))}
            </SimpleGrid>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setForm(null)} disabled={busy}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Paper>
  );
}
