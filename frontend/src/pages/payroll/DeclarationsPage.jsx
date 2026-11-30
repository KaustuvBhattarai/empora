import {
  Anchor,
  Button,
  Group,
  Modal,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
} from '@mantine/core';
import { IconCheck, IconSend, IconUserSearch, IconX } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { payroll as payApi } from '../../api';
import { taxSavings } from '../../api/security';
import { useAuth } from '../../auth/AuthProvider';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { capHints } from '../../lib/taxCaps';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { CitPlansView } from './CitPlansView';
import { DonationsRegister } from './DonationsRegister';
import { InsuranceView } from './InsuranceView';
import { MedicalExpenses } from './MedicalExpenses';

/** Tax declarations; payroll staff also see the CIT plans (Rigo's Monthly CIT Table, PP-18). */
export default function DeclarationsPage() {
  const { hasRole } = useAuth();
  const staff = hasRole('hr') || hasRole('payroll_admin');
  const [{ view }, setUrl] = useUrlFilters({ view: 'declarations' });
  const bs = safeAdToBs(todayNpt());
  const [fy, setFy] = useState(bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083);
  const toggle = staff ? (
    <SegmentedControl
      value={view}
      onChange={(v) => setUrl({ view: v })}
      aria-label="Show"
      data={[
        { value: 'declarations', label: 'Declarations' },
        { value: 'cit', label: 'CIT plan' },
        { value: 'insurance', label: 'Insurance' },
      ]}
    />
  ) : null;
  if ((view === 'cit' || view === 'insurance') && staff)
    return (
      <Stack gap="lg">
        <PageHeader
          title="Tax declarations"
          subtitle={
            view === 'cit'
              ? 'Each employee’s CIT for the year, month by month.'
              : 'Each employee’s life, health and housing insurance policies for the year.'
          }
          actions={
            <Select
              aria-label="Fiscal year"
              value={String(fy)}
              onChange={(v) => v && setFy(Number(v))}
              allowDeselect={false}
              data={[fy - 1, fy, fy + 1].map((y) => ({ value: String(y), label: `${y}/${String(y + 1).slice(-2)}` }))}
              w={140}
            />
          }
        />
        {toggle}
        {view === 'cit' ? <CitPlansView fy={fy} /> : <InsuranceView fy={fy} />}
      </Stack>
    );
  return <Declarations toggle={toggle} />;
}

