import { Button, Checkbox, Group, Paper, Radio, SimpleGrid, Stack, Switch, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { onboarding as api } from '../../api/people';
import { ErrorState, LoadingState } from '../../components/feedback';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { STEPS } from '../onboarding/onboardingSteps';

const people = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

/**
 * HR's self-onboarding settings: whether new employees fill in their own details at first sign-in, whom it applies to,
 * and which details, documents and photo are required. Required documents are the document types marked Required.
 */
export function SelfOnboardingSettings() {
  const q = useQuery(() => api.policy(), []);
  const [p, setP] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data) setP(q.data.policy);
  }, [q.data]);
  if (q.error) return <ErrorState title="Could not load the self-onboarding settings" error={q.error} onRetry={() => void q.reload()} />;
  if (!p) return <LoadingState label="Loading the self-onboarding settings" lines={4} />;
  const { fields, categories, documentsOn } = q.data;
  const toggle = (key, list, on) => setP({ ...p, [key]: on ? [...new Set([...p[key], list])] : p[key].filter((x) => x !== list) });
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.savePolicy(p);
      q.setData(r);
      toast.ok(r.asked ? `Saved. ${people(r.asked)} will be asked at their next sign-in.` : 'Settings saved.');
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="lg" maw={720}>
      <Stack gap="md">
        <Stack gap={2}>
          <Text fw={600}>Self-onboarding</Text>
          <Text size="sm" c="dimmed">
            New employees fill in the details HR has not entered, upload the required documents and a passport-size photo, then reach
            Empora. What they enter waits for HR&apos;s approval.
          </Text>
        </Stack>
        <Switch
          label="Ask employees to complete their details at first sign-in"
          checked={p.enabled}
          onChange={(e) => setP({ ...p, enabled: e.currentTarget.checked })}
        />
        <Radio.Group
          label="Apply to"
          value={p.applyTo}
          onChange={(v) => setP({ ...p, applyTo: v })}
          description="With everyone, existing employees complete only what is missing, at their next sign-in."
        >
          <Group gap="lg" mt={6}>
            <Radio value="new" label="New employees only" disabled={!p.enabled} />
            <Radio value="everyone" label="Everyone" disabled={!p.enabled} />
          </Group>
        </Radio.Group>
        <Stack gap={6}>
          <Text size="sm" fw={500}>
            Required details
          </Text>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
            {STEPS.filter((st) => fields.some((f) => f.step === st.key)).map((st) => (
              <Stack key={st.key} gap={6}>
                <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
                  {st.title}
                </Text>
                {fields
                  .filter((f) => f.step === st.key)
                  .map((f) => (
                    <Checkbox
                      key={f.key}
                      label={f.key === 'ssf_id' ? 'SSF ID (SSF members only)' : f.label}
                      checked={p.requiredFields.includes(f.key)}
                      onChange={(e) => toggle('requiredFields', f.key, e.currentTarget.checked)}
                      disabled={!p.enabled}
                    />
                  ))}
              </Stack>
            ))}
          </SimpleGrid>
        </Stack>
        <Stack gap={6}>
          <Text size="sm" fw={500}>
            Required documents
          </Text>
          {!documentsOn ? (
            <Text size="sm" c="dimmed">
              Documents are switched off for this company, so the document step is skipped.
            </Text>
          ) : null}
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing={6}>
            {categories
              .filter((c) => c.code !== 'photo')
              .map((c) => (
                <Checkbox
                  key={c.id}
                  label={c.name}
                  description={c.employeeCanUpload ? undefined : 'HR uploads this one'}
                  checked={p.requiredDocumentCategoryIds.includes(c.id)}
                  onChange={(e) => toggle('requiredDocumentCategoryIds', c.id, e.currentTarget.checked)}
                  disabled={!p.enabled}
                />
              ))}
          </SimpleGrid>
        </Stack>
        <Switch
          label="Passport-size photo required"
          description="Kept as a Photograph document for HR, and used as the profile photo."
          checked={p.photoRequired}
          onChange={(e) => setP({ ...p, photoRequired: e.currentTarget.checked })}
          disabled={!p.enabled}
        />
        <Group justify="flex-end">
          <Button loading={busy} onClick={() => void save()}>
            Save self-onboarding
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}
