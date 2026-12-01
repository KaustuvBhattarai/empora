import { Button, Popover, ScrollArea, SegmentedControl, Text, TextInput, UnstyledButton } from '@mantine/core';
import {
  IconAlignLeft,
  IconCalendar,
  IconCalendarCheck,
  IconChevronDown,
  IconCursorText,
  IconHash,
  IconLetterCase,
  IconPhoto,
  IconPhotoStar,
  IconSearch,
  IconSignature,
  IconUser,
} from '@tabler/icons-react';
import { useState } from 'react';

const keep = (e) => e.preventDefault();
/** What a palette item carries when dragged onto the page. */
export const FIELD_MIME = 'application/x-empora-field';

/** New blanks by type (Date asks AD or BS). */
const BLANKS = [
  { type: 'short_text', label: 'Text', icon: IconCursorText },
  { type: 'long_text', label: 'Long text', icon: IconAlignLeft },
  { type: 'number', label: 'Number', icon: IconHash },
  { type: 'date', label: 'Date', icon: IconCalendar },
];
const SIGNING = [
  {
    who: 'Recipient',
    items: [
      { key: 'sign.recipient', label: 'Signature', icon: IconSignature },
      { key: 'initials.recipient', label: 'Initials', icon: IconLetterCase },
      { key: 'name.recipient', label: 'Name', icon: IconUser },
      { key: 'date.recipient', label: 'Date signed', icon: IconCalendarCheck },
    ],
  },
  {
    who: 'Company',
    items: [
      { key: 'sign.company', label: 'Signature', icon: IconSignature },
      { key: 'name.company', label: 'Name', icon: IconUser },
      { key: 'date.company', label: 'Date signed', icon: IconCalendarCheck },
    ],
  },
];

function Tile({ icon: Icon, label, onPick, drag, title }) {
  return (
    <UnstyledButton
      className="hj-fp-tile"
      onMouseDown={keep}
      onClick={onPick}
      draggable={!!drag}
      onDragStart={drag ? (e) => e.dataTransfer.setData(FIELD_MIME, JSON.stringify(drag)) : undefined}
      title={title ?? label}
    >
      <Icon size={16} stroke={1.6} />
      <span>{label}</span>
    </UnstyledButton>
  );
}

/**
 * "Add field": fields by type, so HR never needs to know a placeholder. A new blank (Text, Long text, Number, Date in
 * AD or BS) asks for its label and goes in at the cursor; places to sign for the recipient and the company; the
 * company logo or a picture; and below, every detail Empora fills in, searchable. Items can also be dragged onto the
 * page. `onField(drag)`: {token} or {type, label} (a new blank); `onPicture()` asks for a picture.
 * `details`: [{group, label, items: [{key, label}]}].
 */
