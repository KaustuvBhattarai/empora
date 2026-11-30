import { Button, Paper, SimpleGrid, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { useAuth } from '../../auth/AuthProvider';
import { AREA } from '../../lib/access';
import { channelsOff, graceSummary, switchesOn } from '../../lib/attendanceRules';
import { useQuery } from '../../lib/useQuery';
import { Field } from '../Kpi';
import { SectionTitle } from '../PageHeader';
import { AttendanceRuleDrawer } from './AttendanceRuleForm';

/** One person's attendance rules on their record (Workforce), for HR and attendance administrators. */
export function AttendanceRulesCard({ employeeId }) {
  const { hasRole } = useAuth();
  const allowed = hasRole(...AREA.attendance);
  const q = useQuery(() => (allowed ? attendanceTools.rule(employeeId) : Promise.resolve(null)), [employeeId, allowed]);
  const [editing, setEditing] = useState(null);
  const row = q.data?.row;
  if (!allowed || q.error || !row) return null;
  const r = row.rule;
  const on = switchesOn(r);
  const off = channelsOff(r);
  return (
    <Paper withBorder radius="lg" p="lg">
      <SectionTitle
        order={3}
        hint="How this person clocks in, and what the late penalty and reports do for them."
        actions={
          <Button size="xs" variant="default" onClick={() => setEditing(row)}>
            Edit
          </Button>
        }
      >
        Attendance rules
      </SectionTitle>
      <Stack gap="sm">
        <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }} spacing="md">
          <Field label="ATT mode">{r.attendanceMode === 'manual' ? 'Manual' : 'Auto'}</Field>
          <Field label="Device ID">{row.deviceId ?? 'None'}</Field>
          <Field label="Check-in turned off">{off.length ? off.join(', ') : 'None'}</Field>
          <Field label="Own grace">{graceSummary(r) || 'Follows the policy'}</Field>
        </SimpleGrid>
        <Text size="sm" c={on.length ? undefined : 'dimmed'}>
          {on.length ? on.join(' · ') : 'No exemptions or extra checks.'}
        </Text>
      </Stack>
      <AttendanceRuleDrawer row={editing} onClose={() => setEditing(null)} onSaved={() => void q.reload()} />
    </Paper>
  );
}
