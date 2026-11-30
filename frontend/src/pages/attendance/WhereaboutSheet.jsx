import { Group, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { dashboard as dashApi } from '../../api';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ErrorState } from '../../components/feedback';
import { Drawer } from '../../components/Panel';
import { toneVar } from '../../components/StatusBadge';
import { fmtDateLong, fmtTime } from '../../lib/format';
import { whereTone } from '../../lib/leaveTime';
import { useQuery } from '../../lib/useQuery';

/** RigoHR's Whereabout (AT-16): one person today and on each of the next seven days. */
export function WhereaboutSheet({ onClose }) {
  const [emp, setEmp] = useState(null);
  const q = useQuery(() => dashApi.whereabout(emp), [emp], { enabled: !!emp });
  const w = emp ? q.data : null;
  return (
    <Drawer opened onClose={onClose} title="Where is…" size="md">
      <Stack gap="md">
        <EmployeePicker value={emp} onChange={setEmp} label="Employee" placeholder="Search by name or code" />
        {q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : null}
        {w ? (
          <Stack
            gap={0}
            component="ul"
            style={{ listStyle: 'none', padding: 0, margin: 0 }}
            aria-label={`${w.employee.name}, the next days`}
          >
            {w.days.map((d) => (
              <Group
                key={d.date}
                component="li"
                justify="space-between"
                wrap="nowrap"
                py={8}
                style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}
              >
                <Text size="sm">{fmtDateLong(d.date)}</Text>
                <Stack gap={0} align="flex-end">
                  <Group gap={6} wrap="nowrap">
                    <span aria-hidden style={{ width: 7, height: 7, borderRadius: 4, background: toneVar(whereTone(d.kind)) }} />
                    <Text size="sm">{d.label}</Text>
                  </Group>
                  {d.detail || d.attendance?.firstIn ? (
                    <Text size="xs" c="dimmed">
                      {[d.detail, d.attendance?.firstIn ? `in ${fmtTime(d.attendance.firstIn)}` : null].filter(Boolean).join(' · ')}
                    </Text>
                  ) : null}
                </Stack>
              </Group>
            ))}
          </Stack>
        ) : null}
      </Stack>
    </Drawer>
  );
}
