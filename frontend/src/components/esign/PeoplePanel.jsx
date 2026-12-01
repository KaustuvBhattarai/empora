import { ActionIcon, Anchor, MultiSelect, SegmentedControl, Select, Stack, Text, UnstyledButton } from '@mantine/core';
import { IconArrowDown, IconArrowUp, IconX } from '@tabler/icons-react';
import { FIELD_TYPES, kindOf } from './fields';
import { ROLES, signingOrder, signs } from './recipients';

const PLACE_TEXT = { company: 'Company', recipient: 'Recipient' };

/** "Signature, name, date" for a group of the written document's places. */
const placeKinds = (boxes) => {
  const s = [...new Set(boxes.map((b) => FIELD_TYPES[kindOf(b)].label.toLowerCase()))].join(', ');
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/**
 * Who the document goes to, on the left of the field editor: the written document's places and who takes each, the
 * people (each signs or gets a copy, in order when signing in order), and HR's own fields. Clicking a person chooses
 * whose fields the palette places.
 *
 * roles: the wizard's roles (people, then "Me"), each with its colour; `active` the chosen one.
 */
export function PeoplePanel({
  roles,
  active,
  onSelect,
  people,
  empOptions,
  onAdd,
  onRole,
  onMove,
  onRemove,
  sequential,
  setSequential,
  placed,
  who,
  onChoose,
}) {
  const order = signingOrder(people);
  const signers = people.filter(signs).length;
  const copies = people.length - signers;
  const groups = ['company', 'recipient'].filter((r) => placed?.[r]?.length);
  const meIndex = roles.findIndex((r) => r.me);
  const me = roles[meIndex];

  return (
    <Stack gap="md">
      {groups.length ? (
        <Stack gap={6}>
          <Text size="sm" fw={600}>
            Places in this document
          </Text>
          {groups.map((r) => (
            <div key={r} className="hj-pp-place" data-open={!who?.[r] || undefined}>
              <Text size="xs">
                <Text span fw={600} inherit>
                  {PLACE_TEXT[r]}
                </Text>{' '}
                <Text span c="dimmed" inherit>
                  {placeKinds(placed[r]).toLowerCase()}
                </Text>
              </Text>
              <Select
                size="xs"
                aria-label={r === 'company' ? 'Who signs for the company' : 'Who the document is for'}
                searchable
                clearable
                data={empOptions}
                value={who?.[r]?.employeeId ?? null}
                onChange={(v) => onChoose(r, v)}
                placeholder="Who?"
                nothingFoundMessage="No one found"
                comboboxProps={{ withinPortal: true }}
              />
            </div>
          ))}
        </Stack>
      ) : null}

      <Stack gap={6}>
        <div className="hj-pp-head">
          <Text size="sm" fw={600}>
            People
          </Text>
          {people.length ? (
            <Text size="xs" c="dimmed">
              {signers} sign{signers === 1 ? 's' : ''}
              {copies ? `, ${copies} ${copies === 1 ? 'gets a copy' : 'get a copy'}` : ''}
            </Text>
          ) : null}
        </div>
        {people.map((p, i) => {
          const r = roles[i];
          const isSigner = signs(p);
          const n = order[p.employeeId];
          return (
            <div key={p.employeeId} className="hj-pp-row" data-active={i === active || undefined} style={{ '--c': r?.color }}>
              <UnstyledButton
                className="hj-pp-pick"
                onClick={() => onSelect(i)}
                aria-pressed={i === active}
                aria-label={`${p.name}: ${isSigner ? `signs, ${p.placements.length} field${p.placements.length === 1 ? '' : 's'}` : 'gets a copy'}`}
              >
                <span className="hj-pp-badge" data-dot={!(sequential && isSigner) || undefined} data-copy={!isSigner || undefined}>
                  {sequential && isSigner ? n : null}
                </span>
                <span style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500} truncate>
                    {p.name}
                  </Text>
                  <Text size="xs" c="dimmed" truncate>
                    {isSigner ? `${p.placements.length} field${p.placements.length === 1 ? '' : 's'}` : 'No fields'}
                  </Text>
                </span>
              </UnstyledButton>
              <Select
                size="xs"
                className="hj-pp-role"
                aria-label={`What ${p.name} does`}
                data={ROLES}
                value={p.role ?? 'sign'}
                allowDeselect={false}
                onChange={(v) => v && onRole(i, v)}
                comboboxProps={{ withinPortal: true }}
              />
              {sequential && isSigner && signers > 1 ? (
                <Stack gap={0}>
                  <ActionIcon size={16} variant="subtle" color="gray" disabled={n === 1} onClick={() => onMove(i, -1)} aria-label={`Move ${p.name} up`}>
                    <IconArrowUp size={12} />
                  </ActionIcon>
                  <ActionIcon
                    size={16}
                    variant="subtle"
                    color="gray"
                    disabled={n === signers}
                    onClick={() => onMove(i, 1)}
                    aria-label={`Move ${p.name} down`}
                  >
                    <IconArrowDown size={12} />
                  </ActionIcon>
                </Stack>
              ) : null}
              <ActionIcon size="sm" variant="subtle" color="gray" onClick={() => onRemove(i)} aria-label={`Remove ${p.name}`}>
                <IconX size={14} />
              </ActionIcon>
            </div>
          );
        })}
        <MultiSelect
          size="sm"
          aria-label="Add people"
          searchable
          data={empOptions.filter((o) => !people.some((p) => p.employeeId === o.value))}
          value={[]}
          onChange={onAdd}
          placeholder={people.length ? 'Add someone' : 'Search by name or code'}
          maxDropdownHeight={260}
          nothingFoundMessage="No one found"
          comboboxProps={{ withinPortal: true }}
        />
        {!people.length ? (
          <Text size="xs" c="dimmed">
            Add the people who sign it. Anyone who only needs to see it can get a copy.
          </Text>
        ) : null}
      </Stack>

      {signers > 1 ? (
        <Stack gap={4}>
          <Text size="sm" fw={600}>
            Signing order
          </Text>
          <SegmentedControl
            size="xs"
            fullWidth
            value={sequential ? 'order' : 'once'}
            onChange={(v) => setSequential(v === 'order')}
            data={[
              { value: 'order', label: 'In order' },
              { value: 'once', label: 'All at once' },
            ]}
            aria-label="Signing order"
          />
          <Text size="xs" c="dimmed">
            {sequential ? 'Each signer is asked once the one before has signed.' : 'Every signer is asked at the same time.'}
            {copies ? ' People who get a copy are told when it is sent.' : ''}
          </Text>
        </Stack>
      ) : null}

      {me ? (
        <div className="hj-pp-row" data-active={meIndex === active || undefined} style={{ '--c': me.color }}>
          <UnstyledButton className="hj-pp-pick" onClick={() => onSelect(meIndex)} aria-pressed={meIndex === active}>
            <span className="hj-pp-badge" data-dot />
            <span style={{ minWidth: 0 }}>
              <Text size="sm" fw={500} truncate>
                Your own fields
              </Text>
              <Text size="xs" c="dimmed" truncate>
                {me.placements.length ? `${me.placements.length} filled in before sending` : 'Text, dates or a stamp you fill in now'}
              </Text>
            </span>
          </UnstyledButton>
          {meIndex !== active ? (
            <Anchor component="button" type="button" size="xs" onClick={() => onSelect(meIndex)} pr={6}>
              Add
            </Anchor>
          ) : null}
        </div>
      ) : null}
    </Stack>
  );
}
