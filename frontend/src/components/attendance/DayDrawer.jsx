import { Button, Group, Stack, Table, Text } from '@mantine/core';
import { IconClockEdit } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { attendance as attApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { AREA } from '../../lib/access';
import { punchState, sourceName } from '../../lib/dailyAttendance';
import { fmtDateLong, fmtTime } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { ErrorState } from '../feedback';
import { Drawer } from '../Panel';
import { StatusBadge, toneVar } from '../StatusBadge';

const DIRECTION = { in: 'In', out: 'Out', break_out: 'Break out', break_in: 'Break in' };

/** A status word with a dot before it. */
function Dot({ tone, children }) {
  return (
    <Group gap={6} wrap="nowrap">
      <span aria-hidden style={{ width: 7, height: 7, borderRadius: 4, background: toneVar(tone), flex: 'none' }} />
      <Text size="sm">{children}</Text>
    </Group>
  );
}

/**
 * One person's day: every punch on it, the ones a correction replaced marked as replaced, and a way to fix the time.
 * `person` is { id, name, code }; `status` the day's status, shown in the header. `actions(punch, reload)` adds a
 * control to each counted punch (removing a wrong punch).
 */
export function DayDrawer({ opened, onClose, person, date, status, actions }) {
  const { hasRole } = useAuth();
  const q = useQuery(() => attApi.punches(person.id, date, date), [person?.id, date], { enabled: !!(opened && person?.id && date) });
  const canFix = hasRole('manager', ...AREA.attendance);
  const punches = q.data?.punches ?? [];
  return (
    <Drawer opened={opened} onClose={onClose} title={person ? `${person.name} · ${fmtDateLong(date)}` : ''} size="lg">
      <Stack gap="md">
        <Group justify="space-between" wrap="wrap">
          <Group gap="sm">
            {person?.code ? (
              <Text size="sm" c="dimmed">
                {person.code}
              </Text>
            ) : null}
            {status ? <StatusBadge status={status} /> : null}
          </Group>
          {canFix && person ? (
            <Button
              component={Link}
              to={`/attendance/fix?employeeId=${encodeURIComponent(person.id)}&date=${encodeURIComponent(date)}`}
              variant="default"
              size="xs"
              leftSection={<IconClockEdit size={16} stroke={1.6} />}
            >
              Fix time
            </Button>
          ) : null}
        </Group>
        {q.error ? (
          <ErrorState error={q.error} onRetry={q.reload} />
        ) : q.loading && !punches.length ? (
          <Text size="sm" c="dimmed">
            Loading punches…
          </Text>
        ) : !punches.length ? (
          <Text size="sm" c="dimmed">
            No punches on this day.
          </Text>
        ) : (
          <Table.ScrollContainer minWidth={520}>
            <Table verticalSpacing="xs" aria-label="Punches on this day">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Time</Table.Th>
                  <Table.Th>Direction</Table.Th>
                  <Table.Th>Source</Table.Th>
                  <Table.Th>Location or note</Table.Th>
                  <Table.Th>State</Table.Th>
                  {actions ? <Table.Th aria-label="Actions" /> : null}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {punches.map((p) => {
                  const st = punchState(p);
                  const gone = p.superseded || p.removed;
                  return (
                    <Table.Tr key={p.id} style={gone ? { opacity: 0.6 } : undefined}>
                      <Table.Td className="num" style={p.superseded ? { textDecoration: 'line-through' } : undefined}>
                        {fmtTime(p.punched_at)}
                      </Table.Td>
                      <Table.Td>{DIRECTION[p.direction] ?? 'Recorded'}</Table.Td>
                      <Table.Td>{sourceName(p.source_group) || (p.removed ? 'Removal' : '—')}</Table.Td>
                      <Table.Td>
                        <Text size="sm">{[p.place, p.off_site ? 'off site' : null].filter(Boolean).join(' · ') || '—'}</Text>
                        {p.note ? (
                          <Text size="xs" c="dimmed">
                            {p.note}
                          </Text>
                        ) : null}
                      </Table.Td>
                      <Table.Td>
                        <Dot tone={st.tone}>{st.word}</Dot>
                      </Table.Td>
                      {actions ? <Table.Td>{actions(p, q.reload)}</Table.Td> : null}
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>
    </Drawer>
  );
}
