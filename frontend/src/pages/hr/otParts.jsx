import { Alert, Button, Group, Modal, MultiSelect, NumberInput, Stack, Text, Textarea } from '@mantine/core';
import { IconSend } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { employees as empApi, ot as otApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { addDays, minutesToHm, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** The company's overtime rules (GET /ot/policy): caps and the past-dated window come from settings, never the page. */
export function useOtPolicy() {
  const q = useQuery(() => otApi.policy(), []);
  return q.data?.policy ?? null;
}

/** One line on the caps in force, e.g. "Up to 4 h a day and 24 h a week." */
export function capLine(policy) {
  if (!policy) return '';
  const legal = policy.capDayMin < policy.statutoryCapDayMin || policy.capWeekMin < policy.statutoryCapWeekMin;
  return `Up to ${minutesToHm(policy.capDayMin)} a day and ${minutesToHm(policy.capWeekMin)} a week${
    legal ? ' under company policy (the legal limit is 4 h a day and 24 h a week)' : ''
  }.`;
}

/** The pay-run notice of a decision that came after the period's pay run was calculated or locked. */
export function nextRunToast(r, done) {
  if (r && r.nextRun) toast.info(r.message, done);
  else toast.ok(done);
}

/**
 * Ask for overtime before it is worked (or within the past-dated window after). `crew`: a supervisor picks several
 * people of a team, each request filed or refused on its own. `preset`: `{ id?, employeeId?, localDate?, requestedMin?,
 * reason? }`; with `id` the pending request is corrected instead. `limitPast`: self-service, where only the company's
 * past-dated window can be chosen (HR may file older days).
 */
export function OtRequestModal({ opened, onClose, onDone, policy, crew, preset, limitPast }) {
  const editing = !!preset?.id;
  const [people, setPeople] = useState([]);
  const [ids, setIds] = useState([]);
  const [date, setDate] = useState(todayNpt());
  const [minutes, setMinutes] = useState(60);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const cap = policy?.capDayMin ?? 240;
  const pastDays = policy?.pastDatedDays ?? 7;
  useEffect(() => {
    if (!opened) return;
    setIds(preset?.employeeId ? [preset.employeeId] : []);
    setDate(preset?.localDate ?? todayNpt());
    setMinutes(preset?.requestedMin ?? 60);
    setReason(preset?.reason ?? '');
  }, [opened, preset]);
  useEffect(() => {
    if (!opened || !crew) return;
    empApi
      .list({ status: 'active' })
      .then((r) => setPeople(r.employees))
      .catch(() => setPeople([]));
  }, [opened, crew]);
  const mins = Number(minutes) || 0;
  const valid = !!date && mins >= 1 && mins <= cap && (!crew || ids.length > 0);
  const submit = async () => {
    setBusy(true);
    try {
      const body = { localDate: date, requestedMin: mins, ...(reason.trim() ? { reason: reason.trim() } : {}) };
      if (editing) {
        await otApi.updateRequest(preset.id, { ...body, reason: reason.trim() || null });
        toast.ok('Request updated.');
      } else if (crew && ids.length > 1) {
        const { results } = await otApi.requestMany({ ...body, employeeIds: ids });
        const filed = results.filter((x) => x.id).length;
        const refused = results.filter((x) => x.error);
        if (refused.length) {
          const name = (id) => people.find((e) => e.id === id)?.name_en ?? 'Someone';
          toast.info(refused.map((x) => `${name(x.employeeId)}: ${x.error}`).join('\n'), `${filed} filed, ${refused.length} not filed`);
        } else toast.ok(`${filed} requests filed for approval.`);
      } else {
        await otApi.request({ ...body, ...(crew || preset?.employeeId ? { employeeId: ids[0] } : {}) });
        toast.ok('Request sent for approval.');
      }
      onDone?.();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={editing ? 'Change the overtime request' : 'Ask for overtime'} centered>
      <Stack>
        {crew ? (
          <MultiSelect
            label="Employees"
            description="Each person's request is checked and filed on its own."
            searchable
            required
            data={people.map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }))}
            value={ids}
            onChange={setIds}
            nothingFoundMessage="No employee matches that search"
          />
        ) : null}
        <DateField
          label="Date"
          value={date}
          onChange={setDate}
          required
          {...(limitPast ? { minDate: addDays(todayNpt(), -pastDays) } : {})}
        />
        <NumberInput
          label="Minutes"
          value={minutes}
          onChange={setMinutes}
          min={1}
          max={cap}
          step={15}
          required
          description={`${capLine(policy)}${limitPast ? ` Past days can be asked for up to ${pastDays} days back.` : ''}`}
        />
        <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} maxLength={500} />
        {mins > cap ? (
          <Alert color="red" variant="light">
            More than the daily cap of {minutesToHm(cap)}.
          </Alert>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button leftSection={<IconSend size={16} stroke={1.6} />} disabled={!valid} loading={busy} onClick={submit}>
            {editing ? 'Save changes' : 'Send for approval'}
          </Button>
        </Group>
        <Text size="xs" c="dimmed">
          Overtime counts only once it is approved; nobody approves their own.
        </Text>
      </Stack>
    </Modal>
  );
}
