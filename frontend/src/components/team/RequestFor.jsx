import { Button, Menu, Modal, Stack, Text } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { DateField } from '../BsDatePicker';
import { addDays, todayNpt } from '../../lib/format';
import { requestKinds } from '../../lib/myTeam';
import { LeaveApplyForm } from '../../pages/employee/LeavePage';
import { CorrectionForm } from '../../pages/employee/MyAttendancePage';
import { OtRequestModal, useOtPolicy } from '../../pages/hr/otParts';

export const REQUEST_KINDS = [
  { value: 'leave', label: 'Leave' },
  { value: 'time', label: 'Time request' },
  { value: 'ot', label: 'Overtime' },
];

/**
 * Rigo's "+ Assign request" on one row (CH-16): pick the kind; `onPick(person, kind)` opens it (RequestForWindows). A
 * proxy's row (CH-15) carries `scopes`: only those kinds are offered.
 */
export function RequestForMenu({ person, onPick, size = 'xs' }) {
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <Button
          size={size}
          variant="subtle"
          rightSection={<IconChevronDown size={14} stroke={1.6} />}
          aria-label={`Request for ${person.name_en}`}
        >
          Request for…
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        {requestKinds(REQUEST_KINDS, person.scopes).map((k) => (
          <Menu.Item key={k.value} onClick={() => onPick(person, k.value)}>
            {k.label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}

/**
 * The request windows for `target` = { person, kind } (one per page): leave, a time request or overtime filed for that
 * person. The request is theirs and goes to their own approvers; the server checks that the signed-in person may file
 * for them.
 */
export function RequestForWindows({ target, onClose, onDone }) {
  const [popup, setPopup] = useState(false);
  const [day, setDay] = useState(todayNpt());
  const policy = useOtPolicy();
  const person = target?.person;
  const kind = target?.kind;
  useEffect(() => {
    if (kind === 'time') setDay(todayNpt());
  }, [kind, person?.id]);
  const otPreset = useMemo(() => (person ? { employeeId: person.id } : null), [person]);
  const done = () => {
    onClose();
    onDone?.();
  };
  const name = person?.name_en ?? '';
  return (
    <>
      <Modal opened={kind === 'leave'} onClose={onClose} closeOnEscape={!popup} title={`Leave for ${name}`} size="lg">
        {kind === 'leave' ? (
          <LeaveApplyForm key={person.id} employeeId={person.id} onDone={done} onCancel={onClose} onPopup={setPopup} />
        ) : null}
      </Modal>
      <Modal opened={kind === 'time'} onClose={onClose} title={`Time request for ${name}`} size="md">
        {kind === 'time' ? (
          <Stack gap="md">
            <DateField
              label="Day"
              value={day}
              onChange={(v) => setDay(v || todayNpt())}
              maxDate={todayNpt()}
              minDate={addDays(todayNpt(), -90)}
              required
            />
            <Text size="xs" c="dimmed">
              The request goes to {name}&apos;s approvers.
            </Text>
            <CorrectionForm key={`${person.id}-${day}`} employeeId={person.id} date={day} onDone={done} />
          </Stack>
        ) : null}
      </Modal>
      <OtRequestModal opened={kind === 'ot'} onClose={onClose} onDone={onDone} policy={policy} preset={otPreset} limitPast />
    </>
  );
}
