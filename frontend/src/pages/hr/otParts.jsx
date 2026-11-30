import { Alert, Button, Group, Modal, MultiSelect, NumberInput, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { IconSend } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { employees as empApi, ot as otApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { addDays, minutesToHm, todayNpt } from '../../lib/format';
import { resultSummary, timeSpan, typeOption } from '../../lib/otTypes';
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
 * past-dated window can be chosen (HR may file older days). `assign`: HR's Assign Overtime (AT-17), approved at once
 * without the chain. A request names its overtime type and start and end time where the company has types (Rigo).
 */
export function OtRequestModal({ opened, onClose, onDone, policy, crew, preset, limitPast, assign }) {
  const editing = !!preset?.id;
  const many = crew || assign;
  const [people, setPeople] = useState([]);
  const [ids, setIds] = useState([]);
  const [date, setDate] = useState(todayNpt());
  const [minutes, setMinutes] = useState(60);
  const [reason, setReason] = useState('');
  const [typeId, setTypeId] = useState(null);
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [busy, setBusy] = useState(false);
  // With one person chosen, only the types they are eligible for (PS-18); the server checks the others on saving.
  const onlyOne = ids.length === 1 ? ids[0] : null;
  const types = useQuery(
    () => (opened && !editing ? otApi.types(onlyOne ? { employeeId: onlyOne } : {}) : Promise.resolve(null)),
    [opened, editing, onlyOne],
  );
  const typeList = types.data?.types ?? [];
  const cap = policy?.capDayMin ?? 240;
  const pastDays = policy?.pastDatedDays ?? 7;
  useEffect(() => {
    if (!opened) return;
    setIds(preset?.employeeId ? [preset.employeeId] : []);
    setDate(preset?.localDate ?? todayNpt());
    setMinutes(preset?.requestedMin ?? 60);
    setReason(preset?.reason ?? '');
    setTypeId(null);
    setStart('');
    setEnd('');
  }, [opened, preset]);
  useEffect(() => {
    if (!opened || !many) return;
    empApi
      .list({ status: 'active' })
      .then((r) => setPeople(r.employees))
      .catch(() => setPeople([]));
  }, [opened, many]);
  const timed = !!start && !!end;
  const mins = timed ? timeSpan(start, end) : Number(minutes) || 0;
  const valid = !!date && mins >= 1 && mins <= cap && (!many || ids.length > 0) && !!start === !!end;
  const name = (id) => people.find((e) => e.id === id)?.name_en ?? 'Someone';
  const submit = async () => {
    setBusy(true);
    try {
      const body = {
        localDate: date,
        requestedMin: mins,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
        ...(typeId && !editing ? { otTypeId: typeId } : {}),
        ...(timed && !editing ? { startTime: start, endTime: end } : {}),
      };
      if (assign) {
        const { results } = await otApi.assign({ ...body, employeeIds: ids });
        const r = resultSummary(results, name);
        if (r.refused.length) toast.info(r.refused.join('\n'), `${r.done} assigned, ${r.refused.length} not assigned`);
        else toast.ok(`Overtime assigned to ${r.done} ${r.done === 1 ? 'person' : 'people'}.`);
      } else if (editing) {
        await otApi.updateRequest(preset.id, { ...body, reason: reason.trim() || null });
        toast.ok('Request updated.');
      } else if (crew && ids.length > 1) {
        const { results } = await otApi.requestMany({ ...body, employeeIds: ids });
        const filed = results.filter((x) => x.id).length;
        const refused = results.filter((x) => x.error);
        if (refused.length) {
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
    <Modal
      opened={opened}
      onClose={onClose}
      title={assign ? 'Assign overtime' : editing ? 'Change the overtime request' : 'Ask for overtime'}
      centered
    >
      <Stack>
        {many ? (
          <MultiSelect
            label="Employees"
            description={
              assign
                ? 'Each person is checked against the caps and assigned on their own.'
                : "Each person's request is checked and filed on its own."
            }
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
        {typeList.length ? (
          <Select
            label="Overtime type"
            placeholder="No type"
            clearable
            data={typeList.map(typeOption)}
            value={typeId}
            onChange={setTypeId}
          />
        ) : null}
        {!editing ? (
          <SimpleGrid cols={2}>
            <TextInput label="Start time" type="time" value={start} onChange={(e) => setStart(e.currentTarget.value)} />
            <TextInput
              label="End time"
              type="time"
              value={end}
              onChange={(e) => setEnd(e.currentTarget.value)}
              error={!!start !== !!end ? 'Give both times, or neither' : null}
            />
          </SimpleGrid>
        ) : null}
        <NumberInput
          label="Minutes"
          value={timed ? mins : minutes}
          onChange={setMinutes}
          readOnly={timed}
          variant={timed ? 'filled' : 'default'}
          min={1}
          max={cap}
          step={15}
          required
          description={`${timed ? 'From the start to the end time. ' : ''}${capLine(policy)}${limitPast ? ` Past days can be asked for up to ${pastDays} days back.` : ''}`}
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
            {assign ? 'Assign' : editing ? 'Save changes' : 'Send for approval'}
          </Button>
        </Group>
        <Text size="xs" c="dimmed">
          {assign
            ? 'Approved at once, without the approval chain, and shown as Admin. Nobody assigns overtime to themselves.'
            : 'Overtime counts only once it is approved; nobody approves their own.'}
        </Text>
      </Stack>
    </Modal>
  );
}
