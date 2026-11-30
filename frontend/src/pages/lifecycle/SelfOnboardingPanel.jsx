import { Anchor, Button, Group, Modal, MultiSelect, Radio, SegmentedControl, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconBell, IconSearch, IconUserPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { employees as empApi } from '../../api';
import { onboarding as api } from '../../api/people';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd, nptDateOf } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { remindSummary } from '../hr/reportChecks';
import { CaseDrawer } from './CaseDrawer';
import { askSummary, leftToDo, ONBOARDING_STATUS, remindable, waitingFor, waivable } from './selfOnboarding';

/** "Ask to complete": choose people; each sees the onboarding steps for what they are missing at their next sign-in. */
function AskModal({ opened, onClose, onDone }) {
  const [list, setList] = useState([]);
  const [ids, setIds] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!opened) return;
    setIds([]);
    empApi
      .list({ status: 'active' })
      .then((r) => setList(r.employees))
      .catch(() => setList([]));
  }, [opened]);
  const ask = async () => {
    setBusy(true);
    try {
      toast.ok(askSummary(await api.ask(ids)));
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Ask to complete their details" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Each person fills in only what is missing, at their next sign-in. A finished or waived onboarding opens again.
        </Text>
        <MultiSelect
          label="Employees"
          placeholder="Search by name or code"
          searchable
          leftSection={<IconSearch size={16} stroke={1.6} />}
          data={list.map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }))}
          value={ids}
          onChange={setIds}
          nothingFoundMessage="No employee matches that search"
          maxValues={500}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ids.length} onClick={() => void ask()}>
            Ask {ids.length > 1 ? `${ids.length} people` : ''}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Excuse one item, or the whole onboarding, with a reason (kept in the audit log). */
