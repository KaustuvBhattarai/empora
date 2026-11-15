import { Anchor, Button, Group, Paper, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { lifecycle } from '../../api/lifecycle';
import { SectionTitle } from '../../components/PageHeader';
import { CategoryBadge } from '../../components/StatusBadge';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { TaskRow } from './CaseDrawer';

const PEOPLE_SHOWN = 6;
const TASKS_SHOWN = 5;

/**
 * Home card: a joiner's getting-started tasks (or a leaver's clearance tasks), plus onboarding and exit tasks the
 * signed-in person owes for someone else. Renders nothing when there is nothing to do. Six people and five tasks each
 * show at first; "Show all" opens the rest here, so every task the person owes can be reached from the card, and the
 * server's count says when even that list is cut (audit 04 §13 E24).
 */
export function MyChecklistCard() {
  const canOpen = useCanOpen();
  const q = useQuery(() => lifecycle.myTasks(), []);
  const [allPeople, setAllPeople] = useState(false);
  const [openPeople, setOpenPeople] = useState({});
  const tasks = (q.data?.tasks ?? []).map((t) => ({ ...t, can_complete: true }));
  if (!tasks.length) return null;
  const total = q.data?.total ?? tasks.length;
  const own = tasks.filter((t) => t.own);
  const others = tasks.filter((t) => !t.own);
  const reload = () => {
    void q.reload();
  };
  const group = (list) => {
    const byPerson = new Map();
    for (const t of list) byPerson.set(t.employee_id, [...(byPerson.get(t.employee_id) ?? []), t]);
    return [...byPerson.values()];
  };
  return (
    <Paper withBorder p="lg">
      {own.length ? (
        <>
          <SectionTitle
            hint={
              own[0]?.kind === 'offboarding'
                ? 'Tasks to finish before your last day.'
                : 'A few things to set you up. Tick them off as you go.'
            }
          >
            {own[0]?.kind === 'offboarding' ? 'Before you leave' : 'Getting started'}
          </SectionTitle>
          <Stack gap="md" mb={others.length ? 'lg' : 0}>
            {own.map((t) => (
              <TaskRow key={t.id} task={t} onChanged={reload} />
            ))}
          </Stack>
        </>
      ) : null}
      {others.length ? (
        <>
          <SectionTitle hint="Onboarding and exit tasks waiting on you.">Checklist tasks for others</SectionTitle>
          <Stack gap="lg">
            {(() => {
              const people = group(others);
              const shown = allPeople ? people : people.slice(0, PEOPLE_SHOWN);
              return (
                <>
                  {shown.map((list) => {
                    const id = list[0].employee_id;
                    const rows = openPeople[id] ? list : list.slice(0, TASKS_SHOWN);
                    return (
                      <Stack key={id} gap="sm">
                        <Group gap={6}>
                          <Text size="sm" fw={600}>
                            {list[0].employee_name}
                          </Text>
                          <CategoryBadge size="xs">{list[0].kind === 'offboarding' ? 'Leaving' : 'Joining'}</CategoryBadge>
                        </Group>
                        {rows.map((t) => (
                          <TaskRow key={t.id} task={t} onChanged={reload} />
                        ))}
                        {list.length > TASKS_SHOWN ? (
                          <Group>
                            <Button size="compact-xs" variant="subtle" onClick={() => setOpenPeople((o) => ({ ...o, [id]: !o[id] }))}>
                              {openPeople[id] ? 'Show fewer' : `Show ${list.length - TASKS_SHOWN} more for ${list[0].employee_name}`}
                            </Button>
                          </Group>
                        ) : null}
                      </Stack>
                    );
                  })}
                  {people.length > PEOPLE_SHOWN ? (
                    <Group>
                      <Button size="xs" variant="default" onClick={() => setAllPeople((v) => !v)}>
                        {allPeople ? 'Show fewer people' : `Show all ${people.length} people`}
                      </Button>
                    </Group>
                  ) : null}
                </>
              );
            })()}
          </Stack>
        </>
      ) : null}
      {total > tasks.length ? (
        <Text size="xs" c="dimmed" mt="md">
          Showing the {tasks.length} tasks due soonest of {total}.{' '}
          {canOpen('/employees/onboarding') ? (
            <>
              The rest are on{' '}
              <Anchor component={Link} to="/employees/onboarding" size="xs">
                Onboarding
              </Anchor>{' '}
              and{' '}
              <Anchor component={Link} to="/employees/exits" size="xs">
                Exits
              </Anchor>
              .
            </>
          ) : (
            'Finish these and the next ones appear.'
          )}
        </Text>
      ) : null}
    </Paper>
  );
}