/** Self-service tax declaration with HR verification. */
function Declarations({ toggle }) {
  const { user, hasRole } = useAuth();
  const bs = safeAdToBs(todayNpt());
  const currentFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const [fy, setFy] = useState(currentFy);
  const [employeeId, setEmployeeId] = useState(user?.employeeId ?? null);
  const q = useQuery(() => payApi.declaration(Number(fy), employeeId ?? undefined), [fy, employeeId], { enabled: !!employeeId });
  const [f, setF] = useState({
    lifePremium: 0,
    healthPremium: 0,
    citMonthly: 0,
    medicalCost: 0,
    otherRetirementAnnual: 0,
    donation: 0,
    externalCit: 0,
    housingPremium: 0,
  });
  // A request waiting for HR is shown instead of the verified figures, so HR checks exactly what was asked for.
  const pending = q.data?.pending ?? null;
  useEffect(() => {
    const d = q.data?.pending ?? q.data?.declaration;
    if (d)
      setF({
        lifePremium: Number(d.life_premium),
        healthPremium: Number(d.health_premium),
        citMonthly: Number(d.cit_monthly),
        medicalCost: Number(d.medical_cost),
        otherRetirementAnnual: Number(d.other_retirement_annual),
        donation: Number(d.donation ?? 0),
        externalCit: Number(q.data?.declaration?.external_cit ?? 0),
        housingPremium: Number(d.housing_premium ?? 0),
      });
    else
      setF({
        lifePremium: 0,
        healthPremium: 0,
        citMonthly: 0,
        medicalCost: 0,
        otherRetirementAnnual: 0,
        donation: 0,
        externalCit: 0,
        housingPremium: 0,
      });
  }, [q.data]);
  const [busy, setBusy] = useState(false);
  // Caps of the tax rules in force for the year (B26).
  const hints = capHints(q.data?.caps);
  const isVerifier = hasRole('hr');
  const status = pending ? 'submitted' : q.data?.declaration?.status;
  const canVerify = isVerifier && !!employeeId && status === 'submitted' && employeeId !== user?.employeeId;
  const forSomeoneElse = isVerifier && employeeId !== user?.employeeId;
  const fyOptions = [currentFy - 2, currentFy - 1, currentFy, currentFy + 1].map((y) => ({
    value: String(y),
    label: `FY ${y}/${String(y + 1).slice(-2)}`,
  }));
  const n = (k, label, hint) => (
    <NumberInput
      label={label}
      description={hint}
      value={f[k]}
      onChange={(v) => setF({ ...f, [k]: Number(v) || 0 })}
      min={0}
      thousandSeparator=","
      leftSection={
        <Text size="xs" c="dimmed">
          NPR
        </Text>
      }
      leftSectionWidth={42}
    />
  );
  const submit = async () => {
    setBusy(true);
    try {
      await payApi.saveDeclaration({
        ...(employeeId !== user?.employeeId ? { employeeId } : {}),
        fiscalYearStart: Number(fy),
        lifePremium: f.lifePremium.toFixed(2),
        healthPremium: f.healthPremium.toFixed(2),
        citMonthly: f.citMonthly.toFixed(2),
        medicalCost: f.medicalCost.toFixed(2),
        otherRetirementAnnual: f.otherRetirementAnnual.toFixed(2),
        donation: f.donation.toFixed(2),
        ...(employeeId !== user?.employeeId ? { externalCit: (f.externalCit ?? 0).toFixed(2) } : {}),
        housingPremium: f.housingPremium.toFixed(2),
        submit: true,
      });
      toast.ok(
        forSomeoneElse ? 'Declaration saved and verified. Payroll uses it from the next run.' : 'Declaration sent to HR for verification.',
      );
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  // A rejection always carries a reason, which the employee sees with the rejected declaration.
  const [rejecting, setRejecting] = useState(null);
  // HR's registers beside the declaration (Rigo's Medical Tax Credit; PR-21).
  const [view, setView] = useState('declaration');
  const verify = async (result, reason) => {
    if (!employeeId) return;
    try {
      await payApi.verifyDeclaration(employeeId, Number(fy), result, reason);
      toast.ok(result === 'verified' ? 'Declaration verified.' : 'Declaration rejected; the employee sees your reason.');
      setRejecting(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Tax declarations"
        subtitle="Insurance premiums and retirement contributions you declare reduce taxable income, within the legal limits. Keep the receipts; HR verifies them."
        actions={
          <>
            {isVerifier ? <EmployeePicker value={employeeId} onChange={setEmployeeId} label="" /> : null}
            <Select
              aria-label="Fiscal year"
              value={String(fy)}
              onChange={(v) => v && setFy(Number(v))}
              allowDeselect={false}
              data={fyOptions}
              w={140}
            />
          </>
        }
      />
      {toggle}
      {isVerifier ? (
        <SegmentedControl
          value={view}
          onChange={setView}
          data={[
            { value: 'declaration', label: 'Declaration' },
            { value: 'medical', label: 'Medical expenses', disabled: !(forSomeoneElse && employeeId) },
            { value: 'donations', label: 'Donations' },
          ]}
        />
      ) : null}
      {isVerifier && view === 'donations' ? (
        <DonationsRegister fy={Number(fy)} employeeId={forSomeoneElse ? employeeId : null} />
      ) : forSomeoneElse && employeeId && view === 'medical' ? (
        <MedicalExpenses employeeId={employeeId} fy={Number(fy)} />
      ) : !employeeId ? (
        <EmptyState
          icon={<IconUserSearch size={20} stroke={1.6} />}
          title="Pick an employee"
          hint="Choose someone above to view, edit or verify their declaration."
        />
      ) : (
        <Paper withBorder p="lg">
          <SectionTitle
            hint="Annual amounts unless marked monthly."
            actions={
              status ? (
                <StatusBadge status={status} />
              ) : (
                <Text size="sm" c="dimmed">
                  Not submitted
                </Text>
              )
            }
          >
            Deductions
          </SectionTitle>
          <SimpleGrid cols={{ base: 1, sm: 2 }} mt="sm">
            {n('lifePremium', 'Life insurance premium', hints.lifePremium)}
            {n('healthPremium', 'Health insurance premium', hints.healthPremium)}
            {n('housingPremium', 'Housing insurance premium', hints.housingPremium)}
            {n(
              'citMonthly',
              'CIT contribution (monthly)',
              'Counts toward the retirement limit: the lower of one third of income or NPR 500,000',
            )}
            {n('otherRetirementAnnual', 'Other approved retirement fund', 'Shares the CIT retirement limit')}
            {forSomeoneElse
              ? n('externalCit', 'External CIT (yearly)', 'CIT paid outside payroll this year; shares the retirement limit')
              : null}
            {n('medicalCost', 'Approved medical costs', hints.medicalCost)}
            {n('donation', 'Donations to approved organisations', `${hints.donation}; confirm with your accountant`)}
          </SimpleGrid>
          {pending ? (
            <Stack gap={4} mt="md">
              <Text size="sm" fw={600}>
                Waiting for verification{pending.note ? `: “${pending.note}”` : ''}
              </Text>
              {q.data?.declaration ? (
                <Text size="xs" c="dimmed">
                  Payroll keeps using the verified figures until this request is verified.
                </Text>
              ) : (
                <Text size="xs" c="dimmed">
                  Nothing is deducted until this request is verified.
                </Text>
              )}
              {(pending.proof_file_ids ?? []).length ? (
                <Group gap="xs">
                  {(pending.proof_file_ids ?? []).map((fid, i) => (
                    <Anchor key={fid} size="sm" href={taxSavings.fileUrl(pending.id, fid)} target="_blank" rel="noopener">
                      Proof {i + 1}
                    </Anchor>
                  ))}
                </Group>
              ) : (
                <Text size="xs" c="orange">
                  No proof files attached.
                </Text>
              )}
            </Stack>
          ) : null}
          <Group justify="flex-end" mt="lg" gap="xs">
            {canVerify ? (
              <>
                <Button variant="subtle" color="red" leftSection={<IconX size={16} stroke={1.6} />} onClick={() => setRejecting('')}>
                  Reject
                </Button>
                <Button leftSection={<IconCheck size={16} stroke={1.6} />} onClick={() => verify('verified')}>
                  Verify declaration
                </Button>
              </>
            ) : null}
            <Button
              variant={canVerify ? 'default' : 'filled'}
              leftSection={<IconSend size={16} stroke={1.6} />}
              loading={busy}
              onClick={submit}
            >
              {forSomeoneElse ? 'Save as verified' : 'Submit declaration'}
            </Button>
          </Group>
        </Paper>
      )}
      <Modal opened={rejecting !== null} onClose={() => setRejecting(null)} title="Reject declaration" centered>
        <Stack>
          <Textarea
            label="Reason"
            description="Shown to the employee, so say what to correct or which proof is missing."
            required
            autosize
            minRows={2}
            maxLength={500}
            value={rejecting ?? ''}
            onChange={(e) => setRejecting(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRejecting(null)}>
              Cancel
            </Button>
            <Button color="red" disabled={!(rejecting ?? '').trim()} onClick={() => verify('rejected', rejecting.trim())}>
              Reject
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