function WaiveModal({ row, onClose, onDone }) {
  const items = waivable(row);
  const [what, setWhat] = useState('item');
  const [item, setItem] = useState(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setWhat(waivable(row).length ? 'item' : 'all');
    setItem(null);
    setReason('');
  }, [row]);
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.waive(row.employeeId, { ...(what === 'item' ? { item } : {}), reason: reason.trim() });
      toast.ok(
        what === 'all'
          ? `${row.name}'s onboarding is waived.`
          : r.status === 'complete'
            ? `Waived. ${row.name} has nothing left to give.`
            : 'Waived.',
      );
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!row} onClose={onClose} title={row ? `Waive for ${row.name}` : ''} centered>
      {row ? (
        <Stack>
          <Radio.Group value={what} onChange={setWhat} label="What to waive">
            <Stack gap={8} mt={6}>
              <Radio value="item" label="One item they still have to give" disabled={!items.length} />
              <Radio value="all" label="The whole onboarding" />
            </Stack>
          </Radio.Group>
          {what === 'item' ? (
            <Select
              label="Item"
              data={items.map((i) => ({ value: i.key, label: i.label }))}
              value={item}
              onChange={setItem}
              allowDeselect={false}
            />
          ) : (
            <Text size="sm" c="dimmed">
              They reach Empora at their next sign-in. Anything they filled in but did not submit is dropped.
            </Text>
          )}
          <Textarea
            label="Reason"
            description="Kept in the audit log."
            required
            autosize
            minRows={2}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!reason.trim() || (what === 'item' && !item)} onClick={() => void save()}>
              Waive
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * The Self-onboarding tab: who is onboarding, what each still has to give, how long it has waited, reminders, asking
 * people to complete their details, waivers, and the person's onboarding checklist.
 */
export function SelfOnboardingPanel({ onSettings }) {
  const [show, setShow] = useState('open');
  const q = useQuery(() => api.list(show), [show]);
  const [sel, setSel] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [waiving, setWaiving] = useState(null);
  const [caseId, setCaseId] = useState(null);
  const rows = q.data?.rows ?? [];
  const counts = q.data?.counts ?? {};
  const reload = () => {
    setSel(new Set());
    void q.reload();
  };
  const remind = async (ids) => {
    if (!ids.length) {
      toast.ok('Nobody to remind: the people chosen are waiting for HR, not for themselves.');
      return;
    }
    setBusy(true);
    try {
      toast.ok(remindSummary(await api.remind(ids)));
      reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      {q.data && !q.data.policy.enabled ? (
        <Text size="sm" c="dimmed">
          Self-onboarding is switched off, so nobody is asked at sign-in.{' '}
          <Anchor component="button" type="button" size="sm" onClick={onSettings}>
            Open the settings
          </Anchor>
        </Text>
      ) : null}
      <StatStrip
        label="Self-onboarding at a glance"
        stats={[
          {
            key: 'p',
            label: 'Waiting for the employee',
            value: counts.pending ?? 0,
            help: 'Asked to complete their details; not yet submitted.',
          },
          { key: 's', label: 'Waiting for HR', value: counts.submitted ?? 0, help: 'Submitted; their details wait for approval.' },
          { key: 'c', label: 'Complete', value: counts.complete ?? 0 },
          { key: 'w', label: 'Waived', value: counts.waived ?? 0 },
        ]}
      />
      <Group justify="space-between" wrap="wrap">
        <SegmentedControl
          value={show}
          onChange={(v) => {
            setSel(new Set());
            setShow(v);
          }}
          data={[
            { value: 'open', label: 'In progress' },
            { value: 'complete', label: 'Complete' },
            { value: 'waived', label: 'Waived' },
            { value: 'all', label: 'All' },
          ]}
        />
        <Button leftSection={<IconUserPlus size={16} stroke={1.6} />} onClick={() => setAsking(true)}>
          Ask to complete
        </Button>
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={show === 'open' ? 'Nobody is onboarding right now' : 'Nobody here yet'}
        emptyHint="New employees are asked when their account is made. Use Ask to complete for someone already working here."
        selectable={show === 'open'}
        selected={sel}
        onSelect={setSel}
        bulkBar={
          <Button
            size="xs"
            leftSection={<IconBell size={14} stroke={1.8} />}
            loading={busy}
            onClick={() => void remind([...sel].filter((id) => remindable(rows.find((r) => r.employeeId === id) ?? {})))}
          >
            Send reminder
          </Button>
        }
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (r) => (
              <div>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {[r.empCode, r.designation].filter(Boolean).join(', ')}
                </Text>
              </div>
            ),
            sticky: true,
          },
          {
            key: 'status',
            header: 'Status',
            render: (r) => <StatusBadge label={ONBOARDING_STATUS[r.status].label} tone={ONBOARDING_STATUS[r.status].tone} />,
            nowrap: true,
          },
          { key: 'left', header: 'Still to do', render: (r) => <Text size="sm">{leftToDo(r)}</Text> },
          {
            key: 'waiting',
            header: 'Waiting',
            render: (r) => <span className="num">{waitingFor(r.waitingDays)}</span>,
            sortValue: (r) => r.waitingDays ?? -1,
            nowrap: true,
          },
          {
            key: 'reminded',
            header: 'Last reminder',
            render: (r) => <span className="num">{r.lastRemindedAt ? fmtAd(nptDateOf(r.lastRemindedAt)) : 'Never'}</span>,
            hideOnMobile: true,
            nowrap: true,
          },
          {
            key: 'actions',
            render: (r) => (
              <Group gap={4} wrap="nowrap" justify="flex-end">
                {remindable(r) ? (
                  <Button size="xs" variant="subtle" loading={busy} onClick={() => void remind([r.employeeId])}>
                    Remind
                  </Button>
                ) : null}
                {r.status === 'pending' || r.status === 'submitted' ? (
                  <Button size="xs" variant="subtle" onClick={() => setWaiving(r)}>
                    Waive
                  </Button>
                ) : null}
                {r.caseId ? (
                  <Button size="xs" variant="subtle" onClick={() => setCaseId(r.caseId)}>
                    Checklist
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ]}
      />
      <AskModal opened={asking} onClose={() => setAsking(false)} onDone={() => (setAsking(false), reload())} />
      <WaiveModal row={waiving} onClose={() => setWaiving(null)} onDone={() => (setWaiving(null), reload())} />
      <CaseDrawer caseId={caseId} onClose={() => setCaseId(null)} onChanged={() => void q.reload()} />
    </Stack>
  );
}
