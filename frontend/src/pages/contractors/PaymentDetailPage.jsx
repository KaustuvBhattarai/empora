import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Menu,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconAlertTriangle, IconChevronDown, IconInfoCircle, IconPaperclip } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { contractors as api, PAY_METHOD } from '../../api/contractors';
import { DateField } from '../../components/BsDatePicker';
import { ErrorState, LoadingState } from '../../components/feedback';
import { Field } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtAd, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { contractorLabel, kindLabel, npr, PaymentDrawer, PaymentStatus } from './shared';
import { WageSlips } from './WageSlips';

const DECISION = {
  approve: 'Approved',
  approved: 'Approved',
  reject: 'Not approved',
  rejected: 'Not approved',
  cancelled: 'Withdrawn',
  skipped: 'Skipped',
};
const UNIT = { day: 'days', hour: 'hours', job: 'jobs' };

/** One contractor payment: its figures and lines, what the tax rules applied, its approval, and the next step. */
export default function ContractorPaymentDetailPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const q = useQuery(() => api.payment(id), [id]);
  const [dialog, setDialog] = useState(null); // 'edit' | 'correct' | 'approve' | 'reject' | 'cancel' | 'pay'
  const [busy, setBusy] = useState(false);
  const [printing, setPrinting] = useState(false);
  const p = q.data?.payment;
  useEffect(() => {
    if (!printing) return undefined;
    const done = () => setPrinting(false);
    window.addEventListener('afterprint', done);
    const t = setTimeout(() => window.print(), 50);
    return () => {
      clearTimeout(t);
      window.removeEventListener('afterprint', done);
    };
  }, [printing]);

  const act = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      setDialog(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  if (q.loading && !p) return <LoadingState />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (!p) return null;
  const can = p.can;
  const blocking = p.issues.filter((i) => i.level === 'block');
  const warnings = p.issues.filter((i) => i.level !== 'block');
  const c = p.contractor;
  const sheet = p.payeeKind === 'direct_workers';
  const fromAttendance = p.source === 'attendance';
  const chk = p.attendanceCheck;

  return (
    <Stack gap="lg">
      <PageHeader
        back={{ to: '/contractors/payments', label: 'Payments' }}
        title={c ? contractorLabel(c) : p.payee}
        documentTitle="Contractor payment"
        subtitle={`${p.invoiceNo ? `Bill ${p.invoiceNo} · ` : ''}${fmtAd(p.from)} – ${fmtAd(p.to)}${p.correctsId ? ' · correction' : ''}`}
        actions={
          <Group gap="xs">
            {sheet ? (
              <Menu position="bottom-end">
                <Menu.Target>
                  <Button variant="default" rightSection={<IconChevronDown size={14} stroke={1.6} />}>
                    Wage sheet
                  </Button>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item onClick={() => setPrinting(true)}>Print wage slips</Menu.Item>
                  <Menu.Item onClick={() => api.downloadWageSheet(p.id).catch((e) => toast.err(e, 'Download failed'))}>
                    Download wage sheet (CSV)
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            ) : null}
            {can.refresh ? (
              <Button variant="default" loading={busy} onClick={() => act(() => api.refresh(p.id), 'Priced from attendance again.')}>
                Refresh from attendance
              </Button>
            ) : null}
            {can.edit ? (
              <Button variant="default" onClick={() => setDialog('edit')}>
                Edit
              </Button>
            ) : null}
            {can.cancel ? (
              <Button
                variant="default"
                color="red"
                onClick={() => (p.status === 'draft' ? act(() => api.cancel(p.id), 'Draft cancelled.') : setDialog('cancel'))}
              >
                Cancel payment
              </Button>
            ) : null}
            {can.withdraw ? (
              <Button
                variant="default"
                loading={busy}
                onClick={() => act(() => api.cancel(p.id), 'Withdrawn. It is no longer waiting for approval.')}
              >
                Withdraw
              </Button>
            ) : null}
            {can.correct ? (
              <Button variant="default" onClick={() => setDialog('correct')}>
                Correct
              </Button>
            ) : null}
            {can.decide ? (
              <>
                <Button variant="default" onClick={() => setDialog('reject')}>
                  Reject
                </Button>
                <Button onClick={() => setDialog('approve')}>Approve</Button>
              </>
            ) : null}
            {can.submit ? (
              <Button loading={busy} disabled={blocking.length > 0} onClick={() => act(() => api.submit(p.id), 'Sent for approval.')}>
                Submit for approval
              </Button>
            ) : null}
            {can.pay ? <Button onClick={() => setDialog('pay')}>Record as paid</Button> : null}
          </Group>
        }
      />

      <Group gap="xs">
        <PaymentStatus status={p.status} />
        <Text size="sm" c="dimmed">
          {c ? kindLabel(c.kind) : 'Wage sheet'} · {fromAttendance ? 'priced from attendance' : 'from the bill'}
        </Text>
      </Group>
      {blocking.length ? (
        <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} stroke={1.6} />} title="Fix before submitting">
          <Stack gap={2}>
            {blocking.map((i) => (
              <Text key={i.code} size="sm">
                {i.message}
              </Text>
            ))}
          </Stack>
        </Alert>
      ) : null}
      {warnings.length ? (
        <Alert color="yellow" variant="light" icon={<IconInfoCircle size={18} stroke={1.6} />} title="Check">
          <Stack gap={2}>
            {warnings.map((i) => (
              <Text key={i.code} size="sm">
                {i.message}
              </Text>
            ))}
          </Stack>
        </Alert>
      ) : null}
      {p.status === 'pending' && p.youPrepared ? (
        <Alert color="gray" variant="light" icon={<IconInfoCircle size={18} stroke={1.6} />}>
          You prepared this payment, so someone else approves it. It is in their Approvals.
        </Alert>
      ) : null}
      {p.approvalCheck && p.approvalCheck.status !== 'valid' ? (
        <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} stroke={1.6} />} title="The approval does not verify">
          {p.approvalCheck.reason}. It cannot be paid; cancel it and prepare it again.
        </Alert>
      ) : null}

      <SimpleGrid cols={{ base: 2, sm: 5 }}>
        <Field label="Work">{npr(p.gross)}</Field>
        <Field label="Service charge">{npr(p.serviceCharge)}</Field>
        <Field label={p.tax?.vatRate ? `VAT ${p.tax.vatRate}%` : 'VAT'}>{npr(p.vat)}</Field>
        <Field label={p.tax?.tdsRate ? `TDS ${p.tax.tdsRate}%` : 'TDS'}>{npr(p.tds)}</Field>
        <Field label="To pay">
          <Text fw={600}>{npr(p.net)}</Text>
        </Field>
      </SimpleGrid>
      {p.tax?.tdsLabel ? (
        <Text size="xs" c="dimmed">
          TDS: {p.tax.tdsLabel}
          {p.tax.tdsBasis ? ` (${p.tax.tdsBasis})` : ''}, on the work and service charge before VAT; rules in force on {fmtAd(p.tax.on)}.
        </Text>
      ) : null}

      {chk ? (
        <Alert
          color={Number(chk.difference) > 0 ? 'yellow' : 'gray'}
          variant="light"
          icon={<IconInfoCircle size={18} stroke={1.6} />}
          title="Against attendance"
        >
          <Text size="sm">
            Attendance prices {chk.workers === 1 ? 'the 1 worker' : `the ${chk.workers} workers`} at {npr(chk.priced)} ({Number(chk.days)}{' '}
            days, {Number(chk.otHours)} overtime hours, at the agreed rates with the service charge). The bill asks {npr(chk.billed)}
            {Number(chk.difference) === 0
              ? ', the same.'
              : Number(chk.difference) > 0
                ? `: ${npr(chk.difference)} more.`
                : `: ${npr(-Number(chk.difference))} less.`}
          </Text>
          {chk.unpriced.length ? (
            <Text size="xs" c="dimmed" mt={4}>
              No agreed rate for: {chk.unpriced.join(', ')}.
            </Text>
          ) : null}
        </Alert>
      ) : null}

      <SectionTitle>Lines</SectionTitle>
      <Table.ScrollContainer minWidth={560}>
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Description</Table.Th>
              <Table.Th ta="right">Quantity</Table.Th>
              <Table.Th ta="right">Rate</Table.Th>
              <Table.Th ta="right">Overtime</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
              {sheet ? (
                <>
                  <Table.Th ta="right">TDS</Table.Th>
                  <Table.Th ta="right">To pay</Table.Th>
                </>
              ) : null}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {p.lines.map((l) => (
              <Table.Tr key={l.id}>
                <Table.Td>
                  {l.description}
                  {l.employee && !l.description.startsWith(l.employee) ? (
                    <Text size="xs" c="dimmed">
                      {l.employee} ({l.employeeCode})
                    </Text>
                  ) : null}
                  {fromAttendance && l.origin === 'manual' ? (
                    <Group gap={6} mt={2} wrap="nowrap">
                      <Badge size="xs" color="gray" variant="light">
                        Changed
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {l.adjustReason}
                      </Text>
                    </Group>
                  ) : null}
                </Table.Td>
                <Table.Td ta="right">{l.quantity != null ? `${Number(l.quantity)} ${UNIT[l.unit] ?? l.unit ?? ''}` : '—'}</Table.Td>
                <Table.Td ta="right">{l.rate != null ? npr(l.rate) : '—'}</Table.Td>
                <Table.Td ta="right">{Number(l.otHours) ? `${Number(l.otHours)} h × ${npr(l.otRate)}` : '—'}</Table.Td>
                <Table.Td ta="right">{npr(l.amount)}</Table.Td>
                {sheet ? (
                  <>
                    <Table.Td ta="right">{npr(l.tds)}</Table.Td>
                    <Table.Td ta="right">{npr(l.net)}</Table.Td>
                  </>
                ) : null}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="xl">
        <Stack gap="sm">
          <SectionTitle>{c ? 'Contractor' : 'Payee'}</SectionTitle>
          {!c ? (
            <Text size="sm" c="dimmed">
              The company&apos;s own contract workers, each paid their line after TDS to their own bank account (or in cash against a
              signature on the wage sheet).
            </Text>
          ) : null}
          {c ? (
            <SimpleGrid cols={2}>
              <Field label="Type">{kindLabel(c.kind)}</Field>
              <Field label="PAN">{c.pan ?? 'Not on file'}</Field>
              <Field label="VAT">{c.vatRegistered ? `Registered${c.vatNo ? ` (${c.vatNo})` : ''}` : 'Not registered'}</Field>
              <Field label="Bank">{c.bankAccountLast4 ? `${c.bankName ?? 'Account'} ···${c.bankAccountLast4}` : 'Not on file'}</Field>
            </SimpleGrid>
          ) : null}
          {p.invoiceFileId ? (
            <Anchor href={api.invoiceUrl(p.id)} target="_blank" rel="noopener" size="sm">
              <Group gap={6} component="span">
                <IconPaperclip size={16} stroke={1.6} /> Copy of the bill
              </Group>
            </Anchor>
          ) : null}
          {p.description ? <Text size="sm">{p.description}</Text> : null}
          {p.correctsId ? (
            <Anchor component={Link} to={`/contractors/payments/${p.correctsId}`} size="sm">
              The payment this corrects
            </Anchor>
          ) : null}
          {p.corrections.map((x) => (
            <Anchor key={x.id} component={Link} to={`/contractors/payments/${x.id}`} size="sm">
              Correction of {npr(x.net)} ({x.status})
            </Anchor>
          ))}
        </Stack>
        <Stack gap="sm">
          <SectionTitle>History</SectionTitle>
          <History p={p} />
        </Stack>
      </SimpleGrid>

      {printing ? <WageSlips p={p} /> : null}
      <PaymentDrawer
        opened={dialog === 'edit' || dialog === 'correct'}
        onClose={() => setDialog(null)}
        payment={dialog === 'edit' ? p : null}
        correcting={dialog === 'correct' ? p : null}
        onSaved={(saved) => {
          setDialog(null);
          if (saved.id === p.id) q.reload();
          else nav(`/contractors/payments/${saved.id}`);
        }}
      />
      <ReasonDialog
        opened={dialog === 'approve' || dialog === 'reject' || dialog === 'cancel'}
        kind={dialog}
        net={p.net}
        busy={busy}
        onClose={() => setDialog(null)}
        onConfirm={(reason) =>
          dialog === 'cancel'
            ? act(() => api.cancel(p.id, reason), 'Payment cancelled.')
            : act(
                () => api.decide(p.id, dialog === 'approve' ? 'approve' : 'reject', reason),
                dialog === 'approve' ? 'Approved.' : 'Rejected.',
              )
        }
      />
      <PayDialog
        opened={dialog === 'pay'}
        p={p}
        busy={busy}
        onClose={() => setDialog(null)}
        onConfirm={(b) => act(() => api.pay(p.id, b), 'Recorded as paid.')}
      />
    </Stack>
  );
}

function History({ p }) {
  const rows = [
    p.createdBy ? { what: 'Prepared', who: p.createdBy, at: p.createdAt } : null,
    p.submittedAt ? { what: 'Submitted for approval', who: p.submittedBy, at: p.submittedAt } : null,
    ...p.approval
      .filter((a) => a.decision)
      .map((a) => ({ what: DECISION[a.decision] ?? a.decision, who: a.actor, at: a.actedAt, note: a.reason })),
    p.status === 'cancelled' && p.decisionNote ? { what: 'Cancelled', note: p.decisionNote } : null,
    p.paidAt
      ? {
          what: `Paid by ${PAY_METHOD[p.paymentMethod] ?? p.paymentMethod} on ${fmtAd(p.paidOn)}`,
          who: p.paidBy,
          at: p.paidAt,
          note: p.paymentRef ? `Reference ${p.paymentRef}` : null,
        }
      : null,
  ].filter(Boolean);
  return (
    <Stack gap="xs">
      {rows.map((r, i) => (
        <div key={i}>
          <Text size="sm">
            {r.what}
            {r.who ? ` · ${r.who}` : ''}
          </Text>
          <Text size="xs" c="dimmed">
            {r.at ? relativeTime(r.at) : ''}
            {r.note ? `${r.at ? ' · ' : ''}${r.note}` : ''}
          </Text>
        </div>
      ))}
    </Stack>
  );
}

const REASON_TEXT = {
  approve: { title: 'Approve the payment', label: 'Note (optional)', button: 'Approve', min: 0 },
  reject: { title: 'Reject the payment', label: 'Why (the preparer sees this)', button: 'Reject', min: 3 },
  cancel: { title: 'Cancel the approved payment', label: 'Why (nothing was paid)', button: 'Cancel payment', min: 3 },
};

function ReasonDialog({ opened, kind, net, busy, onClose, onConfirm }) {
  const [reason, setReason] = useState('');
  const t = REASON_TEXT[kind] ?? REASON_TEXT.approve;
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>{t.title}</Text>} centered onExitTransitionEnd={() => setReason('')}>
      <Stack gap="md">
        {kind === 'approve' ? (
          <Text size="sm">Approve {npr(net)}? It can then be paid; its figures are signed and cannot change.</Text>
        ) : null}
        <Textarea label={t.label} autosize minRows={2} value={reason} onChange={(e) => setReason(e.currentTarget.value)} data-autofocus />
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Back
          </Button>
          <Button
            color={kind === 'approve' ? undefined : 'red'}
            loading={busy}
            disabled={reason.trim().length < t.min}
            onClick={() => onConfirm(reason.trim())}
          >
            {t.button}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function PayDialog({ opened, p, busy, onClose, onConfirm }) {
  const [b, setB] = useState({ method: 'bank', reference: '', paidOn: todayNpt() });
  const needsRef = b.method !== 'cash';
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>Record as paid</Text>} centered>
      <Stack gap="md">
        <Text size="sm">
          {npr(p.net)} to {contractorLabel(p.contractor)}. Record it once the money has left the account.
        </Text>
        <Select
          label="How"
          data={Object.entries(PAY_METHOD).map(([value, label]) => ({ value, label }))}
          value={b.method}
          onChange={(v) => setB({ ...b, method: v })}
          allowDeselect={false}
        />
        <TextInput
          label={b.method === 'cheque' ? 'Cheque number' : 'Bank reference'}
          required={needsRef}
          disabled={!needsRef}
          value={b.reference}
          onChange={(e) => setB({ ...b, reference: e.currentTarget.value })}
        />
        <DateField label="Paid on" required value={b.paidOn} maxDate={todayNpt()} onChange={(v) => setB({ ...b, paidOn: v })} />
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Back
          </Button>
          <Button
            loading={busy}
            disabled={!b.paidOn || (needsRef && !b.reference.trim())}
            onClick={() => onConfirm({ method: b.method, reference: needsRef ? b.reference.trim() : null, paidOn: b.paidOn })}
          >
            Record as paid
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
