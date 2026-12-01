import { Text } from '@mantine/core';
import { EmployeePicker } from '../EmployeePicker';
import { initials } from './compose';

/**
 * Who the document is for, in the header row ("To: [Choose employee]"): choosing someone fills in every employee
 * detail at once and makes them the recipient who signs. `onChange(id, employee)`; `pickerRef` focuses it.
 */
export function RecipientPicker({ value, name, onChange, pickerRef, compact = true }) {
  return (
    <div className="hj-to">
      {compact ? (
        <Text size="sm" c="dimmed" component="span" className="hj-to-label">
          To:
        </Text>
      ) : null}
      <EmployeePicker
        ref={pickerRef}
        label={compact ? null : 'Recipient'}
        aria-label="Recipient (who the document is for)"
        size="xs"
        placeholder="Choose employee"
        value={value ?? null}
        onChange={onChange}
        className="hj-to-picker"
        comboboxProps={{ withinPortal: true, width: 300, position: 'bottom-start' }}
        leftSection={value ? <span className="hj-to-avatar" aria-hidden="true">{initials(name)}</span> : undefined}
        leftSectionPointerEvents="none"
      />
    </div>
  );
}
