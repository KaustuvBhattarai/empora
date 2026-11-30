import { Button, Checkbox, Group, MultiSelect, Select, Stack, Switch, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { people } from '../../api/people';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { SectionTitle } from '../../components/PageHeader';

/** The directory fields HR can show (AD-12), in Rigo's wording. */
export const DIRECTORY_FIELD_OPTIONS = [
  { value: 'photo', label: 'Profile photo' },
  { value: 'name', label: 'Name', locked: true },
  { value: 'department', label: 'Department' },
  { value: 'branch', label: 'Branch' },
  { value: 'title', label: 'Job title' },
  { value: 'phone', label: 'Phone number' },
  { value: 'email', label: 'E-mail address' },
  { value: 'functionalTitle', label: 'Functional title' },
];

export const VISIBILITY_OPTIONS = [
  { value: 'company', label: "Everyone's information" },
  { value: 'branch', label: 'Branch colleague information' },
  { value: 'department', label: 'Department colleague information' },
];

/** The saved value with the defaults the server fills in (everything shown, everyone visible). */
export function directoryDefaults(v) {
  return {
    enabled: v?.enabled !== false,
    fields: v?.fields ?? DIRECTORY_FIELD_OPTIONS.map((f) => f.value),
    visibility: v?.visibility ?? 'company',
    seeAllLevelIds: v?.seeAllLevelIds ?? [],
    seeAllEmployeeIds: v?.seeAllEmployeeIds ?? [],
    hiddenEmployeeIds: v?.hiddenEmployeeIds ?? [],
  };
}

/** Company and rules > Directory: Rigo's Team Directory (fields, visibility, who sees everyone, the hide list). */
export function DirectorySettings({ value, onSaved }) {
  const [p, setP] = useState(() => directoryDefaults(value));
  const [busy, setBusy] = useState(false);
  useEffect(() => setP(directoryDefaults(value)), [value]);
  const levels = useQuery(() => people.listItems('levels'), []);
  const everyone = useQuery(() => people.directory({ limit: 1000 }), []);
  const levelData = (levels.data?.items ?? []).map((l) => ({ value: l.id, label: l.name_en }));
  const peopleData = (everyone.data?.people ?? []).map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }));
  const set = (k) => (v) => setP((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      await settingsApi.put('people.directory', p);
      toast.ok('Directory settings saved.');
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
        <SectionTitle hint="Which fields colleagues see, and whose colleagues they see. HR always sees everyone in full.">
          Team directory
        </SectionTitle>
        <Stack gap="md" mt="sm">
          <Switch
            label="Show the team directory to employees"
            checked={p.enabled}
            onChange={(e) => set('enabled')(e.currentTarget.checked)}
          />
          <Checkbox.Group
            label="Information shown in the directory"
            value={p.fields}
            onChange={(v) => set('fields')(['name', ...v.filter((x) => x !== 'name')])}
          >
            <Group gap="md" mt="xs">
              {DIRECTORY_FIELD_OPTIONS.map((f) => (
                <Checkbox key={f.value} value={f.value} label={f.label} disabled={f.locked} />
              ))}
            </Group>
          </Checkbox.Group>
          <Select
            label="Team directory visibility"
            description="Whose information an employee can see."
            data={VISIBILITY_OPTIONS}
            allowDeselect={false}
            value={p.visibility}
            onChange={(v) => v && set('visibility')(v)}
            w={{ base: '100%', sm: 320 }}
          />
          <MultiSelect
            label="Job levels that can see everyone's information"
            data={levelData}
            value={p.seeAllLevelIds}
            onChange={set('seeAllLevelIds')}
            searchable
            clearable
            placeholder={levelData.length ? 'Choose levels' : 'No job levels yet'}
          />
          <MultiSelect
            label="Specific people who can see everyone's information"
            data={peopleData}
            value={p.seeAllEmployeeIds}
            onChange={set('seeAllEmployeeIds')}
            searchable
            clearable
            placeholder="Choose people"
          />
          <MultiSelect
            label="Hide list"
            description="These people do not appear in the directory for anyone but HR."
            data={peopleData}
            value={p.hiddenEmployeeIds}
            onChange={set('hiddenEmployeeIds')}
            searchable
            clearable
            placeholder="Choose people to leave out"
          />
          <Text size="xs" c="dimmed">
            People always see their own card and the cards of their manager and their reports.
          </Text>
        </Stack>
      </div>
      <Group justify="flex-end">
        <Button loading={busy} onClick={save}>
          Save directory settings
        </Button>
      </Group>
    </Stack>
  );
}
