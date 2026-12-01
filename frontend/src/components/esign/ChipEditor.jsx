import { Button, FileButton, Group, Stack, Text, TextInput } from '@mantine/core';
import { IconPhoto, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { toast } from '../../lib/toast';
import { isDateType, isPlace, LOGO_KEY, pictureHtml, textHtml } from './compose';
import { pictureFromFile } from './images';
import { EmployeePicker } from '../EmployeePicker';
import { CalendarToggle, ValueField } from './DocumentSidePanel';

const STATE_TEXT = {
  filled: 'Filled in',
  missing: 'Needed before the document can be made',
  optional: 'Optional: may stay empty',
  auto: 'Filled in from Empora when the PDF is made',
  place: 'A place to sign',
};

/**
 * Beside a chip in the editor: its full label, a field to fill it in place (the same values as "Fill in", so both
 * stay in step and the preview follows), and "Remove from document". A place to sign can only be removed.
 * `info`: resolveChip's answer; `input`: the blank, for a blank; `value`/`onValue`: its value in `values`;
 * `onStep(dir)` goes to the next or previous detail to fill in; `employee` ({onPick(id, employee)}): an employee
 * detail with nobody chosen yet, so the first option is to choose the employee (which fills every such detail).
 */
export function ChipEditor({ chipKey, label, info, input, value, onValue, onRemove, onDone, onReplace, onStep, onSwitchCalendar, employee, type }) {
  const place = isPlace(chipKey);
  if (chipKey === LOGO_KEY) return <LogoChipEditor info={info} onRemove={onRemove} onDone={onDone} onReplace={onReplace} />;
  return (
    <div className="hj-ce">
      <Text size="sm" fw={600} lineClamp={2}>
        {label}
      </Text>
      <Text size="xs" c="dimmed" mb={6}>
        {STATE_TEXT[info?.state] ?? ''}
      </Text>
      {employee ? (
        <div className="hj-ce-emp">
          <EmployeePicker
            size="xs"
            label="Fill from an employee"
            description="Fills in every employee detail at once."
            value={null}
            onChange={(id, e) => id && employee.onPick(id, e)}
            comboboxProps={{ withinPortal: true }}
            data-autofocus
          />
        </div>
      ) : null}
      {input && isDateType(input.type) && onSwitchCalendar ? (
        <Group justify="space-between" gap={6} mb={4} wrap="nowrap">
          <Text size="xs" c="dimmed">
            Printed in
          </Text>
          <CalendarToggle type={input.type} onSwitch={onSwitchCalendar} />
        </Group>
      ) : null}
      {!place ? (
        <ValueField
          type={type ?? (input ? input.type : 'detail')}
          label={input ? 'Value' : 'Type a value for this document'}
          description={!input ? 'Leave empty to use the value in Empora.' : undefined}
          value={value}
          onChange={onValue}
          missing={info?.state === 'missing'}
          data-autofocus
          onKeyDown={(e) => {
            if (e.key === 'Enter' && e.currentTarget.tagName === 'INPUT') {
              e.preventDefault();
              onDone();
            }
          }}
        />
      ) : null}
      <Group justify="space-between" gap={6} mt="xs" wrap="wrap">
        <Button size="compact-xs" variant="subtle" color="red" leftSection={<IconTrash size={12} />} onClick={onRemove}>
          Remove from document
        </Button>
        <Group gap={4} wrap="nowrap">
          {onStep ? (
            <Button size="compact-xs" variant="subtle" color="gray" onClick={() => onStep(-1)}>
              Previous
            </Button>
          ) : null}
          {onStep ? (
            <Button size="compact-xs" variant={place ? 'default' : 'light'} onClick={() => onStep(1)}>
              Next
            </Button>
          ) : null}
          {!place ? (
            <Button size="compact-xs" onClick={onDone}>
              Done
            </Button>
          ) : null}
        </Group>
      </Group>
    </div>
  );
}

/**
 * The logo's chip: keep the company's logo there, or put a picture or typed text in its place, or remove it.
 * `onReplace(html)` puts the HTML where the chip was.
 */
function LogoChipEditor({ info, onRemove, onDone, onReplace }) {
  const [text, setText] = useState('');
  const upload = async (file) => {
    if (!file) return;
    try {
      const { src, width } = await pictureFromFile(file);
      const html = pictureHtml(src, Math.min(width, 200));
      if (html) onReplace(html);
      else toast.err(new Error('Use a PNG or JPEG picture.'), 'Picture not added');
    } catch (e) {
      toast.err(e, 'Picture not added');
    }
  };
  return (
    <Stack gap={6} className="hj-ce">
      <Text size="sm" fw={600}>
        Company logo
      </Text>
      <Text size="xs" c="dimmed">
        {info?.logo ? "Prints the letterhead's logo here." : 'No logo yet: nothing prints here until you add one.'}
      </Text>
      <Button size="compact-sm" variant="light" onClick={onDone} data-autofocus>
        Use company logo
      </Button>
      <FileButton onChange={upload} accept="image/png,image/jpeg">
        {(props) => (
          <Button {...props} size="compact-sm" variant="default" leftSection={<IconPhoto size={14} />}>
            Upload image here
          </Button>
        )}
      </FileButton>
      <Group gap={6} wrap="nowrap" align="flex-end">
        <TextInput
          size="xs"
          label="Type text instead"
          value={text}
          maxLength={200}
          onChange={(e) => setText(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && text.trim()) {
              e.preventDefault();
              onReplace(textHtml(text));
            }
          }}
          style={{ flex: 1, minWidth: 0 }}
        />
        <Button size="xs" variant="default" disabled={!text.trim()} onClick={() => onReplace(textHtml(text))}>
          Use text
        </Button>
      </Group>
      <Button size="compact-xs" variant="subtle" color="red" leftSection={<IconTrash size={12} />} onClick={onRemove}>
        Remove from document
      </Button>
    </Stack>
  );
}
