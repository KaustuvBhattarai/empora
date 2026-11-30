import { ActionIcon, Box, Group, Select, Text, Tooltip } from '@mantine/core';
import {
  IconAlignCenter,
  IconAlignJustified,
  IconAlignLeft,
  IconAlignRight,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconBold,
  IconClearFormatting,
  IconItalic,
  IconList,
  IconListNumbers,
  IconTable,
  IconUnderline,
} from '@tabler/icons-react';
import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react';

const ICON = { size: 16, stroke: 1.6 };
const BLOCKS = [
  { value: 'p', label: 'Paragraph' },
  { value: 'h2', label: 'Heading' },
  { value: 'h3', label: 'Subheading' },
];
const TABLE =
  '<table style="width:100%;border-collapse:collapse"><tbody>' +
  '<tr><td style="border:1px solid #999;padding:4px">&nbsp;</td><td style="border:1px solid #999;padding:4px">&nbsp;</td></tr>' +
  '<tr><td style="border:1px solid #999;padding:4px">&nbsp;</td><td style="border:1px solid #999;padding:4px">&nbsp;</td></tr>' +
  '</tbody></table><p><br></p>';

/* The browser's own editing commands, which every supported browser still implements for contenteditable. */
const run = (cmd, arg) => document.execCommand(cmd, false, arg);

function Tool({ label, icon: Icon, onClick }) {
  return (
    <Tooltip label={label} withinPortal>
      <ActionIcon
        variant="subtle"
        color="gray"
        aria-label={label}
        // Keep the selection in the text while the button is pressed.
        onMouseDown={(e) => e.preventDefault()}
        onClick={onClick}
      >
        <Icon {...ICON} />
      </ActionIcon>
    </Tooltip>
  );
}

/**
 * Formatted text for letter templates (RigoHR's template editor): paragraphs and headings, bold, italic, underline,
 * lists, alignment, a table and undo. `value` is HTML; the server keeps only the tags and styles letters may use, so
 * what is pasted from a word processor is cleaned when saved. The ref's insert(text) puts a placeholder where the
 * cursor was.
 */
export const RichTextEditor = forwardRef(function RichTextEditor({ value, onChange, label, description, minHeight = 320 }, ref) {
  const el = useRef(null);
  const range = useRef(null);
  useEffect(() => {
    if (el.current && el.current.innerHTML !== (value ?? '')) el.current.innerHTML = value ?? '';
  }, [value]);
  const changed = () => onChange?.(el.current?.innerHTML ?? '');
  const remember = () => {
    const sel = window.getSelection();
    if (sel && sel.rangeCount && el.current?.contains(sel.anchorNode)) range.current = sel.getRangeAt(0).cloneRange();
  };
  const restore = () => {
    el.current?.focus();
    const sel = window.getSelection();
    if (range.current && sel) {
      sel.removeAllRanges();
      sel.addRange(range.current);
    }
  };
  const exec = (cmd, arg) => {
    restore();
    run(cmd, arg);
    changed();
  };
  useImperativeHandle(ref, () => ({
    insert: (text) => {
      restore();
      run('insertText', text);
      remember();
      changed();
    },
  }));
  return (
    <div>
      {label ? (
        <Text size="sm" fw={500}>
          {label}
        </Text>
      ) : null}
      {description ? (
        <Text size="xs" c="dimmed" mb={4}>
          {description}
        </Text>
      ) : null}
      <Box style={{ border: '1px solid var(--hj-line)', borderRadius: 8, overflow: 'hidden' }}>
        <Group gap={2} p={4} wrap="wrap" style={{ borderBottom: '1px solid var(--hj-line)' }} role="toolbar" aria-label="Formatting">
          <Select
            size="xs"
            w={130}
            aria-label="Text style"
            data={BLOCKS}
            defaultValue="p"
            allowDeselect={false}
            onChange={(v) => v && exec('formatBlock', v)}
          />
          <Tool label="Bold" icon={IconBold} onClick={() => exec('bold')} />
          <Tool label="Italic" icon={IconItalic} onClick={() => exec('italic')} />
          <Tool label="Underline" icon={IconUnderline} onClick={() => exec('underline')} />
          <Tool label="Bulleted list" icon={IconList} onClick={() => exec('insertUnorderedList')} />
          <Tool label="Numbered list" icon={IconListNumbers} onClick={() => exec('insertOrderedList')} />
          <Tool label="Align left" icon={IconAlignLeft} onClick={() => exec('justifyLeft')} />
          <Tool label="Centre" icon={IconAlignCenter} onClick={() => exec('justifyCenter')} />
          <Tool label="Align right" icon={IconAlignRight} onClick={() => exec('justifyRight')} />
          <Tool label="Justify" icon={IconAlignJustified} onClick={() => exec('justifyFull')} />
          <Tool label="Insert a table" icon={IconTable} onClick={() => exec('insertHTML', TABLE)} />
          <Tool label="Clear formatting" icon={IconClearFormatting} onClick={() => exec('removeFormat')} />
          <Tool label="Undo" icon={IconArrowBackUp} onClick={() => exec('undo')} />
          <Tool label="Redo" icon={IconArrowForwardUp} onClick={() => exec('redo')} />
        </Group>
        <div
          ref={el}
          className="hj-rte"
          contentEditable
          suppressContentEditableWarning
          role="textbox"
          aria-multiline="true"
          aria-label={label ?? 'Letter text'}
          tabIndex={0}
          onInput={changed}
          onKeyUp={remember}
          onMouseUp={remember}
          onBlur={remember}
          style={{
            minHeight,
            maxHeight: 640,
            overflowY: 'auto',
            padding: '12px 14px',
            outline: 'none',
            fontSize: 13.5,
            lineHeight: 1.6,
            background: 'var(--mantine-color-body)',
          }}
        />
      </Box>
    </div>
  );
});
