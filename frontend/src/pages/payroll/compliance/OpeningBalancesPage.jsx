import {
  ActionIcon,
  Button,
  Checkbox,
  Group,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { IconDownload, IconPencil, IconPlus, IconTrash, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { ApiError } from '../../../api/client';
import { ConfirmDialog } from '../../../components/ConfirmDialog';
import { DataTable } from '../../../components/DataTable';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { PageHeader } from '../../../components/PageHeader';
import { fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

const SOURCE = { previous_employer: 'Previous employer', go_live: 'Before Empora', other: 'Other' };
const empty = (fy) => ({
  employeeId: '',
  fiscalYearStart: fy,
  gross: '0',
  grossIncludesEmployer: false,
  taxable: null,
  tdsPaid: '0',
  sstPaid: '0',
  ssfDeduction: '0',
  pfDeduction: '0',
  citDeduction: '0',
  otherRfDeduction: '0',
  remoteAreaDeduction: '0',
  retirementEmployee: '0',
  retirementEmployer: '0',
  festivalPaid: false,
  months: 0,
  source: 'previous_employer',
  note: null,
});
// Rigo's columns first (its Download imports as it is; give the fiscal year above when the file has none), then Empora's.
const TEMPLATE =
  'emp_code,fiscal_year_start,gross,gross_includes_employer,ssf,pf,cit,other_rf,remote_area,sst_paid,tds_paid,festival_paid,months,source,note\n';

/** HR: income and tax a person had this fiscal year before Empora paid them, so the yearly tax is projected correctly. */
export default function OpeningBalancesPage() {
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const [fy, setFy] = useState(curFy);
  const [search, setSearch] = useState('');
  const [branch, setBranch] = useState(null);
  const [dept, setDept] = useState(null);
  const q = useQuery(() => compliance.openings(fy, search.trim()), [fy, search]);
  const all = q.data?.balances ?? [];
  const rows = all.filter((r) => (!branch || r.branch === branch) && (!dept || r.department === dept));
  const choices = (k) => [...new Set(all.map((r) => r[k]).filter(Boolean))].sort();
  const [form, setForm] = useState(null);
  const [del, setDel] = useState(null);
  const [csvOpen, setCsvOpen] = useState(false);
  const [csv, setCsv] = useState('');
  const [csvErrors, setCsvErrors] = useState([]);
  const [checked, setChecked] = useState(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      await compliance.saveOpening(form);
      toast.ok('Opening balance saved. It counts from the next pay run.');
      setForm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const doCheck = async () => {
    setBusy(true);
    setCsvErrors([]);
    setChecked(null);
    try {
      const r = await compliance.checkOpenings(csv, fy);
      setCsvErrors(r.errors ?? []);
      setChecked(r.rows ?? []);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const doImport = async () => {
    setBusy(true);
    setCsvErrors([]);
    setChecked(null);
    try {
      const r = await compliance.importOpenings(csv, fy);
      toast.ok(`${r.imported} opening balance${r.imported === 1 ? '' : 's'} imported.`);
      setCsvOpen(false);
      setCsv('');
      await q.reload();
    } catch (e) {
      const d = e instanceof ApiError ? e.details : undefined;
      if (d?.errors?.length) setCsvErrors(d.errors);
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const num = (k, label, hint) => (
    <NumberInput
      label={label}
      description={hint}
      value={Number(form?.[k] ?? 0)}
      min={0}
      thousandSeparator=","
      decimalScale={2}
      onChange={(v) => form && setForm({ ...form, [k]: String(Number(v) || 0) })}
      leftSection={
        <Text size="xs" c="dimmed">
          NPR
        </Text>
      }
      leftSectionWidth={42}
    />
  );
  const fyOptions = [curFy - 1, curFy, curFy + 1].map((y) => ({ value: String(y), label: `FY ${y}/${String(y + 1).slice(-2)}` }));

  return (
    <Stack gap="lg">
      <PageHeader
        title="Opening balances"
        subtitle="Pay and tax from earlier in the fiscal year that Empora did not pay: a previous employer for someone who joined mid-year, or months paid by the old system before go-live. They are added to year-to-date so each person's yearly tax is right."
        actions={
          <>
            <Select
              aria-label="Fiscal year"
              value={String(fy)}
              onChange={(v) => v && setFy(Number(v))}
              data={fyOptions}
              allowDeselect={false}
              w={140}
            />
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => compliance.openingsCsv(fy).catch((e) => toast.err(e))}
            >
              Download
            </Button>
            <Button
              variant="default"
              leftSection={<IconUpload size={16} stroke={1.6} />}
              onClick={() => {
                setCsv(TEMPLATE);
                setCsvErrors([]);
                setCsvOpen(true);
              }}
            >
              Import CSV
            </Button>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setForm(empty(fy))}>
              Add
            </Button>
          </>
        }
      />
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput label="Employee" placeholder="Name or code" value={search} onChange={(e) => setSearch(e.currentTarget.value)} w={220} />
        <Select label="Branch" clearable data={choices('branch')} value={branch} onChange={setBranch} w={200} />
        <Select label="Department" clearable data={choices('department')} value={dept} onChange={setDept} w={200} />
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No opening balances"
        emptyHint="Most people need none. Add one for a person who joined mid-year with income from a previous employer, or when moving from another payroll system."
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name_en}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code} · {SOURCE[r.source]}
                </Text>
              </>
            ),
          },
          {
            key: 'gross',
            header: 'Gross',
            align: 'right',
            render: (r) => (
              <>
                <span className="num">{fmtMoney(r.gross)}</span>
                {r.gross_includes_employer ? (
                  <Text size="xs" c="dimmed">
                    incl. contributions
                  </Text>
                ) : null}
              </>
            ),
          },
          ...[
            ['ssf_deduction', 'SSF'],
            ['pf_deduction', 'PF'],
            ['cit_deduction', 'CIT'],
            ['other_rf_deduction', 'Other RF'],
            ['remote_area_deduction', 'Remote area'],
            ['sst_paid', 'SST paid'],
            ['tds_paid', 'TDS paid'],
            ['taxable', 'Taxable'],
          ].map(([key, header]) => ({
            key,
            header,
            align: 'right',
            render: (r) => <span className="num">{fmtMoney(r[key], { decimals: 0 })}</span>,
          })),
          { key: 'fest', header: 'Festival paid', render: (r) => (r.festival_paid ? 'Yes' : 'No') },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Tooltip label="Edit">
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label="Edit"
                    onClick={() =>
                      setForm({
                        employeeId: r.employee_id,
                        fiscalYearStart: r.fiscal_year_start,
                        gross: r.gross,
                        grossIncludesEmployer: r.gross_includes_employer,
                        taxable: r.taxable,
                        tdsPaid: r.tds_paid,
                        sstPaid: r.sst_paid,
                        ssfDeduction: r.ssf_deduction,
                        pfDeduction: r.pf_deduction,
                        citDeduction: r.cit_deduction,
                        otherRfDeduction: r.other_rf_deduction,
                        remoteAreaDeduction: r.remote_area_deduction,
                        retirementEmployee: r.retirement_employee,
                        retirementEmployer: r.retirement_employer,
                        festivalPaid: r.festival_paid,
                        months: r.months,
                        source: r.source,
                        note: r.note,
                      })
                    }
                  >
                    <IconPencil size={16} stroke={1.6} />
                  </ActionIcon>
                </Tooltip>
                <Tooltip label="Delete">
                  <ActionIcon variant="subtle" color="red" aria-label="Delete" onClick={() => setDel(r)}>
                    <IconTrash size={16} stroke={1.6} />
                  </ActionIcon>
                </Tooltip>
              </Group>
            ),
          },
        ]}
      />

      <Modal opened={!!form} onClose={() => setForm(null)} title="Opening balance" size="lg" centered>
        {form ? (
          <Stack>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <EmployeePicker
                value={form.employeeId || null}
                onChange={(id) => setForm({ ...form, employeeId: id ?? '' })}
                required
                status="all"
              />
              <Select
                label="Source"
                value={form.source}
                onChange={(v) => v && setForm({ ...form, source: v })}
                allowDeselect={false}
                data={Object.entries(SOURCE).map(([value, label]) => ({ value, label }))}
              />
              {num('gross', 'Gross pay', 'Everything paid in the year before Empora')}
              {form.taxable === null ? (
                <Text size="sm" c="dimmed" mt="lg">
                  Taxable pay is worked out from the gross.{' '}
                  <Button variant="subtle" size="compact-sm" onClick={() => setForm({ ...form, taxable: form.gross })}>
                    Enter it
                  </Button>
                </Text>
              ) : (
                num('taxable', 'Taxable pay', "Including the employer's SSF/PF share if it was taxed")
              )}
              {num('tdsPaid', 'TDS paid', 'Income tax deducted')}
              {num('sstPaid', 'SST paid', 'Social security tax (the 1% band) deducted')}
              {num('ssfDeduction', 'SSF', 'Retirement deduction: SSF contributions')}
              {num('pfDeduction', 'PF', 'Provident fund contributions')}
              {num('citDeduction', 'CIT', 'Citizen Investment Trust')}
              {num('otherRfDeduction', 'Other RF', 'Other approved retirement funds')}
              {num('remoteAreaDeduction', 'Remote area', 'Remote area deduction already allowed')}
              <NumberInput
                label="Months"
                description="Months of pay included"
                value={form.months}
                min={0}
                max={12}
                onChange={(v) => setForm({ ...form, months: Number(v) || 0 })}
              />
              {num('retirementEmployee', 'Retirement, employee', 'SSF/PF employee share and CIT')}
              {num('retirementEmployer', 'Retirement, employer', 'SSF/PF employer share and gratuity')}
            </SimpleGrid>
            <Checkbox
              label="The gross includes the employer's SSF, PF and other retirement contributions"
              description="As Rigo's screen gives it. They are then counted in taxable pay once, not added again."
              checked={!!form.grossIncludesEmployer}
              onChange={(e) => setForm({ ...form, grossIncludesEmployer: e.currentTarget.checked })}
            />
            <Checkbox
              label="Festival allowance (Dashain) already paid this year"
              checked={form.festivalPaid}
              onChange={(e) => setForm({ ...form, festivalPaid: e.currentTarget.checked })}
            />
            <TextInput
              label="Note"
              value={form.note ?? ''}
              onChange={(e) => setForm({ ...form, note: e.currentTarget.value || null })}
              placeholder="Optional, e.g. previous employer's name"
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!form.employeeId} onClick={save}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal opened={csvOpen} onClose={() => setCsvOpen(false)} title="Import opening balances" size="xl" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            One row per employee, using the employee code. A file downloaded from Rigo&apos;s Opening Incomes and Taxes Paid screen imports
            as it is, for the fiscal year chosen above. Amounts in NPR; yes or no columns take yes or no; source is previous_employer,
            go_live or other. A blank taxable is worked out from the gross. Nothing is saved if any row has an error.
          </Text>
          <Textarea
            value={csv}
            onChange={(e) => {
              setCsv(e.currentTarget.value);
              setChecked(null);
            }}
            autosize
            minRows={8}
            maxRows={18}
            styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
          />
          {csvErrors.length ? (
            <Stack gap={2}>
              {csvErrors.slice(0, 12).map((x, i) => (
                <Text key={i} size="xs" c="red">
                  Row {x.row}: {x.message}
                </Text>
              ))}
              {csvErrors.length > 12 ? (
                <Text size="xs" c="red">
                  and {csvErrors.length - 12} more
                </Text>
              ) : null}
            </Stack>
          ) : null}
          {checked ? (
            <DataTable
              rows={checked}
              rowKey={(r) => `${r.empCode}:${r.fiscalYearStart}`}
              caption={`${checked.length} row${checked.length === 1 ? '' : 's'} ready${csvErrors.length ? `, ${csvErrors.length} with errors` : ''}`}
              pageSize={20}
              columns={[
                { key: 'emp', header: 'Employee', render: (r) => r.empCode },
                { key: 'fy', header: 'Fiscal year', render: (r) => r.fiscalYearStart },
                { key: 'gross', header: 'Gross', align: 'right', render: (r) => <span className="num">{fmtMoney(r.gross)}</span> },
                { key: 'taxable', header: 'Taxable', align: 'right', render: (r) => <span className="num">{fmtMoney(r.taxable)}</span> },
                { key: 'tds', header: 'TDS paid', align: 'right', render: (r) => <span className="num">{fmtMoney(r.tdsPaid)}</span> },
                { key: 'sst', header: 'SST paid', align: 'right', render: (r) => <span className="num">{fmtMoney(r.sstPaid)}</span> },
              ]}
            />
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCsvOpen(false)}>
              Cancel
            </Button>
            <Button variant="default" loading={busy} disabled={csv.trim().split('\n').length < 2} onClick={doCheck}>
              Check file
            </Button>
            <Button loading={busy} disabled={csv.trim().split('\n').length < 2} onClick={doImport}>
              Import
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title="Delete opening balance?"
        confirmLabel="Delete"
        message={`${del?.name_en ?? ''}'s opening balance for FY ${fy} will no longer count in their tax. Pay runs already locked are not changed.`}
        onConfirm={async () => {
          if (!del) return;
          try {
            await compliance.deleteOpening(del.id);
            toast.ok('Deleted.');
            setDel(null);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
