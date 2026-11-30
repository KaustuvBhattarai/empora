import { Button, Group, NumberInput, Paper, SimpleGrid, Stack, Switch, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { payroll as payApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ruleBody, ruleProblem, ruleSummary } from './childEducation';

/**
 * Payroll > Children education allowance (PS-24; Rigo: Children Education Allowance Rules, off at HKU). One rule, off by
 * default: an amount a month for each eligible child, paid on the CHILD_EDU head by the salary runs. The children are
 * the sons and daughters on the family record; with the fee entry condition on, only those with an approved education
 * fee entry for the year count.
 */
export default function ChildEducationPage() {
  const q = useQuery(() => payApi.childEducationEligible(), []);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data?.rule) setForm(q.data.rule);
  }, [q.data]);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const problem = form ? ruleProblem(form) : null;
  const save = async () => {
    setBusy(true);
    try {
      await payApi.saveChildEducation(ruleBody(form));
      toast.ok('Children education allowance saved');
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
        title="Children education allowance"
        subtitle="An amount a month for each eligible child, paid with the monthly salary. Off unless switched on."
      />
      {form ? (
        <Paper withBorder p="lg" radius="md">
          <Stack gap="md">
            <Group justify="space-between" wrap="nowrap">
              <div>
                <Text fw={600}>Rule</Text>
                <Text size="sm" c="dimmed">
                  {ruleSummary(form)}
                </Text>
              </div>
              <Switch
                label={form.enabled ? 'On' : 'Off'}
                checked={!!form.enabled}
                onChange={(e) => set('enabled', e.currentTarget.checked)}
                aria-label="Pay the children education allowance"
              />
            </Group>
            <SimpleGrid cols={{ base: 1, sm: 3 }}>
              <NumberInput
                label="Amount a month for each child (NPR)"
                value={form.amountPerChild}
                onChange={(v) => set('amountPerChild', v === '' ? '' : String(v))}
                min={0}
                decimalScale={2}
                thousandSeparator=","
                thousandsGroupStyle="lakh"
                hideControls
              />
              <NumberInput
                label="Children at most"
                value={form.maxChildren}
                onChange={(v) => set('maxChildren', Number(v) || 1)}
                min={1}
                max={10}
              />
              <NumberInput
                label="Age limit (years)"
                description="Blank: no limit. A child counts while under it."
                value={form.maxAge ?? ''}
                onChange={(v) => set('maxAge', v === '' ? null : Number(v))}
                min={1}
                max={30}
              />
            </SimpleGrid>
            <Switch
              label="Count only children with an approved education fee entry for the year"
              checked={!!form.needsFeeEntry}
              onChange={(e) => set('needsFeeEntry', e.currentTarget.checked)}
            />
            {problem ? (
              <Text size="sm" c="dimmed">
                {problem}
              </Text>
            ) : null}
            <Group justify="flex-end">
              <Button loading={busy} disabled={!!problem} onClick={save}>
                Save rule
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
      <div>
        <SectionTitle hint={q.data ? `Fiscal year ${q.data.fyLabel}. Children counted under the saved rule.` : undefined}>
          Eligible employees
        </SectionTitle>
        <DataTable
          rows={q.data?.rows ?? []}
          rowKey={(r) => r.employeeId}
          loading={q.loading}
          error={q.error}
          emptyTitle="No eligible children"
          emptyHint="Children come from the family record, with their education fee entries."
          columns={[
            { key: 'empCode', header: 'Code' },
            { key: 'name', header: 'Name' },
            { key: 'children', header: 'Children counted', render: (r) => r.children.join(', ') },
            { key: 'monthly', header: 'A month', align: 'right', render: (r) => <span className="num">{fmtMoney(r.monthly)}</span> },
          ]}
        />
      </div>
    </Stack>
  );
}
