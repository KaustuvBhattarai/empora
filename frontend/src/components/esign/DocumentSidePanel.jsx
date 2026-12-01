import {
  ActionIcon,
  Anchor,
  Button,
  ColorInput,
  FileButton,
  Group,
  Image,
  NumberInput,
  SegmentedControl,
  Select,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { IconPlus, IconUpload, IconX } from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';
import { EmployeePicker } from '../EmployeePicker';
import { fieldType, INPUT_TYPES, inputKey, isDateType, shortLabel, switchDateType } from './compose';
import { pngDataUrl, readDataUrl } from './images';


/** A field's label: short, cut to fit with the full one as its tooltip, a dot when it is required, and ✕ to remove. */
/** AD or BS for a date blank: only its type changes (the value stays an AD date). */
export function CalendarToggle({ type, onSwitch }) {
  return (
    <SegmentedControl
      size="xs"
      className="hj-cal-toggle"
      aria-label="Calendar"
      value={type === 'bs_date' ? 'bs' : 'ad'}
      onChange={(v) => (v === 'bs') !== (type === 'bs_date') && onSwitch()}
      data={[
        { value: 'ad', label: 'AD' },
        { value: 'bs', label: 'BS' },
      ]}
    />
  );
}

function FieldLabel({ text, full, required, onRemove, extra }) {
  return (
    <span className="hj-fi-label">
      {required ? <span className="hj-fi-dot" aria-hidden="true" /> : null}
      <span className="hj-fi-text" title={full}>
        {text}
      </span>
      {required ? <span className="hj-sr">(required)</span> : null}
      {extra}
      {onRemove ? (
        <Tooltip label="Remove this blank" openDelay={300}>
          <ActionIcon size={16} variant="subtle" color="gray" aria-label={`Remove ${full}`} onClick={onRemove} className="hj-fi-remove">
            <IconX size={11} />
          </ActionIcon>
        </Tooltip>
      ) : null}
    </span>
  );
}

/** One value field by its type: a date picker, a number, a growing text box (both columns) or a line of text. */
export function ValueField({ type, label, value, onChange, missing, ...rest }) {
  const common = { label, size: 'xs', error: missing ? true : undefined, ...rest };
  if (isDateType(type))
    return <DateField {...common} calendar={type === 'bs_date' ? 'bs' : 'ad'} value={value || null} onChange={(v) => onChange(v ?? '')} />;
  if (type === 'long_text')
    return <Textarea {...common} autosize minRows={2} maxRows={6} maxLength={2000} value={value ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />;
  if (type === 'number')
    return <NumberInput {...common} value={value ?? ''} onChange={(v) => onChange(v === '' ? '' : String(v))} thousandSeparator="," hideControls />;
  return <TextInput {...common} maxLength={type === 'detail' ? 2000 : 400} value={value ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />;
}

/**
 * "Fill in": who the document is for (fills in the employee's details; not for an outside party), the document's
 * blanks, and the details the records have no value for (`missing`: [{key, label, valueKey}] from the preview), in a
 * compact two-column grid. `update(fn)` changes the document; `onInsert(key)` puts a new blank's chip in the text;
 * `adding`/`setAdding`: the "Add blank" row is open (the toolbar's Insert menu opens it too).
 */
export function FillInPanel({ doc, update, types = {}, missing, onInsert, adding, setAdding }) {
  const [newLabel, setNewLabel] = useState('');
  const [newType, setNewType] = useState('short_text');
  const addInput = useRef(null);
  useEffect(() => {
    if (adding) addInput.current?.focus();
  }, [adding]);
  const setValue = (k, v) => update((d) => ({ ...d, values: { ...d.values, [k]: v } }));
  const inputs = doc.inputs ?? [];
  const own = new Set(inputs.map((i) => i.key));
  const blankMissing = new Set(missing.filter((m) => own.has(m.valueKey)).map((m) => m.valueKey));
  const others = missing.filter((m) => !own.has(m.valueKey));

  const addBlank = () => {
    const label = newLabel.trim();
    if (!label) return;
    const key = inputKey(label, inputs.map((i) => i.key));
    update((d) => ({ ...d, inputs: [...(d.inputs ?? []), { key, label, type: newType, required: true, custom: true }] }));
    setNewLabel('');
    setAdding(false);
    onInsert?.(`input.${key}`);
  };
  const removeBlank = (key) =>
    update((d) => {
      const values = { ...d.values };
      delete values[key];
      return { ...d, inputs: d.inputs.filter((i) => i.key !== key), values };
    });

  return (
    <div className="hj-fi">
      {doc.recipient !== 'external' ? (
        <EmployeePicker
          size="xs"
          label="Recipient"
          description="Fills in their details and adds them as a signer."
          value={doc.employeeId ?? null}
          onChange={(id, e) =>
            update((d) => ({ ...d, employeeId: id ?? null, employeeName: e?.name_en ?? null, employeeCode: e?.emp_code ?? null }))
          }
          comboboxProps={{ withinPortal: true }}
        />
      ) : null}

      <div className="hj-fi-head">
        <Text size="xs" fw={600} c="dimmed">
          This document's blanks
        </Text>
      </div>
      {inputs.length ? (
        <div className="hj-fi-grid">
          {inputs.map((i) => {
            const req = i.required !== false;
            return (
              <div key={i.key} className="hj-fi-cell" data-wide={i.type === 'long_text' ? true : undefined}>
                <ValueField
                  type={i.type}
                  label={
                    <FieldLabel
                      text={shortLabel(`input.${i.key}`, i.label)}
                      full={i.label}
                      required={req}
                      onRemove={i.custom ? () => removeBlank(i.key) : null}
                      extra={isDateType(i.type) ? <CalendarToggle type={i.type} onSwitch={() => update((d) => switchDateType(d, i.key))} /> : null}
                    />
                  }
                  value={doc.values?.[i.key] ?? i.default ?? ''}
                  onChange={(v) => setValue(i.key, v)}
                  missing={blankMissing.has(i.key) && !(doc.values?.[i.key] ?? '').toString().trim()}
                />
              </div>
            );
          })}
        </div>
      ) : (
        <Text size="xs" c="dimmed">
          No blanks yet. Add one for anything you fill in for this document only, such as a salary.
        </Text>
      )}

      {adding ? (
        <Group gap={6} align="flex-end" wrap="nowrap" className="hj-fi-add">
          <TextInput
            ref={addInput}
            size="xs"
            label="New blank"
            placeholder="e.g. Monthly salary"
            value={newLabel}
            maxLength={80}
            onChange={(e) => setNewLabel(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') addBlank();
              if (e.key === 'Escape') setAdding(false);
            }}
            style={{ flex: 1, minWidth: 0 }}
          />
          <Select size="xs" w={110} aria-label="Type of blank" data={INPUT_TYPES} value={newType} onChange={(v) => v && setNewType(v)} allowDeselect={false} />
          <Button size="xs" onClick={addBlank} disabled={!newLabel.trim()}>
            Add
          </Button>
          <ActionIcon size="md" variant="subtle" color="gray" aria-label="Cancel new blank" onClick={() => setAdding(false)}>
            <IconX size={14} />
          </ActionIcon>
        </Group>
      ) : (
        <Anchor component="button" type="button" size="xs" onClick={() => setAdding(true)} className="hj-fi-addlink">
          <IconPlus size={12} /> Add blank
        </Anchor>
      )}

      {others.length ? (
        <>
          <div className="hj-fi-head">
            <Text size="xs" fw={600} c="dimmed">
              From the records
            </Text>
            <Text size="xs" c="dimmed">
              Not in Empora: what you type is used in this document only.
            </Text>
          </div>
          <div className="hj-fi-grid">
            {others.map((m) => (
              <div key={m.key} className="hj-fi-cell">
                <ValueField
                  type={fieldType(m.key, { types })}
                  label={<FieldLabel text={shortLabel(m.key, m.label)} full={m.label} required />}
                  value={doc.values?.[m.valueKey] ?? ''}
                  onChange={(v) => setValue(m.valueKey, v)}
                  missing={!(doc.values?.[m.valueKey] ?? '').toString().trim()}
                />
              </div>
            ))}
          </div>
        </>
      ) : null}
    </div>
  );
}

/** "Letterhead": shown or not, the logo, the company's name, up to four lines and the accent colour. */
export function LetterheadPanel({ doc, update }) {
  const lh = doc.letterhead ?? {};
  const setLh = (patch) => update((d) => ({ ...d, letterhead: { ...d.letterhead, ...patch } }));
  const logo = async (file) => {
    if (!file) return;
    const png = await pngDataUrl(await readDataUrl(file).catch(() => null), 600);
    if (png) setLh({ logo: png });
    else toast.err(new Error('That picture could not be used as a logo. Try a PNG or JPEG.'), 'Logo not changed');
  };
  const lines = [0, 1, 2, 3].map((i) => lh.lines?.[i] ?? '');
  const on = lh.show !== false;

  return (
    <div className="hj-fi">
      <Switch size="sm" label="Show the letterhead" checked={on} onChange={(e) => setLh({ show: e.currentTarget.checked })} />
      <fieldset className="hj-fi-set" disabled={!on}>
        <Group gap="sm" wrap="nowrap" align="center">
          <div className="hj-ws-logo">
            {lh.logo ? (
              <Image src={lh.logo} alt="Logo" h={36} w="auto" fit="contain" />
            ) : (
              <Text size="xs" c="dimmed">
                No logo
              </Text>
            )}
          </div>
          <FileButton onChange={logo} accept="image/png,image/jpeg,image/svg+xml,image/webp,image/gif">
            {(props) => (
              <Button {...props} size="compact-xs" variant="default" leftSection={<IconUpload size={12} />}>
                {lh.logo ? 'Replace' : 'Upload logo'}
              </Button>
            )}
          </FileButton>
          {lh.logo ? (
            <Button size="compact-xs" variant="subtle" color="red" onClick={() => setLh({ logo: '' })}>
              Remove
            </Button>
          ) : null}
        </Group>
        <TextInput size="xs" label="Company name" maxLength={160} value={lh.name ?? ''} onChange={(e) => setLh({ name: e.currentTarget.value })} />
        <div className="hj-fi-lines">
          <Text size="xs" fw={500}>
            Lines under the name
          </Text>
          {lines.map((l, i) => (
            <TextInput
              key={i}
              size="xs"
              aria-label={`Letterhead line ${i + 1}`}
              placeholder={i === 0 ? 'Address' : i === 1 ? 'Phone, email' : 'Another line'}
              maxLength={160}
              value={l}
              onChange={(e) => {
                const next = [...lines];
                next[i] = e.currentTarget.value;
                setLh({ lines: next });
              }}
            />
          ))}
        </div>
        <ColorInput size="xs" label="Accent colour" format="hex" value={lh.accent ?? ''} onChange={(v) => setLh({ accent: v })} withEyeDropper={false} />
      </fieldset>
    </div>
  );
}
