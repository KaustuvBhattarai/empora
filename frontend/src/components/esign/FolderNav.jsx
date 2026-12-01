import { Badge, NavLink, Select, Stack } from '@mantine/core';
import { IconAlertCircle, IconBan, IconCircleCheck, IconClock, IconFiles, IconPencil, IconThumbDown } from '@tabler/icons-react';

const ICONS = {
  action: IconAlertCircle,
  waiting: IconClock,
  drafts: IconPencil,
  completed: IconCircleCheck,
  declined: IconThumbDown,
  voided: IconBan,
  all: IconFiles,
};

/** The Signing page's folders with their counts: a list on the left, or a select above the list on phones. */
export function FolderNav({ folders, counts, value, onChange, phone }) {
  if (phone)
    return (
      <Select
        aria-label="Folder"
        allowDeselect={false}
        value={value}
        onChange={(v) => v && onChange(v)}
        data={folders.map((f) => ({ value: f.id, label: `${f.label} (${counts[f.id] ?? 0})` }))}
        comboboxProps={{ withinPortal: true }}
      />
    );
  return (
    <Stack gap={2} component="nav" aria-label="Folders">
      {folders.map((f) => {
        const Icon = ICONS[f.id];
        const n = counts[f.id] ?? 0;
        const urgent = f.id === 'action' && n > 0;
        return (
          <NavLink
            key={f.id}
            label={f.label}
            active={value === f.id}
            aria-current={value === f.id ? 'page' : undefined}
            onClick={() => onChange(f.id)}
            leftSection={<Icon size={18} stroke={1.6} />}
            rightSection={
              n ? (
                <Badge size="sm" variant={urgent ? 'filled' : 'light'} color={urgent ? 'orange' : 'gray'} circle={n < 10}>
                  {n}
                </Badge>
              ) : null
            }
            style={{ borderRadius: 'var(--mantine-radius-md)' }}
          />
        );
      })}
    </Stack>
  );
}
