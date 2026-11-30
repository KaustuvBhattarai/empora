import { Anchor, Button, Group, Paper, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconAward, IconBeach, IconCake, IconClockEdit, IconClockPlus, IconPlane } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { dashboard as dashApi } from '../../api';
import { SectionTitle } from '../PageHeader';
import { eventText, holidayLines, quickRequests, waitingText } from '../../lib/homeCards';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const QUICK_ICON = { leave: IconBeach, time: IconClockEdit, overtime: IconClockPlus, travel: IconPlane };

/** Rigo's quick request buttons: each opens its form on its own page. */
function QuickRequests({ items }) {
  if (!items.length) return null;
  return (
    <div>
      <SectionTitle hint="Each one opens its form">Quick requests</SectionTitle>
      <Group gap="sm" wrap="wrap">
        {items.map((q) => {
          const Icon = QUICK_ICON[q.key];
          return (
            <Button key={q.key} component={Link} to={q.to} variant="default" leftSection={<Icon {...ICON} />}>
              {q.label}
            </Button>
          );
        })}
      </Group>
    </div>
  );
}

function Card({ title, action, children }) {
  return (
    <Paper withBorder radius="lg" p="md" component="section" aria-label={title}>
      <Group justify="space-between" mb="sm" wrap="nowrap">
        <Text fw={600}>{title}</Text>
        {action}
      </Group>
      {children}
    </Paper>
  );
}

function UpcomingHolidays({ holidays }) {
  const lines = holidayLines(holidays);
  return (
    <Card title="Upcoming holidays">
      {lines.length ? (
        <Stack gap="sm">
          {lines.map((h) => (
            <div key={h.key}>
              <Text size="sm" fw={500}>
                {h.name}
                {h.optional ? (
                  <Text span size="xs" c="dimmed">
                    {' '}
                    · optional
                  </Text>
                ) : null}
              </Text>
              <Text size="xs" c="dimmed">
                {h.bs} · {h.ad}
              </Text>
            </div>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No holidays in the coming year.
        </Text>
      )}
    </Card>
  );
}

function TeamRequests({ count, canOpenApprovals }) {
  return (
    <Card
      title="Team requests"
      action={
        canOpenApprovals ? (
          <Anchor component={Link} to="/approvals" size="sm">
            Open approvals
          </Anchor>
        ) : null
      }
    >
      <Group gap={8} align="baseline" wrap="nowrap">
        {count ? (
          <Text fz={28} fw={600} lh={1}>
            {count}
          </Text>
        ) : null}
        <Text size="sm" c="dimmed">
          {waitingText(count)}
        </Text>
      </Group>
    </Card>
  );
}

function TeamEvents({ events }) {
  return (
    <Card title="Team events">
      <Stack gap="sm">
        {events.map((e) => {
          const Icon = e.kind === 'birthday' ? IconCake : IconAward;
          return (
            <Group key={`${e.kind}-${e.employeeId}`} gap="sm" wrap="nowrap" align="flex-start">
              <Icon {...ICON} style={{ flex: 'none', marginTop: 2 }} aria-hidden />
              <div style={{ minWidth: 0 }}>
                <Text size="sm" fw={500} truncate>
                  {e.isMe ? `${e.name} (you)` : e.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {eventText(e)}
                </Text>
              </div>
            </Group>
          );
        })}
      </Stack>
    </Card>
  );
}

/**
 * Home (docs/rigo-parity CH-25, Rigo's Employee Dashboard): quick request buttons, the next three holidays, the requests
 * waiting for a manager's decision and the team's birthdays and work anniversaries. Read only: nothing here sends.
 */
export function SelfServiceCards() {
  const canOpen = useCanOpen();
  const q = useQuery(() => dashApi.meCards(), []);
  const d = q.data;
  const showRequests = !!d && (d.isManager || d.teamRequests > 0);
  const events = d?.teamEvents ?? [];
  return (
    <Stack gap="lg">
      <QuickRequests items={quickRequests(canOpen)} />
      {d ? (
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="lg">
          <UpcomingHolidays holidays={d.holidays} />
          {showRequests ? <TeamRequests count={d.teamRequests} canOpenApprovals={canOpen('/approvals')} /> : null}
          {events.length ? <TeamEvents events={events} /> : null}
        </SimpleGrid>
      ) : null}
    </Stack>
  );
}
