import { Anchor, Button, Group, Paper, Stack, Text } from '@mantine/core';
import { IconClipboardCheck, IconFilter } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { attendanceTools } from '../../api/attendanceTools';
import { useQuery } from '../../lib/useQuery';
import { IssueFilters, RemindAll, issueQuery } from './IssueFilters';

/**
 * Payroll pre-flight, as Rigo's Pre-Payroll Attendance Check: open attendance issues of the month in numbers, narrowed by
 * branch, department, level, worker category or employee, with Remind all per list and links to fix them and to the late
 * penalties.
 */
export function PayrollAttendanceCheck({ bsYear, bsMonth }) {
  const [f, setF] = useState({});
  const [filtering, setFiltering] = useState(false);
  const filters = issueQuery(f);
  const key = JSON.stringify(filters);
  const q = useQuery(() => attendanceTools.issueSummary(bsYear, bsMonth, filters), [bsYear, bsMonth, key]);
  const s = q.data;
  if (!s) return null;
  const pending = s.pendingLeave + s.pendingTime;
  const clean = !s.missing && !s.absent && !pending;
  const filtered = Object.keys(filters).length > 0;
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Group gap={8} wrap="nowrap">
            <IconClipboardCheck size={16} stroke={1.6} color={clean ? 'var(--hj-ok)' : 'var(--hj-warn)'} />
            <Text size="sm">
              {clean
                ? `No open attendance issues this month${filtered ? ' for these filters' : ''}.`
                : `${s.employees} people have open attendance issues: ${s.missing} missing punch(es), ${s.absent} unexplained absence(s), ${pending} request(s) waiting.`}
            </Text>
          </Group>
          <Group gap="md">
            <Button
              size="compact-sm"
              variant="subtle"
              leftSection={<IconFilter size={14} stroke={1.6} />}
              onClick={() => setFiltering((v) => !v)}
            >
              {filtered ? 'Filtered' : 'Filter'}
            </Button>
            <Anchor component={Link} to={`/attendance/issues?month=${bsYear}-${String(bsMonth).padStart(2, '0')}`} size="sm">
              Review and remind
            </Anchor>
            <Anchor component={Link} to="/attendance/penalties" size="sm">
              Late penalties
            </Anchor>
          </Group>
        </Group>
        {filtering ? <IssueFilters value={f} onChange={(patch) => setF((v) => ({ ...v, ...patch }))} /> : null}
        {clean ? null : <RemindAll kinds={['absent', 'leave', 'time']} counts={s.remind} from={s.from} to={s.to} filters={filters} />}
      </Stack>
    </Paper>
  );
}
