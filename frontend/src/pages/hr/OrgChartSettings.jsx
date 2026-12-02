import { Button, Group, Radio, Stack, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';

/** Who may open the whole org chart (people.orgChart). */
export const ORG_CHART_AUDIENCES = [
  { value: 'everyone', label: 'Everyone', hint: 'Every employee can open the whole chart.' },
  { value: 'managers_hr', label: 'Managers and HR', hint: 'Managers and heads see the whole chart; others see their own reporting line.' },
  { value: 'hr', label: 'HR and administrators only', hint: 'Everyone else sees only their own reporting line.' },
];

/** Company and rules > Directory: who can see the org chart. */
export function OrgChartSettings({ value, onSaved }) {
  const [audience, setAudience] = useState(value?.audience ?? 'everyone');
  const [busy, setBusy] = useState(false);
  useEffect(() => setAudience(value?.audience ?? 'everyone'), [value]);
  const save = async () => {
    setBusy(true);
    try {
      await settingsApi.put('people.orgChart', { audience });
      toast.ok('Org chart settings saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="lg">
      <div>
        <SectionTitle hint="Who can open the whole chart in People. HR and administrators always can.">Org chart</SectionTitle>
        <Stack gap="md" mt="sm">
          <Radio.Group label="Who can see the org chart" value={audience} onChange={setAudience}>
            <Stack gap="sm" mt="xs">
              {ORG_CHART_AUDIENCES.map((a) => (
                <Radio key={a.value} value={a.value} label={a.label} description={a.hint} />
              ))}
            </Stack>
          </Radio.Group>
          <Text size="xs" c="dimmed">
            The directory&apos;s rules above apply to the chart too: people left out of the directory and the branch or department limits
            hold there as well. Someone who cannot open the chart still sees their manager and the people who report to them.
          </Text>
        </Stack>
      </div>
      <Group justify="flex-end">
        <Button loading={busy} onClick={save}>
          Save org chart settings
        </Button>
      </Group>
    </Stack>
  );
}
