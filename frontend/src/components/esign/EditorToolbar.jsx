import {
  ActionIcon,
  ColorSwatch,
  Divider,
  Menu,
  ScrollArea,
  Select,
  SimpleGrid,
  Tooltip,
} from '@mantine/core';
import {
  IconAlignCenter,
  IconAlignJustified,
  IconAlignLeft,
  IconAlignRight,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconBold,
  IconClearFormatting,
  IconDots,
  IconIndentDecrease,
  IconIndentIncrease,
  IconItalic,
  IconLineDashed,
  IconList,
  IconListNumbers,
  IconPalette,
  IconPhoto,
  IconStrikethrough,
  IconTable,
  IconUnderline,
} from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import { FieldPalette } from './FieldPalette';

const ICON = { size: 16, stroke: 1.7 };
const keep = (e) => e.preventDefault();

export const BLOCK_STYLES = [
  { value: 'p', label: 'Normal' },
  { value: 'h1', label: 'Heading 1' },
  { value: 'h2', label: 'Heading 2' },
  { value: 'h3', label: 'Heading 3' },
];
export const FONT_SIZES = ['10', '11', '12', '13', '14', '16', '18', '20', '24', '28', '32'].map((v) => ({ value: v, label: `${v} px` }));
/** Text colours HR can pick (dark enough to print). */
export const TEXT_COLORS = ['#17191e', '#495057', '#1c4ed8', '#0b7285', '#2b8a3e', '#b45309', '#c92a2a', '#862e9c'];
const ALIGNS = [
  { value: 'left', label: 'Align left', icon: IconAlignLeft, cmd: 'justifyLeft' },
  { value: 'center', label: 'Centre', icon: IconAlignCenter, cmd: 'justifyCenter' },
  { value: 'right', label: 'Align right', icon: IconAlignRight, cmd: 'justifyRight' },
  { value: 'justify', label: 'Justify', icon: IconAlignJustified, cmd: 'justifyFull' },
];

/**
 * Groups that move into "⋯" when the toolbar is narrow, last first, with the width each needs in the row.
 * The rest (undo, style, bold/italic/underline, Insert, ⋯) is always in the row: about 380px.
 */
const OPTIONAL = [
  { id: 'colour', w: 40 },
  { id: 'align', w: 40 },
  { id: 'lists', w: 70 },
  { id: 'picture', w: 40 },
  { id: 'table', w: 30 },
];
const CORE_W = 390;
/** The guided-fill pill at the right end. */
const GUIDE_W = 150;

/** One toolbar button: a tooltip and an accessible name; the editor keeps its selection while it is pressed. */
export function Tool({ label, icon: Icon, onClick, active, disabled, ...rest }) {
  return (
    <Tooltip label={label} withinPortal openDelay={300}>
      <ActionIcon
        size="md"
        variant={active ? 'light' : 'subtle'}
        color={active ? 'blue' : 'gray'}
        aria-label={label}
        aria-pressed={active === undefined ? undefined : !!active}
        disabled={disabled}
        onMouseDown={keep}
        onClick={onClick}
        {...rest}
      >
        <Icon {...ICON} />
      </ActionIcon>
    </Tooltip>
  );
}

const Sep = () => <Divider orientation="vertical" className="hj-doc-sep" />;

function Swatches({ onPick }) {
  return (
    <SimpleGrid cols={4} spacing={6} p={6}>
      {TEXT_COLORS.map((c) => (
        <Menu.Item key={c} p={2} onMouseDown={keep} onClick={() => onPick(c)} aria-label={`Colour ${c}`}>
          <ColorSwatch color={c} size={20} />
        </Menu.Item>
      ))}
    </SimpleGrid>
  );
}

/**
 * The document editor's toolbar: one row; when the editor is narrow, the less used groups move into "⋯".
 * `ed`: the editor's commands (exec, block, fontSize, color, picture, table, insertToken, field); `state`: what the
 * selection has now ({block, align, bold, …}); `details` fills "Add field" (with typed fields and places to sign);
 * `guide` (guided fill) sits at the right end.
 */