export function FieldPalette({ details, onField, onPicture }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  // A new blank being named: {type, label, calendar}.
  const [draft, setDraft] = useState(null);
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const sections = details
    .map((g) => ({ ...g, items: g.items.filter((i) => words.every((w) => `${i.label} ${g.label}`.toLowerCase().includes(w))) }))
    .filter((g) => g.items.length);
  const done = (drag) => {
    setOpen(false);
    setDraft(null);
    setQ('');
    onField(drag);
  };
  const add = () => {
    if (!draft?.label.trim()) return;
    const type = draft.type === 'date' && draft.calendar === 'bs' ? 'bs_date' : draft.type;
    done({ type, label: draft.label.trim() });
  };

  return (
    <Popover
      opened={open}
      onChange={(o) => {
        setOpen(o);
        if (!o) setDraft(null);
      }}
      position="bottom-end"
      shadow="md"
      width={320}
      withinPortal
      trapFocus
    >
      <Popover.Target>
        <Button
          size="compact-sm"
          variant="light"
          rightSection={<IconChevronDown size={14} />}
          onMouseDown={keep}
          onClick={() => setOpen((o) => !o)}
          aria-haspopup="dialog"
          aria-expanded={open}
        >
          Add field
        </Button>
      </Popover.Target>
      <Popover.Dropdown p={8}>
        {draft ? (
          <div className="hj-fp-draft">
            <Text size="sm" fw={600}>
              New {BLANKS.find((b) => b.type === draft.type)?.label.toLowerCase()} field
            </Text>
            <TextInput
              size="xs"
              label="Label"
              placeholder="e.g. Start date"
              value={draft.label}
              maxLength={80}
              onChange={(e) => setDraft({ ...draft, label: e.currentTarget.value })}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  add();
                }
              }}
              data-autofocus
            />
            {draft.type === 'date' ? (
              <SegmentedControl
                size="xs"
                fullWidth
                aria-label="Calendar"
                value={draft.calendar}
                onChange={(calendar) => setDraft({ ...draft, calendar })}
                data={[
                  { value: 'ad', label: 'AD (Gregorian)' },
                  { value: 'bs', label: 'BS (Bikram Sambat)' },
                ]}
              />
            ) : null}
            <div className="hj-fp-actions">
              <Button size="compact-sm" variant="subtle" color="gray" onClick={() => setDraft(null)}>
                Back
              </Button>
              <Button size="compact-sm" onClick={add} disabled={!draft.label.trim()}>
                Add at cursor
              </Button>
            </div>
          </div>
        ) : (
          <ScrollArea.Autosize mah={460} type="auto" offsetScrollbars>
            <Text className="hj-fp-head">Fields you fill in</Text>
            <div className="hj-fp-grid">
              {BLANKS.map((b) => (
                <Tile
                  key={b.type}
                  icon={b.icon}
                  label={b.label}
                  onPick={() => setDraft({ type: b.type, label: '', calendar: 'ad' })}
                  drag={{ type: b.type, label: b.label }}
                />
              ))}
            </div>
            {SIGNING.map((g) => (
              <div key={g.who}>
                <Text className="hj-fp-head">{g.who} signs</Text>
                <div className="hj-fp-grid">
                  {g.items.map((i) => (
                    <Tile key={i.key} icon={i.icon} label={i.label} onPick={() => done({ token: i.key })} drag={{ token: i.key }} title={`${g.who}: ${i.label}`} />
                  ))}
                </div>
              </div>
            ))}
            <Text className="hj-fp-head">Pictures</Text>
            <div className="hj-fp-grid">
              <Tile icon={IconPhotoStar} label="Company logo" onPick={() => done({ token: 'company.logo' })} drag={{ token: 'company.logo' }} />
              <Tile
                icon={IconPhoto}
                label="Image"
                onPick={() => {
                  setOpen(false);
                  onPicture();
                }}
              />
            </div>
            <Text className="hj-fp-head">Details from Empora</Text>
            <TextInput
              size="xs"
              placeholder="Search details"
              aria-label="Search details"
              leftSection={<IconSearch size={14} />}
              value={q}
              onChange={(e) => setQ(e.currentTarget.value)}
              mb={4}
            />
            {sections.map((s) => (
              <div key={s.group} role="group" aria-label={s.label}>
                <Text size="xs" c="dimmed" px={6} pt={6} pb={2}>
                  {s.label}
                </Text>
                {s.items.map((i) => (
                  <UnstyledButton
                    key={i.key}
                    className="hj-ins-item"
                    onMouseDown={keep}
                    onClick={() => done({ token: i.key })}
                    draggable
                    onDragStart={(e) => e.dataTransfer.setData(FIELD_MIME, JSON.stringify({ token: i.key }))}
                    title={i.label}
                  >
                    <span>{i.label}</span>
                  </UnstyledButton>
                ))}
              </div>
            ))}
            {!sections.length ? (
              <Text size="xs" c="dimmed" p={6}>
                Nothing matches.
              </Text>
            ) : null}
          </ScrollArea.Autosize>
        )}
      </Popover.Dropdown>
    </Popover>
  );
}
