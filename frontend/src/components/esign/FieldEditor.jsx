import {
  ActionIcon,
  Button,
  FileButton,
  Group,
  Kbd,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { IconCopy, IconFiles, IconPhoto, IconTrash, IconX } from '@tabler/icons-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';
import { EditableBox, FIELD_DRAG_TYPE, PdfPages } from './PdfPages';
import { dateCalendar, dateLabel, FIELD_GROUPS, FIELD_TYPES, fieldName, kindOf, newBox, parseDateLabel, TYPES_FOR } from './fields';

/** Boxes per person on one document (the server allows the same). */
export const MAX_FIELDS = 200;

const typing = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

/**
 * The people and fields step of sending: on the left, `panel` (the people, from the wizard), then the field types for
 * the chosen person, or the chosen field's settings; on the right, the document.
 * roles: [{key, name, color, role?: 'sign' | 'view', me?, placements}]; onChangeRole(index, fn) updates one role's
 * placements. A person who gets a copy ('view') has no fields. `ghosts`: [{box, label}] places in the document nobody
 * is chosen for yet, drawn dashed and grey.
 *
 * Drag a field type onto the page, or click a type and click the page. Click a field to change it on the left; drag to
 * move, pull the corner to resize. Keys (never while typing): Delete removes, arrows nudge (Shift: more), Ctrl/⌘ D
 * duplicates, Ctrl/⌘ C and V copy and paste, Esc lets go.
 */
export function FieldEditor({ url, roles, active, setActive, onChangeRole, panel = null, ghosts = [] }) {
  // The field type a click on the page places.
  const [armed, setArmed] = useState('signature');
  const [selected, setSelected] = useState(null); // [roleIndex, boxIndex]
  const [pages, setPages] = useState(0);
  const clip = useRef(null);
  const role = roles[active];
  const copy = role?.role === 'view';
  const sel = selected ? roles[selected[0]]?.placements[selected[1]] ?? null : null;
  const allowed = copy ? [] : TYPES_FOR[role?.me ? 'me' : 'person'];
  // A type the chosen person cannot have (e.g. a signature for "Me") falls back to their first one.
  useEffect(() => {
    if (role && allowed.length && !allowed.includes(armed)) setArmed(allowed[0]);
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps
  // Someone added or removed: indexes moved, so let go of the field.
  useEffect(() => setSelected(null), [roles.length]);

  const add = useCallback(
    (ri, box) => {
      const r = roles[ri];
      if (!r || r.role === 'view') return;
      if (r.placements.length >= MAX_FIELDS) return;
      onChangeRole(ri, (s) => ({ ...s, placements: [...s.placements, box] }));
      setSelected([ri, r.placements.length]);
    },
    [roles, onChangeRole],
  );

  const place = (page, fx, fy, kind = armed) => {
    if (!role || copy || !FIELD_TYPES[kind] || !allowed.includes(kind)) return;
    const box = newBox(kind, page, fx, fy);
    if (role.me) box.value = kind === 'checkbox' ? 'true' : '';
    add(active, box);
  };

  const change = useCallback(
    (ri, bi, box) => onChangeRole(ri, (s) => ({ ...s, placements: s.placements.map((b, j) => (j === bi ? box : b)) })),
    [onChangeRole],
  );
  const remove = useCallback(
    (ri, bi) => {
      onChangeRole(ri, (s) => ({ ...s, placements: s.placements.filter((_, j) => j !== bi) }));
      setSelected(null);
    },
    [onChangeRole],
  );
  const duplicate = useCallback(
    (ri, bi) => {
      const b = roles[ri].placements[bi];
      add(ri, { ...b, x: Math.min(b.x + 0.02, 1 - b.w), y: Math.min(b.y + 0.02, 1 - b.h) });
    },
    [roles, add],
  );
  const everyPage = (ri, bi) => {
    const b = roles[ri].placements[bi];
    const have = new Set(
      roles[ri].placements.filter((p) => kindOf(p) === kindOf(b) && Math.abs(p.x - b.x) < 0.01 && Math.abs(p.y - b.y) < 0.01).map((p) => p.page),
    );
    const extra = [];
    for (let p = 0; p < pages; p++) if (!have.has(p)) extra.push({ ...b, page: p });
    const room = MAX_FIELDS - roles[ri].placements.length;
    onChangeRole(ri, (s) => ({ ...s, placements: [...s.placements, ...extra.slice(0, room)] }));
  };
  const moveTo = (ri, bi, to) => {
    const src = roles[ri].placements[bi];
    if (roles[to].role === 'view') return;
    const toMe = !!roles[to].me;
    if (!TYPES_FOR[toMe ? 'me' : 'person'].includes(kindOf(src)))
      return toast.err(new Error(toMe ? 'You can fill text, dates, names, ticks and pictures yourself, not signatures.' : 'Only you can add a picture.'));
    const { value, ...rest } = src;
    const b = toMe ? { ...rest, value: value ?? '' } : rest;
    remove(ri, bi);
    onChangeRole(to, (s) => ({ ...s, placements: [...s.placements, b] }));
    setActive(to);
    setSelected([to, roles[to].placements.length]);
  };

  // Keyboard, only when nobody is typing and no other dialog is open on top.
  useEffect(() => {
    const onKey = (e) => {
      if (typing(document.activeElement)) return;
      if (document.querySelectorAll('[role="dialog"]').length > 1) return;
      const mod = e.metaKey || e.ctrlKey;
      if (e.key === 'Escape') {
        setSelected(null);
        return;
      }
      if (mod && e.key.toLowerCase() === 'v' && clip.current) {
        e.preventDefault();
        const b = clip.current;
        add(active, { ...b, x: Math.min(b.x + 0.02, 1 - b.w), y: Math.min(b.y + 0.02, 1 - b.h) });
        return;
      }
      if (!selected || !sel) return;
      const [ri, bi] = selected;
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        remove(ri, bi);
      } else if (mod && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        duplicate(ri, bi);
      } else if (mod && e.key.toLowerCase() === 'c') {
        clip.current = { ...sel };
      } else if (e.key.startsWith('Arrow')) {
        e.preventDefault();
        const step = e.shiftKey ? 0.01 : 0.002;
        const dx = e.key === 'ArrowLeft' ? -step : e.key === 'ArrowRight' ? step : 0;
        const dy = e.key === 'ArrowUp' ? -step : e.key === 'ArrowDown' ? step : 0;
        change(ri, bi, { ...sel, x: Math.min(Math.max(sel.x + dx, 0), 1 - sel.w), y: Math.min(Math.max(sel.y + dy, 0), 1 - sel.h) });
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selected, sel, active, add, remove, duplicate, change]);

  return (
    <div className="hj-fe">
      {/* Left: the people, then the field types for the chosen one (or the chosen field's settings). */}
      <ScrollArea className="hj-fe-side" type="auto">
        <Stack gap="md" p="sm">
          {panel ?? (
            <Stack gap={6}>
              {roles.map((r, i) => (
                <UnstyledButton
                  key={r.key}
                  onClick={() => {
                    setActive(i);
                    setSelected(null);
                  }}
                  className="hj-fe-role"
                  data-active={i === active || undefined}
                  style={{ '--c': r.color }}
                  aria-pressed={i === active}
                >
                  <span className="hj-fe-dot" />
                  <Text size="sm" fw={600} truncate style={{ flex: 1 }}>
                    {r.name}
                  </Text>
                </UnstyledButton>
              ))}
            </Stack>
          )}
          <div className="hj-fe-rule" />
          {sel ? (
            <FieldSettings
              box={sel}
              roles={roles}
              roleIndex={selected[0]}
              onChange={(nb) => change(selected[0], selected[1], nb)}
              onMove={(to) => moveTo(selected[0], selected[1], to)}
              onDuplicate={() => duplicate(selected[0], selected[1])}
              onEveryPage={() => everyPage(selected[0], selected[1])}
              onRemove={() => remove(selected[0], selected[1])}
              onClose={() => setSelected(null)}
              pages={pages}
            />
          ) : !role ? (
            <Text size="sm" c="dimmed">
              Add a person to place their fields.
            </Text>
          ) : copy ? (
            <div className="hj-fe-note">
              <Text size="sm" fw={600}>
                {role.name} gets a copy
              </Text>
              <Text size="xs" c="dimmed">
                People who get a copy fill in nothing. Choose Signs next to their name to give them fields.
              </Text>
            </div>
          ) : (
            <>
              <Group gap={8} wrap="nowrap">
                <span className="hj-fe-dot" style={{ '--c': role.color }} />
                <Text size="sm" fw={600} truncate>
                  {role.me ? 'Fields you fill in now' : `Fields for ${role.name}`}
                </Text>
              </Group>
              {FIELD_GROUPS.map((g) => {
                const types = Object.entries(FIELD_TYPES).filter(([k, f]) => f.group === g.key && allowed.includes(k));
                if (!types.length) return null;
                return (
                  <div key={g.key}>
                    <Text size="xs" fw={600} c="dimmed" mb={6}>
                      {g.label}
                    </Text>
                    <SimpleGrid cols={2} spacing={6}>
                      {types.map(([k, f]) => (
                        <PaletteItem
                          key={k}
                          id={k}
                          icon={f.icon}
                          label={f.label}
                          hint={f.hint}
                          color={role.color}
                          active={armed === k}
                          onArm={() => setArmed(k)}
                        />
                      ))}
                    </SimpleGrid>
                  </div>
                );
              })}
              <Text size="xs" c="dimmed">
                Click the page to place {FIELD_TYPES[armed]?.label.toLowerCase()}, or drag a field onto it.
                {armed === 'date' ? ' Click it after to choose AD or BS.' : ''}
              </Text>
            </>
          )}
          <Stack gap={4}>
            {[
              ['Del', 'remove'],
              ['Arrows', 'nudge (Shift: more)'],
              ['Ctrl D', 'duplicate'],
              ['Ctrl C / V', 'copy and paste'],
            ].map(([k, v]) => (
              <Group key={k} gap={6} wrap="nowrap">
                <Kbd size="xs">{k}</Kbd>
                <Text size="xs" c="dimmed">
                  {v}
                </Text>
              </Group>
            ))}
          </Stack>
        </Stack>
      </ScrollArea>

      {/* Right: the document. */}
      <ScrollArea className="hj-fe-doc" type="auto">
        <div style={{ padding: 12 }}>
          <PdfPages
            url={url}
            onLoaded={setPages}
            onPageClick={(page, fx, fy) => {
              if (selected) setSelected(null);
              else place(page, fx, fy);
            }}
            onPageDrop={(page, fx, fy, kind) => place(page, fx, fy, kind)}
            overlay={(page) => [
              ...ghosts.map((g, gi) => (g.box.page === page ? <GhostBox key={`g-${gi}`} box={g.box} label={g.label} /> : null)),
              ...roles.flatMap((r, ri) =>
                r.placements.map((b, bi) =>
                  b.page === page ? (
                    <EditableBox
                      key={`${ri}-${bi}`}
                      id={`edit-field-${ri}-${bi}`}
                      box={b}
                      color={r.color}
                      icon={FIELD_TYPES[kindOf(b)]?.icon}
                      label={
                        r.me
                          ? b.value && kindOf(b) !== 'image' && kindOf(b) !== 'checkbox'
                            ? b.value
                            : `${fieldName(b)} (you)`
                          : `${fieldName(b)} for ${r.name}`
                      }
                      selected={selected?.[0] === ri && selected?.[1] === bi}
                      onSelect={() => {
                        setActive(ri);
                        setSelected([ri, bi]);
                      }}
                      onChange={(nb) => change(ri, bi, nb)}
                      onRemove={() => remove(ri, bi)}
                    />
                  ) : null,
                ),
              ),
            ]}
          />
        </div>
      </ScrollArea>
    </div>
  );
}

/** A place in the document nobody is chosen for yet: dashed and grey, not movable. */
function GhostBox({ box, label }) {
  return (
    <div
      className="hj-fe-ghost"
      title={label}
      style={{
        position: 'absolute',
        left: `${box.x * 100}%`,
        top: `${box.y * 100}%`,
        width: `${box.w * 100}%`,
        height: `${box.h * 100}%`,
      }}
    >
      <span>{label}</span>
    </div>
  );
}

/** One field type in the palette: drag it onto the page, or click it and then click the page. */
function PaletteItem({ id, icon: Icon, label, hint, color, active, onArm }) {
  return (
    <Tooltip label={`${hint}. Drag onto the page, or pick and click.`} openDelay={500}>
      <UnstyledButton
        draggable
        onDragStart={(e) => {
          e.dataTransfer.setData(FIELD_DRAG_TYPE, id);
          e.dataTransfer.effectAllowed = 'copy';
          onArm();
        }}
        onClick={onArm}
        className="hj-fe-type"
        data-active={active || undefined}
        style={{ '--c': color ?? 'var(--hj-hydro)', width: '100%' }}
        aria-pressed={active}
      >
        <Icon size={16} stroke={1.7} style={{ flex: 'none' }} />
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
      </UnstyledButton>
    </Tooltip>
  );
}

function FieldSettings({ box, roles, roleIndex, onChange, onMove, onDuplicate, onEveryPage, onRemove, onClose, pages }) {
  const kind = kindOf(box);
  const t = FIELD_TYPES[kind];

  return (
    <Stack gap="sm">
      <Group justify="space-between" wrap="nowrap">
        <Text fw={700}>{t.label}</Text>
        <ActionIcon variant="subtle" color="gray" onClick={onClose} aria-label="Close field settings">
          <IconX size={16} />
        </ActionIcon>
      </Group>
      <Text size="xs" c="dimmed">
        {t.hint}.
      </Text>
      <Select
        label="Who fills it"
        allowDeselect={false}
        value={String(roleIndex)}
        data={roles.map((r, i) => ({ r, i })).filter(({ r }) => r.role !== 'view').map(({ r, i }) => ({ value: String(i), label: r.name }))}
        onChange={(v) => v !== null && Number(v) !== roleIndex && onMove(Number(v))}
        leftSection={<span className="hj-fe-dot" style={{ '--c': roles[roleIndex]?.color }} />}
        renderOption={({ option }) => (
          <Group gap={8} wrap="nowrap">
            <span className="hj-fe-dot" style={{ '--c': roles[Number(option.value)]?.color }} />
            <span>{option.label}</span>
          </Group>
        )}
        comboboxProps={{ withinPortal: true }}
      />
      {kind === 'date' ? <CalendarChoice box={box} onChange={onChange} /> : null}
      {box.value !== undefined ? <MyValue box={box} onChange={onChange} /> : null}
      {t.labelled && box.value === undefined ? (
        <>
          <TextInput
            label="Field label"
            description={kind === 'checkbox' ? 'What they tick, e.g. "I have read the policy"' : 'What they see, e.g. "Employee ID"'}
            value={box.label ?? ''}
            onChange={(e) => onChange({ ...box, label: e.currentTarget.value })}
            maxLength={60}
            data-autofocus
          />
          <Switch
            label="Required"
            checked={box.required !== false}
            onChange={(e) => onChange({ ...box, required: e.currentTarget.checked })}
          />
        </>
      ) : null}
      {t.choices ? (
        <Textarea
          label="Choices"
          description="One per line, at least two."
          autosize
          minRows={3}
          value={(box.options ?? []).join('\n')}
          onChange={(e) => onChange({ ...box, options: e.currentTarget.value.split('\n') })}
        />
      ) : null}
      <Stack gap={6}>
        <Button variant="default" size="xs" leftSection={<IconCopy size={14} />} onClick={onDuplicate}>
          Duplicate
        </Button>
        {pages > 1 ? (
          <Button variant="default" size="xs" leftSection={<IconFiles size={14} />} onClick={onEveryPage}>
            Copy to every page
          </Button>
        ) : null}
        <Button variant="subtle" color="red" size="xs" leftSection={<IconTrash size={14} />} onClick={onRemove}>
          Remove field
        </Button>
      </Stack>
    </Stack>
  );
}

/**
 * A date field's calendar, AD (the default) or BS: the signer gets today's date in it and picks another day in it. A
 * date HR already filled in is turned into the other calendar with it.
 */
function CalendarChoice({ box, onChange }) {
  const cal = dateCalendar(box);
  const today = todayNpt();
  return (
    <div>
      <Text size="sm" fw={500} mb={4}>
        Calendar
      </Text>
      <SegmentedControl
        fullWidth
        size="xs"
        value={cal}
        data={[
          { value: 'ad', label: 'AD' },
          { value: 'bs', label: 'BS' },
        ]}
        onChange={(v) => {
          if (v === cal) return;
          const iso = box.value ? parseDateLabel(box.value, cal) : null;
          onChange({ ...box, calendar: v, ...(iso ? { value: dateLabel(iso, v) } : {}) });
        }}
        aria-label="Calendar"
      />
      <Text size="xs" c="dimmed" mt={4}>
        {cal === 'bs' ? 'Bikram Sambat' : 'Gregorian'}, e.g. {dateLabel(today, cal)}.
      </Text>
    </div>
  );
}

/** What HR fills in now for their own ("Me") field: text, a date, a tick, or a picture (PNG or JPEG, up to 300 KB). */
function MyValue({ box, onChange }) {
  const kind = kindOf(box);
  if (kind === 'checkbox')
    return <Switch label="Ticked" checked={box.value === 'true'} onChange={(e) => onChange({ ...box, value: e.currentTarget.checked ? 'true' : '' })} />;
  if (kind === 'image')
    return (
      <Stack gap={6}>
        {box.value ? <img src={box.value} alt="Your picture" style={{ maxWidth: '100%', maxHeight: 90, objectFit: 'contain' }} /> : null}
        <FileButton
          accept="image/png,image/jpeg"
          onChange={(file) => {
            if (!file) return;
            if (file.size > 300 * 1024) return toast.err(new Error('Use a picture under 300 KB.'));
            const r = new FileReader();
            r.onload = () => onChange({ ...box, value: String(r.result) });
            r.readAsDataURL(file);
          }}
        >
          {(props) => (
            <Button {...props} size="xs" variant="light" leftSection={<IconPhoto size={14} />}>
              {box.value ? 'Change picture' : 'Add picture'}
            </Button>
          )}
        </FileButton>
      </Stack>
    );
  if (kind === 'date') {
    const cal = dateCalendar(box);
    return (
      <DateField
        label="Your date"
        description={
          box.value && !parseDateLabel(box.value, cal) ? `Now: ${box.value}. Printed into the document when it is sent.` : 'Printed into the document when it is sent.'
        }
        calendar={cal}
        value={parseDateLabel(box.value, cal)}
        onChange={(iso) => onChange({ ...box, value: iso ? dateLabel(iso, cal) : '' })}
      />
    );
  }
  return (
    <TextInput
      label="Your text"
      description="Printed into the document when it is sent."
      value={box.value ?? ''}
      maxLength={200}
      placeholder={kind === 'name' ? 'e.g. Suman Thapa' : ''}
      onChange={(e) => onChange({ ...box, value: e.currentTarget.value })}
      data-autofocus
    />
  );
}