export function EditorToolbar({ ed, state, details, guide }) {
  const bar = useRef(null);
  const [width, setWidth] = useState(1000);
  useEffect(() => {
    const el = bar.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // The optional groups that fit, in order; the rest go into "⋯".
  const shown = new Set();
  let room = width - CORE_W - (guide ? GUIDE_W : 0);
  for (const g of OPTIONAL) {
    if (room < g.w) break;
    shown.add(g.id);
    room -= g.w;
  }
  const align = ALIGNS.find((a) => a.value === state.align) ?? ALIGNS[0];
  const file = useRef(null);
  const choosePicture = () => file.current?.click();

  return (
    <div className="hj-doc-tools" role="toolbar" aria-label="Formatting" ref={bar}>
      <input
        ref={file}
        type="file"
        accept="image/png,image/jpeg"
        hidden
        tabIndex={-1}
        onChange={(e) => {
          const f = e.currentTarget.files?.[0];
          e.currentTarget.value = '';
          if (f) ed.picture(f);
        }}
      />
      <Tool label="Undo (Ctrl+Z)" icon={IconArrowBackUp} onClick={() => ed.exec('undo')} />
      <Tool label="Redo (Ctrl+Y)" icon={IconArrowForwardUp} onClick={() => ed.exec('redo')} />
      <Sep />
      <Select
        size="xs"
        w={96}
        aria-label="Paragraph style"
        data={BLOCK_STYLES}
        value={state.block}
        allowDeselect={false}
        comboboxProps={{ withinPortal: true, width: 130 }}
        onChange={(v) => v && ed.block(v)}
        className="hj-doc-style"
      />
      <Sep />
      <Tool label="Bold (Ctrl+B)" icon={IconBold} active={state.bold} onClick={() => ed.exec('bold')} />
      <Tool label="Italic (Ctrl+I)" icon={IconItalic} active={state.italic} onClick={() => ed.exec('italic')} />
      <Tool label="Underline (Ctrl+U)" icon={IconUnderline} active={state.underline} onClick={() => ed.exec('underline')} />
      {shown.has('colour') ? (
        <Menu withinPortal position="bottom-start" shadow="md">
          <Menu.Target>
            <span className="hj-doc-mt">
              <Tool label="Text colour" icon={IconPalette} />
            </span>
          </Menu.Target>
          <Menu.Dropdown>
            <Swatches onPick={ed.color} />
          </Menu.Dropdown>
        </Menu>
      ) : null}
      {shown.has('align') ? (
        <>
          <Sep />
          <Menu withinPortal position="bottom-start" shadow="md">
            <Menu.Target>
              <span className="hj-doc-mt">
                <Tool label="Alignment" icon={align.icon} />
              </span>
            </Menu.Target>
            <Menu.Dropdown>
              {ALIGNS.map((a) => (
                <Menu.Item
                  key={a.value}
                  leftSection={<a.icon size={16} />}
                  onMouseDown={keep}
                  onClick={() => ed.exec(a.cmd)}
                  fw={state.align === a.value ? 600 : undefined}
                >
                  {a.label}
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
        </>
      ) : null}
      {shown.has('lists') ? (
        <>
          <Tool label="Bulleted list" icon={IconList} active={state.ul} onClick={() => ed.exec('insertUnorderedList')} />
          <Tool label="Numbered list" icon={IconListNumbers} active={state.ol} onClick={() => ed.exec('insertOrderedList')} />
        </>
      ) : null}
      {shown.has('picture') ? (
        <>
          <Sep />
          <Tool label="Insert a picture (PNG or JPEG)" icon={IconPhoto} onClick={choosePicture} />
        </>
      ) : null}
      {shown.has('table') ? <Tool label="Insert a table" icon={IconTable} onClick={ed.table} /> : null}
      <span className="hj-doc-tools-fill" />
      <FieldPalette details={details} onField={ed.field} onPicture={choosePicture} />
      <Menu withinPortal position="bottom-end" shadow="md" width={230}>
        <Menu.Target>
          <span className="hj-doc-mt">
            <Tool label="More formatting" icon={IconDots} />
          </span>
        </Menu.Target>
        <Menu.Dropdown>
          <ScrollArea.Autosize mah={420} type="auto">
            {!shown.has('colour') ? (
              <>
                <Menu.Label>Text colour</Menu.Label>
                <Swatches onPick={ed.color} />
              </>
            ) : null}
            {!shown.has('align') ? (
              <>
                <Menu.Label>Alignment</Menu.Label>
                {ALIGNS.map((a) => (
                  <Menu.Item key={a.value} leftSection={<a.icon size={16} />} onMouseDown={keep} onClick={() => ed.exec(a.cmd)}>
                    {a.label}
                  </Menu.Item>
                ))}
              </>
            ) : null}
            {!shown.has('lists') ? (
              <>
                <Menu.Item leftSection={<IconList size={16} />} onMouseDown={keep} onClick={() => ed.exec('insertUnorderedList')}>
                  Bulleted list
                </Menu.Item>
                <Menu.Item leftSection={<IconListNumbers size={16} />} onMouseDown={keep} onClick={() => ed.exec('insertOrderedList')}>
                  Numbered list
                </Menu.Item>
              </>
            ) : null}
            {!shown.has('picture') ? (
              <Menu.Item leftSection={<IconPhoto size={16} />} onClick={choosePicture}>
                Picture…
              </Menu.Item>
            ) : null}
            {!shown.has('table') ? (
              <Menu.Item leftSection={<IconTable size={16} />} onMouseDown={keep} onClick={ed.table}>
                Table
              </Menu.Item>
            ) : null}
            {shown.size < OPTIONAL.length ? <Menu.Divider /> : null}
            <Menu.Item leftSection={<IconStrikethrough size={16} />} onMouseDown={keep} onClick={() => ed.exec('strikeThrough')}>
              Strikethrough
            </Menu.Item>
            <Menu.Item leftSection={<IconIndentIncrease size={16} />} onMouseDown={keep} onClick={() => ed.exec('indent')}>
              Increase indent
            </Menu.Item>
            <Menu.Item leftSection={<IconIndentDecrease size={16} />} onMouseDown={keep} onClick={() => ed.exec('outdent')}>
              Decrease indent
            </Menu.Item>
            <Menu.Item leftSection={<IconLineDashed size={16} />} onMouseDown={keep} onClick={() => ed.exec('insertHorizontalRule')}>
              Horizontal line
            </Menu.Item>
            <Menu.Item leftSection={<IconClearFormatting size={16} />} onMouseDown={keep} onClick={() => ed.exec('removeFormat')}>
              Clear formatting
            </Menu.Item>
            <Menu.Divider />
            <Menu.Label>Font size</Menu.Label>
            <SimpleGrid cols={4} spacing={2} px={4} pb={4}>
              {FONT_SIZES.map((f) => (
                <Menu.Item key={f.value} px={4} py={3} ta="center" onMouseDown={keep} onClick={() => ed.fontSize(f.value)} aria-label={`Font size ${f.label}`}>
                  {f.value}
                </Menu.Item>
              ))}
            </SimpleGrid>
          </ScrollArea.Autosize>
        </Menu.Dropdown>
      </Menu>
      {guide}
    </div>
  );
}
