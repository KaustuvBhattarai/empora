import { Badge, Group, Paper, Stack, Switch, Text, Tooltip } from '@mantine/core';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { dualDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * The optional holidays the signed-in employee can take in the coming year (Jitiya, Mohammad Jayanti, a community
 * festival, ...): each is a day off only for the employees who take it. Choosing one recalculates that day. A day that
 * has passed, or that payroll has locked, cannot be changed here; HR records it. Nothing about religion is asked or
 * kept: the choice is the day, not a faith.
 */
export default function MyOptionalHolidaysPage() {
  const q = useQuery(() => shiftApi.holidayElections(), []);
  const [busy, setBusy] = useState(null);
  const toggle = async (h) => {
    setBusy(h.holidayId);
    try {
      if (h.elected) await shiftApi.withdrawHolidayElection(h.electionId);
      else await shiftApi.electHoliday(h.holidayId);
      toast.ok(h.elected ? `${h.nameEn} is a working day for you again.` : `${h.nameEn} is now a day off for you.`);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (q.loading && !q.data) return <LoadingState lines={4} />;
  const list = q.data?.holidays ?? [];
  if (!list.length) {
    return (
      <EmptyState
        title="No optional holidays in the coming year"
        hint="Your company has not listed any optional holiday that applies to you. Holidays for everyone are on your roster."
      />
    );
  }
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed" maw={720}>
        These days are holidays only for the people who take them. Switch on the ones you observe; that day is then a holiday on your
        attendance instead of a working day.
      </Text>
      <Paper withBorder style={{ overflow: 'hidden' }}>
        {list.map((h, i) => {
          const d = dualDate(h.localDate);
          const control = (
            <Switch
              checked={h.elected}
              disabled={!h.canChange || (busy && busy !== h.holidayId) || (h.elected && !h.electionId)}
              onChange={() => toggle(h)}
              label={h.elected ? 'I take this day' : 'Working day'}
              aria-label={`${h.elected ? 'Stop taking' : 'Take'} ${h.nameEn}`}
            />
          );
          return (
            <Group
              key={h.holidayId}
              justify="space-between"
              wrap="wrap"
              gap="md"
              px="md"
              py={10}
              style={{ borderTop: i ? '1px solid var(--hj-line-soft)' : undefined }}
            >
              <div style={{ minWidth: 0, flex: '1 1 220px' }}>
                <Group gap={6} wrap="wrap">
                  <Text size="sm" fw={600}>
                    {h.nameEn}
                  </Text>
                  {h.genderScope === 'female' ? (
                    <Badge variant="light" color="grape" size="sm">
                      Women only
                    </Badge>
                  ) : null}
                </Group>
                <Text size="xs" c="dimmed" className="num">
                  {d.bsLong} · {d.ad}
                </Text>
              </div>
              {h.canChange ? (
                control
              ) : (
                <Tooltip label={h.reason ?? 'You cannot change this day.'}>
                  <div>{control}</div>
                </Tooltip>
              )}
            </Group>
          );
        })}
      </Paper>
    </Stack>
  );
}
