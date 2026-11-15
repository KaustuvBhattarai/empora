import { Stack, Text } from '@mantine/core';

// HR-raised requests: their lines are new facts (an event, a date) with no previous value, except a calibration's rating.
const HR_SECTIONS = ['salary', 'career', 'exit', 'disciplinary', 'calibration'];

/** Inbox card line for a profile change: section, each field from → to, the employee's note. */
export function ProfileChangeSummary({ summary }) {
  const changes = summary.changes ?? [];
  return (
    <Stack gap={2} component="span" style={{ display: 'flex' }}>
      <Text span size="sm">
        {String(summary.sectionLabel ?? 'Profile')}
        {summary.byHr ? (HR_SECTIONS.includes(summary.section) ? ' (second HR approval)' : ' (HR edit, second approval)') : ''}
        {summary.hasProof ? ', proof attached' : ''}
      </Text>
      {changes.slice(0, 4).map((c) => (
        <Text span key={c.label} size="xs" c="dimmed">
          {/* Salary and job requests list new facts (event, effective date) with no previous value. */}
          {c.label}: {c.from == null && HR_SECTIONS.includes(summary.section) ? '' : `${c.from ?? '(empty)'} → `}
          <Text span inherit c="var(--mantine-color-text)">
            {c.to ?? '(cleared)'}
          </Text>
        </Text>
      ))}
      {changes.length > 4 ? (
        <Text span size="xs" c="dimmed">
          and {changes.length - 4} more
        </Text>
      ) : null}
      {summary.reason ? (
        <Text span size="xs" c="dimmed">
          “{String(summary.reason)}”
        </Text>
      ) : null}
    </Stack>
  );
}
