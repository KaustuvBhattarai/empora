import {
  Badge,
  Button,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  SegmentedControl,
  Switch,
  Tabs,
  Text,
  TextInput,
} from '@mantine/core';
import { IconLock, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const TYPES = [
  { value: 'earning', label: 'Earning' },
  { value: 'deduction', label: 'Deduction' },
  { value: 'employer_contribution', label: 'Employer contribution' },
  { value: 'statistical', label: 'Statistical (not paid)' },
  { value: 'deemed', label: 'Deemed income (non-cash, taxable)' },
];
const typeLabel = (t) => TYPES.find((x) => x.value === t)?.label ?? t;
// Rigo's Treatment and Tax Payment columns, in words: a taxable earning is Regular or One time, and may recover its tax
// in the month it is paid.
// Which proration a head has (PS-2): days employed, unpaid leave, or both (the days paid).
const prorationLabel = (c) =>
  c.depends_on_payment_days && c.prorate_service ? 'Prorated' : c.prorate_service ? 'Prorated for days employed' : 'Unpaid leave deducted';
// Heads a formula refers to that are prorated already (a formula sees their prorated amount).
const proratedRefs = (formula, comps, code) => {
  const byCode = new Map(comps.map((c) => [c.code, c]));
  const refs = [...new Set(String(formula ?? '').match(/[A-Z][A-Z0-9_]*/g) ?? [])];
  return refs.filter((r) => r !== code && (byCode.get(r)?.depends_on_payment_days || byCode.get(r)?.prorate_service));
};
const taxLabel = (c) =>
  c.type !== 'earning'
    ? '—'
    : !c.taxable
      ? 'Not taxable'
      : `${c.tax_treatment === 'one_time' ? 'One time' : 'Regular'}${c.tax_on_payment ? ', on payment' : ''}`;

export default function StructuresPage() {
  const comps = useQuery(() => payApi.components(), []);
  const structs = useQuery(() => payApi.structures(), []);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [newS, setNewS] = useState(null);
  const set = (k, v) => setEdit((e) => e && { ...e, [k]: v });
  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      const { isNew, statutory: _s, ...b } = edit;
      // Only a taxable earning has a tax timing; a new head of another kind is sent with the defaults.
      if (isNew && !(b.type === 'earning' && b.taxable)) Object.assign(b, { taxTreatment: 'regular', taxOnPayment: false });
      if (b.type !== 'deduction') b.retirementFund = false;
      b.certificateGroup = (b.certificateGroup ?? '').trim() || null;
      let r;
      if (isNew) r = await payApi.createComponent(b);
      else {
        const { code, ...rest } = b;
        r = await payApi.updateComponent(code, rest);
      }
      if (r?.warnings?.length) toast.info(r.warnings.join(' '), 'Saved, but prorated twice');
      else toast.ok('Component saved.');
      setEdit(null);
      await comps.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const twice =
    edit && edit.formula && (edit.dependsOnPaymentDays || edit.prorateService)
      ? proratedRefs(edit.formula, comps.data?.components ?? [], edit.code)
      : [];
  const saveStructure = async () => {
    if (!newS) return;
    setBusy(true);
    try {
      const existing = structs.data?.structures.find((s) => s.code === newS.code);
      const nameNe = newS.nameNe.trim() || null;
      if (existing) {
        // Names change in place (payslips refer to the code and versions); changed components add a version.
        const last = (existing.versions?.[existing.versions.length - 1]?.components ?? []).map((c) => c.code);
        const renamed = newS.nameEn.trim() !== existing.name_en || nameNe !== (existing.name_ne ?? null);
        const recomposed = newS.components.join(',') !== last.join(',');
        if (!renamed && !recomposed) {
          toast.ok('Nothing changed.');
          setNewS(null);
          return;
        }
        if (renamed) await payApi.updateStructure(existing.id, { nameEn: newS.nameEn.trim(), nameNe });
        if (recomposed)
          await payApi.addVersion(
            existing.id,
            newS.components.map((code) => ({ code })),
          );
        toast.ok(recomposed ? `Saved as version ${(existing.versions?.length ?? 0) + 1}.` : 'Structure renamed.');
      } else {
        await payApi.createStructure({
          code: newS.code,
          nameEn: newS.nameEn.trim(),
          nameNe,
          components: newS.components.map((code) => ({ code })),
        });
        toast.ok('Structure saved.');
      }
      setNewS(null);
      await structs.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const isExistingStructure = !!newS && !!structs.data?.structures.some((s) => s.code === newS.code);

  return (
    <Stack gap="lg">
      <PageHeader
        title="Salary structures"
        subtitle="Components are the building blocks of a payslip, each with an optional formula. Structures bundle components; a structure version freezes once it is assigned to someone."
      />
      <Tabs defaultValue="components">
        <Tabs.List>
          <Tabs.Tab value="components">Components</Tabs.Tab>
          <Tabs.Tab value="structures">Structures</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="components" pt="lg">
          <SectionTitle
            hint="Statutory components (SSF, TDS and similar) are locked."
            actions={
              <Button
                leftSection={<IconPlus size={16} stroke={1.6} />}
                onClick={() =>
                  setEdit({
                    isNew: true,
                    code: '',
                    nameEn: '',
                    nameNe: '',
                    type: 'earning',
                    formula: '',
                    condition: '',
                    dependsOnPaymentDays: false,
                    prorateService: true,
                    taxable: true,
                    rounding: 'paisa',
                    sortOrder: 100,
                    active: true,
                    taxTreatment: 'regular',
                    taxOnPayment: false,
                    retirementFund: false,
                    certificateGroup: '',
                  })
                }
              >
                New component
              </Button>
            }
          >
            Components
          </SectionTitle>
          <DataTable
            rows={comps.data?.components ?? []}
            rowKey={(c) => c.code}
            loading={comps.loading}
            error={comps.error}
            emptyTitle="No components yet"
            emptyHint="Load the defaults from Setup, or add your first component."
            onRowClick={(c) =>
              setEdit({
                code: c.code,
                statutory: c.statutory,
                nameEn: c.name_en,
                nameNe: c.name_ne ?? '',
                type: c.type,
                formula: c.formula ?? '',
                condition: c.condition ?? '',
                dependsOnPaymentDays: c.depends_on_payment_days,
                prorateService: c.prorate_service,
                taxable: c.taxable,
                rounding: c.rounding,
                sortOrder: c.sort_order,
                active: c.active,
                taxTreatment: c.tax_treatment,
                taxOnPayment: c.tax_on_payment,
                retirementFund: c.retirement_fund,
                certificateGroup: c.certificate_group ?? '',
              })
            }
            columns={[
              {
                key: 'code',
                header: 'Component',
                render: (c) => (
                  <div>
                    <Group gap={6} wrap="nowrap">
                      <Text size="sm" fw={500} ff="monospace">
                        {c.code}
                      </Text>
                      {c.statutory ? <IconLock size={14} stroke={1.6} color="var(--hj-muted)" aria-label="Statutory" /> : null}
                      {!c.active ? (
                        <Badge size="sm" variant="light" color="gray">
                          Inactive
                        </Badge>
                      ) : null}
                    </Group>
                    <Text size="xs" c="dimmed">
                      {c.name_en}
                    </Text>
                  </div>
                ),
              },
              { key: 'type', header: 'Type', render: (c) => typeLabel(c.type) },
              { key: 'tax', header: 'Tax', render: (c) => taxLabel(c) },
              {
                key: 'formula',
                header: 'Formula',
                render: (c) =>
                  c.formula ? (
                    <Text size="xs" ff="monospace">
                      {c.formula}
                    </Text>
                  ) : (
                    <Text size="xs" c="dimmed">
                      Amount from assignment or input
                    </Text>
                  ),
              },
              {
                key: 'flags',
                header: '',
                render: (c) => (
                  <Group gap={4} wrap="nowrap">
                    {c.taxable ? (
                      <Badge size="sm" variant="light" color="gray">
                        Taxable
                      </Badge>
                    ) : null}
                    {c.depends_on_payment_days || c.prorate_service ? (
                      <Badge size="sm" variant="light" color="gray">
                        {prorationLabel(c)}
                      </Badge>
                    ) : null}
                    {c.retirement_fund ? (
                      <Badge size="sm" variant="light" color="gray">
                        Retirement fund
                      </Badge>
                    ) : null}
                  </Group>
                ),
              },
            ]}
          />
        </Tabs.Panel>
        <Tabs.Panel value="structures" pt="lg">
          <SectionTitle
            hint="Editing a structure adds a new version; existing assignments keep theirs."
            actions={
              <Button
                leftSection={<IconPlus size={16} stroke={1.6} />}
                onClick={() => setNewS({ code: '', nameEn: '', nameNe: '', components: ['BASIC'] })}
              >
                New structure
              </Button>
            }
          >
            Structures
          </SectionTitle>
          <DataTable
            rows={structs.data?.structures ?? []}
            rowKey={(s) => s.id}
            loading={structs.loading}
            error={structs.error}
            emptyTitle="No structures yet"
            emptyHint="Create a structure from your components, then assign it to employees."
            columns={[
              {
                key: 'code',
                header: 'Structure',
                render: (s) => (
                  <>
                    <Text size="sm" fw={500}>
                      {s.name_en}
                    </Text>
                    {s.name_ne ? (
                      <Text size="xs" c="dimmed" lang="ne">
                        {s.name_ne}
                      </Text>
                    ) : null}
                    <Text size="xs" c="dimmed" ff="monospace">
                      {s.code}
                    </Text>
                  </>
                ),
              },
              {
                key: 'versions',
                header: 'Versions',
                render: (s) => (
                  <Stack gap={4}>
                    {(s.versions ?? []).map((v) => (
                      <Group key={v.id} gap={6} wrap="nowrap" align="flex-start">
                        <Text size="xs" fw={500} w={24}>
                          v{v.version}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {v.components.map((c) => c.code).join(', ')}
                        </Text>
                        {v.frozenAt ? (
                          <IconLock
                            size={13}
                            stroke={1.6}
                            color="var(--hj-muted)"
                            aria-label="Frozen"
                            style={{ flex: 'none', marginTop: 2 }}
                          />
                        ) : null}
                      </Group>
                    ))}
                  </Stack>
                ),
              },
              {
                key: 'a',
                header: '',
                align: 'right',
                render: (s) => (
                  <Button
                    size="xs"
                    variant="default"
                    onClick={() =>
                      setNewS({
                        code: s.code,
                        nameEn: s.name_en,
                        nameNe: s.name_ne ?? '',
                        components: (s.versions?.[s.versions.length - 1]?.components ?? []).map((c) => c.code),
                      })
                    }
                  >
                    Edit
                  </Button>
                ),
              },
            ]}
          />
        </Tabs.Panel>
      </Tabs>

      <Modal
        opened={!!edit}
        onClose={() => setEdit(null)}
        title={edit?.isNew ? 'New component' : `Edit ${String(edit?.code)}`}
        size="lg"
        centered
      >
        {edit ? (
          <Stack>
            {edit.statutory ? (
              <Group gap={6} wrap="nowrap">
                <IconLock size={16} stroke={1.6} color="var(--hj-muted)" />
                <Text size="sm" c="dimmed">
                  Statutory component: its type and formula are set by law and cannot be changed.
                </Text>
              </Group>
            ) : null}
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput
                label="Code"
                description="Capitals, digits and underscores; used in formulas."
                value={String(edit.code)}
                onChange={(e) => set('code', e.currentTarget.value.toUpperCase().replace(/[^A-Z0-9_]/g, ''))}
                disabled={!edit.isNew}
                required
              />
              <TextInput
                label="Name"
                description="Shown on payslips."
                value={String(edit.nameEn)}
                onChange={(e) => set('nameEn', e.currentTarget.value)}
                required
              />
              <Select
                label="Type"
                value={String(edit.type)}
                onChange={(v) => v && set('type', v)}
                allowDeselect={false}
                disabled={!!edit.statutory}
                data={TYPES}
              />
              <Select
                label="Rounding"
                value={String(edit.rounding)}
                onChange={(v) => v && set('rounding', v)}
                allowDeselect={false}
                data={[
                  { value: 'paisa', label: 'To the paisa' },
                  { value: 'rupee', label: 'To the rupee' },
                ]}
              />
            </SimpleGrid>
            <TextInput
              label="Formula"
              description={'For example BASIC * 0.11. Leave blank to take the amount from the assignment or a one-time input.'}
              value={String(edit.formula ?? '')}
              onChange={(e) => set('formula', e.currentTarget.value)}
              disabled={!!edit.statutory}
              ff="monospace"
            />
            {twice.length ? (
              <Text size="sm" c="dimmed" className="hj-note">
                {twice.join(', ')} {twice.length === 1 ? 'is' : 'are'} already prorated, so this formula would be prorated twice. Turn off
                both proration switches below, or refer to a head that is not prorated.
              </Text>
            ) : null}
            <TextInput
              label="Condition"
              description={'Optional. Applies the component only when true, for example regime == "ssf".'}
              value={String(edit.condition ?? '')}
              onChange={(e) => set('condition', e.currentTarget.value)}
              ff="monospace"
            />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <NumberInput
                label="Sort order"
                description="Lower numbers appear first on the payslip."
                value={Number(edit.sortOrder) || 0}
                onChange={(v) => set('sortOrder', Number(v) || 0)}
              />
            </SimpleGrid>
            <Group gap="lg" wrap="wrap">
              <Switch
                label="Prorate for days employed (joiners and leavers)"
                checked={!!edit.prorateService}
                onChange={(e) => set('prorateService', e.currentTarget.checked)}
              />
              <Switch
                label="Deduct unpaid leave"
                checked={!!edit.dependsOnPaymentDays}
                onChange={(e) => set('dependsOnPaymentDays', e.currentTarget.checked)}
              />
              <Switch
                label="Taxable"
                checked={edit.type === 'deemed' || !!edit.taxable}
                disabled={edit.type === 'deemed'}
                onChange={(e) => set('taxable', e.currentTarget.checked)}
              />
              <Switch label="Active" checked={!!edit.active} onChange={(e) => set('active', e.currentTarget.checked)} />
            </Group>
            {edit.type === 'earning' && edit.taxable && !edit.statutory ? (
              <Stack gap={6}>
                <Text size="sm" fw={500}>
                  Tax
                </Text>
                <SegmentedControl
                  value={String(edit.taxTreatment ?? 'regular')}
                  onChange={(v) => set('taxTreatment', v)}
                  data={[
                    { value: 'regular', label: 'Regular' },
                    { value: 'one_time', label: 'One time' },
                  ]}
                />
                <Text size="xs" c="dimmed">
                  {edit.taxTreatment === 'one_time'
                    ? 'Counted for tax only in the month it is paid.'
                    : 'Counted for tax as if paid every month for the rest of the fiscal year.'}
                </Text>
                <Switch
                  label="Recover the tax in the month it is paid"
                  description="The extra tax this head causes is deducted in full when it is paid, not spread over the year."
                  checked={!!edit.taxOnPayment}
                  onChange={(e) => set('taxOnPayment', e.currentTarget.checked)}
                />
              </Stack>
            ) : null}
            {edit.type === 'earning' || edit.type === 'deemed' ? (
              <TextInput
                label="Tax certificate group"
                description="Heads with the same group print as one line on the tax certificate. Leave empty for its own line."
                maxLength={80}
                value={edit.certificateGroup ?? ''}
                onChange={(e) => set('certificateGroup', e.currentTarget.value)}
              />
            ) : null}
            {edit.type === 'deduction' && !edit.statutory ? (
              <Switch
                label="Retirement fund (other fund)"
                description="Counts toward the retirement deduction with SSF, PF and CIT, within the same limit."
                checked={!!edit.retirementFund}
                onChange={(e) => set('retirementFund', e.currentTarget.checked)}
              />
            ) : null}
            <Group justify="flex-end" mt="xs">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} onClick={save}>
                Save component
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal
        opened={!!newS}
        onClose={() => setNewS(null)}
        title={isExistingStructure ? 'Edit salary structure' : 'New salary structure'}
        centered
      >
        {newS ? (
          <Stack>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput
                label="Code"
                value={newS.code}
                onChange={(e) => setNewS({ ...newS, code: e.currentTarget.value.toUpperCase() })}
                required
              />
              <TextInput label="Name" value={newS.nameEn} onChange={(e) => setNewS({ ...newS, nameEn: e.currentTarget.value })} required />
              <TextInput
                label="Name in Nepali"
                description="Optional."
                lang="ne"
                value={newS.nameNe}
                onChange={(e) => setNewS({ ...newS, nameNe: e.currentTarget.value })}
              />
            </SimpleGrid>
            <MultiSelect
              label="Components"
              description="In payslip order."
              value={newS.components}
              onChange={(v) => setNewS({ ...newS, components: v })}
              data={(comps.data?.components ?? []).map((c) => c.code)}
              searchable
            />
            {isExistingStructure ? (
              <Text size="xs" c="dimmed">
                A structure with this code exists: a new name is saved in place, and changed components are saved as its next version
                (employees keep the version they were assigned).
              </Text>
            ) : null}
            <Group justify="flex-end" mt="xs">
              <Button variant="default" onClick={() => setNewS(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!newS.code || !newS.nameEn.trim() || !newS.components.length} onClick={saveStructure}>
                Save structure
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
