import { Button, Group, Paper, Skeleton, Stack, Text } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { download } from '../../api/client';
import { settings as settingsApi } from '../../api';
import { ErrorState } from '../../components/feedback';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Administration > Settings > Configuration summary: Rigo's HR Configuration Check, read only. */
export function ConfigSummary() {
  const q = useQuery(() => settingsApi.summary(), []);
  if (q.error) return <ErrorState error={q.error} title="Could not load the summary" onRetry={() => void q.reload()} />;
  if (!q.data) return <Skeleton h={240} />;
  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-start">
        <Text size="sm" c="dimmed" maw={560}>
          What this company has set, in one place. Change a value on its own settings page; nothing here can be edited.
        </Text>
        <Button
          variant="default"
          leftSection={<IconDownload size={16} stroke={1.6} />}
          onClick={() => download('/settings/summary?format=csv', 'configuration-summary.csv').catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      {q.data.sections.map((s) => (
        <Paper key={s.key} withBorder p="lg">
          <SectionTitle>{s.title}</SectionTitle>
          <Stack gap={6} mt="sm">
            {s.rows.map((r) => (
              <Group key={r.label} justify="space-between" align="flex-start" wrap="nowrap" gap="lg">
                <Text size="sm" c="dimmed">
                  {r.label}
                </Text>
                <Text size="sm" ta="right" style={{ overflowWrap: 'anywhere' }}>
                  {r.value}
                </Text>
              </Group>
            ))}
          </Stack>
        </Paper>
      ))}
    </Stack>
  );
}
