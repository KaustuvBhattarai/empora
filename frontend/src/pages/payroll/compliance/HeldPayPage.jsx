import { Badge, Button, Group, Modal, SegmentedControl, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { compliance } from '../../../api/compliance';
import { BsMonthPicker } from '../../../components/BsDatePicker';
import { DataTable } from '../../../components/DataTable';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { PageHeader } from '../../../components/PageHeader';
import { bsMonthLabel, fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { useUrlFilters } from '../../../lib/useUrlFilters';
import { StoppedPay } from './StoppedPay';

const STATUS = { held: 'On hold', releasing: 'Paid with next run', released: 'Released', cancelled: 'Cancelled' };
const COLOR = { held: 'orange', releasing: 'blue', released: 'teal', cancelled: 'gray' };

/**
 * HR: Held and stopped pay. Stopped: Rigo's Stop Payment, standing until resumed. Held: pay held back from one run
 * (pending documents, an investigation) and releasing it. History: stops resumed or cancelled.
 */
export default function HeldPayPage() {
  const [{ view }, setFilters] = useUrlFilters({ view: 'stopped' });
  const [adding, setAdding] = useState(false);
  return (
    <Stack gap="lg">
      <PageHeader
        title="Held and stopped pay"
        subtitle="Stopped pay is not paid from the stop until it resumes. Held pay is paid later, with the next pay run or outside payroll."
        actions={
          <Group gap="xs">
            <SegmentedControl
              value={view}
              onChange={(v) => setFilters({ view: v })}
              data={[
                { value: 'stopped', label: 'Stopped' },
                { value: 'held', label: 'Held' },
                { value: 'history', label: 'History' },
              ]}
            />
            {view === 'stopped' ? (
              <Button color="red" variant="light" onClick={() => setAdding(true)}>
                Stop pay
              </Button>
            ) : null}
            {view === 'held' ? (
              <Button variant="light" onClick={() => setAdding(true)}>
                Defer pay
              </Button>
            ) : null}
          </Group>
        }
      />
      {view === 'held' ? (
        <HeldPay deferring={adding} onDeferred={() => setAdding(false)} />
      ) : (
        <StoppedPay view={view} adding={adding} onAdded={() => setAdding(false)} />
      )}
    </Stack>
  );
}

/** Rigo's Defer Payment: hold an employee's pay for a month, before or after its run is calculated. */
function DeferSheet({ opened, onClose, onSaved }) {
  const today = safeAdToBs(todayNpt());
  const [emp, setEmp] = useState(null);
  const [month, setMonth] = useState(today ? { year: today.year, month: today.month } : { year: 2083, month: 1 });
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await compliance.defer(emp, month.year, month.month, note.trim());
      toast.ok(r.deferred ? `Pay for ${r.month} will be held when its run is calculated.` : `Pay for ${r.month} is held.`);
      setEmp(null);
      setNote('');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Defer pay" centered>
      <Stack>
        <EmployeePicker value={emp} onChange={setEmp} required />
        <BsMonthPicker label="Month" value={month} onChange={setMonth} />
        <Textarea label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} required />
        <Text size="xs" c="dimmed">
          The month's net pay is held when its run is calculated. Release it after the run locks; the next run pays it as released pay, not
          taxed again.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} onClick={() => void save()} disabled={!emp || note.trim().length < 3}>
            Defer pay
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Pay held back from a run (or deferred to a month) and its release. */
function HeldPay({ deferring, onDeferred }) {
  const [tab, setTab] = useState('open');
  const q = useQuery(() => compliance.holds(tab), [tab]);
  const [cancelReason, setCancelReason] = useState('');
  const [rel, setRel] = useState(null);
  const [mode, setMode] = useState('payroll');
  const [note, setNote] = useState('');
  const [cancel, setCancel] = useState(null);
  const [busy, setBusy] = useState(false);
  const release = async () => {
    if (!rel) return;
    setBusy(true);
    try {
      await compliance.release(rel.id, mode, note.trim() || undefined);
      toast.ok(mode === 'payroll' ? `${rel.name_en}'s held pay will be paid in the next pay run.` : `Recorded as paid outside payroll.`);
      setRel(null);
      setNote('');
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          Net pay held back in a run is paid later: with the next pay run as a separate line (not taxed again), or recorded as paid outside
          payroll. Hold someone's pay from the pay run's review step.
        </Text>
        <SegmentedControl
          value={tab}
          onChange={(v) => setTab(v)}
          data={[
            { value: 'open', label: 'Current' },
            { value: 'released', label: 'History' },
            { value: 'cancelled', label: 'Cancelled' },
          ]}
        />
      </Group>
      <DataTable
        rows={q.data?.holds ?? []}
        rowKey={(h) => h.id}
        loading={q.loading}
        error={q.error}
        emptyTitle={tab === 'open' ? 'No pay on hold' : 'Nothing here'}
        {...(tab === 'open'
          ? { emptyHint: "Everyone is being paid. To hold someone's pay, open a pay run and use Hold pay on the review step." }
          : {})}
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (h) => (
              <>
                <Text size="sm" fw={500}>
                  {h.name_en}
                </Text>
                <Text size="xs" c="dimmed">
                  {h.emp_code}
                </Text>
              </>
            ),
          },
          {
            key: 'run',
            header: 'Held in',
            render: (h) =>
              h.run_id ? (
                <Link to={`/payroll/runs/${h.run_id}`}>{bsMonthLabel(h.bs_year, h.bs_month)}</Link>
              ) : (
                <>
                  <Text size="sm">{bsMonthLabel(h.bs_year, h.bs_month)}</Text>
                  <Text size="xs" c="dimmed">
                    Deferred; held when the run is calculated
                  </Text>
                </>
              ),
          },
          {
            key: 'amount',
            header: 'Net held',
            align: 'right',
            render: (h) => (
              <Text size="sm" fw={600} className="num">
                {h.run_id ? fmtMoney(h.amount) : '—'}
              </Text>
            ),
          },
          {
            key: 'reason',
            header: 'Reason',
            render: (h) => (
              <>
                <Text size="sm" lineClamp={2}>
                  {h.reason}
                </Text>
                <Text size="xs" c="dimmed">
                  {h.held_by_name ?? ''} · {fmtAd(h.held_at.slice(0, 10))}
                </Text>
              </>
            ),
          },
          {
            key: 'status',
            header: 'Status',
            render: (h) => (
              <>
                <Badge variant="light" color={COLOR[h.status]}>
                  {STATUS[h.status]}
                </Badge>
                {h.release_bs_year ? (
                  <Text size="xs" c="dimmed">
                    in {bsMonthLabel(h.release_bs_year, h.release_bs_month)}
                  </Text>
                ) : null}
              </>
            ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (h) =>
              h.status !== 'held' ? null : (
                <Group gap={6} justify="flex-end" wrap="nowrap">
                  {h.run_status === 'locked' ? (
                    <Button
                      size="xs"
                      variant="light"
                      onClick={() => {
                        setRel(h);
                        setMode('payroll');
                        setNote('');
                      }}
                    >
                      Release
                    </Button>
                  ) : (
                    <Button
                      size="xs"
                      variant="subtle"
                      color="gray"
                      onClick={() => {
                        setCancel(h);
                        setCancelReason('');
                      }}
                    >
                      {h.run_id ? 'Undo hold' : 'Cancel'}
                    </Button>
                  )}
                </Group>
              ),
          },
        ]}
      />
      <Modal opened={!!rel} onClose={() => setRel(null)} title={`Release ${rel?.name_en ?? ''}'s pay`} centered>
        <Stack>
          <Text size="sm">
            NPR <b className="num">{fmtMoney(rel?.amount, { currency: false })}</b> held in{' '}
            {rel ? bsMonthLabel(rel.bs_year, rel.bs_month) : ''}.
          </Text>
          <SegmentedControl
            value={mode}
            onChange={(v) => setMode(v)}
            fullWidth
            data={[
              { value: 'payroll', label: 'Pay with next run' },
              { value: 'outside', label: 'Already paid outside' },
            ]}
          />
          <Text size="xs" c="dimmed">
            {mode === 'payroll'
              ? 'Added to the next regular, supplementary or off-cycle run as "Released pay". Tax was already counted when the pay was held.'
              : 'Use this when HR has paid the amount another way (for example by cheque). Nothing is added to payroll.'}
          </Text>
          <TextInput label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} placeholder="Optional" />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRel(null)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={release}>
              Release
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal
        opened={!!cancel}
        onClose={() => setCancel(null)}
        title={cancel?.run_id ? 'Undo this hold?' : 'Cancel this deferral?'}
        centered
      >
        <Stack>
          <Text size="sm">
            {cancel?.name_en ?? ''} will be paid normally for {cancel ? bsMonthLabel(cancel.bs_year, cancel.bs_month) : ''}.
          </Text>
          <TextInput label="Reason" value={cancelReason} onChange={(e) => setCancelReason(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCancel(null)}>
              Keep
            </Button>
            <Button
              onClick={async () => {
                try {
                  await compliance.cancelHold(cancel.id, cancelReason.trim() || undefined);
                  toast.ok('Hold removed.');
                  setCancel(null);
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              {cancel?.run_id ? 'Undo hold' : 'Cancel deferral'}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <DeferSheet
        opened={!!deferring}
        onClose={onDeferred}
        onSaved={() => {
          onDeferred();
          void q.reload();
        }}
      />
    </Stack>
  );
}
