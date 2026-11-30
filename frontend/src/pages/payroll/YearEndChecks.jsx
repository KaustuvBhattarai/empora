import { Anchor, Group, Paper, Stack, Text } from '@mantine/core';
import { Link } from 'react-router-dom';
import { StatusPill } from '../../components/StatusBadge';
import { plural } from '../../lib/format';

const SHOWN = 12;

/**
 * Rigo's Year End Payroll Approval box (PP-28): in Ashadh, the pre-flight's year-end checks, each with its count as a
 * dot and a word and the people it names. Shown on the Pre-flight and Approve steps of the month's regular run.
 */
export function YearEndChecks({ yearEnd }) {
  if (!yearEnd) return null;
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <div>
          <Text fw={600} size="sm">
            Year-end checks, FY {yearEnd.fiscalYear}
          </Text>
          <Text size="xs" c="dimmed">
            Ashadh closes the fiscal year: settle these before approving, or note why they stand.
          </Text>
        </div>
        {yearEnd.checks.map((c) => (
          <Stack key={c.code} gap={2}>
            <Group justify="space-between" wrap="nowrap" gap="sm">
              <Text size="sm">{c.label}</Text>
              <StatusPill tone={c.count ? 'warning' : 'success'}>{c.count ? plural(c.count, 'person', 'people') : 'None'}</StatusPill>
            </Group>
            {c.count ? (
              <Text size="xs" c="dimmed">
                {c.hint} {c.employees.slice(0, SHOWN).join(', ')}
                {c.employees.length > SHOWN ? ` and ${c.employees.length - SHOWN} more` : ''}.{' '}
                {c.to ? (
                  <Anchor component={Link} to={c.to} size="xs">
                    Open
                  </Anchor>
                ) : null}
              </Text>
            ) : null}
          </Stack>
        ))}
      </Stack>
    </Paper>
  );
}
