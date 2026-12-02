import { Combobox, Menu, Popover, Select, TextInput, Tooltip, UnstyledButton, useCombobox } from '@mantine/core';
import {
  IconAdjustmentsHorizontal,
  IconDots,
  IconDownload,
  IconListTree,
  IconMaximize,
  IconMinimize,
  IconMinus,
  IconPhoto,
  IconPlus,
  IconPrinter,
  IconSearch,
  IconSitemap,
  IconVectorBezier2,
  IconX,
} from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { PersonAvatar } from '../../../components/people/PersonAvatar';
import { nodeTitle } from './OrgNode';
import { searchNodes } from './tree';
import { useZoom } from './useCamera';

export const LEVELS = [
  { value: 1, label: '1' },
  { value: 2, label: '2' },
  { value: 3, label: '3' },
  { value: Infinity, label: 'All' },
];

const inField = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

/** Find someone: "/" focuses it; each result shows the person's photo, name and role. */
function Search({ tree, onPick, compact }) {
  const [q, setQ] = useState('');
  const input = useRef(null);
  const combobox = useCombobox({ onDropdownClose: () => combobox.resetSelectedOption() });
  const results = useMemo(() => searchNodes(tree, q, 8), [tree, q]);
  // The best match is ready for Enter.
  useEffect(() => {
    if (results.length) combobox.selectFirstOption();
  }, [results]); // eslint-disable-line react-hooks/exhaustive-deps -- the store's methods are stable
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || inField(document.activeElement)) return;
      e.preventDefault();
      input.current?.focus();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);
  return (
    <Combobox
      store={combobox}
      withinPortal={false}
      position="bottom-start"
      offset={8}
      onOptionSubmit={(id) => {
        onPick(id);
        setQ('');
        combobox.closeDropdown();
        input.current?.blur();
      }}
    >
      <Combobox.Target>
        <TextInput
          ref={input}
          className="oc-search"
          classNames={{ input: 'oc-field' }}
          value={q}
          placeholder={compact ? 'Find someone' : 'Find someone by name or role'}
          aria-label="Find someone on the chart"
          leftSection={<IconSearch size={16} stroke={1.7} />}
          rightSection={
            q ? (
              <UnstyledButton className="oc-clear" aria-label="Clear search" onClick={() => setQ('')}>
                <IconX size={14} stroke={2} />
              </UnstyledButton>
            ) : compact ? null : (
              <kbd className="oc-kbd" aria-hidden>
                /
              </kbd>
            )
          }
          onChange={(e) => {
            setQ(e.currentTarget.value);
            combobox.openDropdown();
          }}
          onFocus={() => q && combobox.openDropdown()}
          onBlur={() => combobox.closeDropdown()}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              setQ('');
              e.currentTarget.blur();
            }
          }}
        />
      </Combobox.Target>
      <Combobox.Dropdown className="oc-pop oc-results" hidden={!q.trim()}>
        <Combobox.Options>
          {results.length ? (
            results.map((id) => {
              const n = tree.byId.get(id);
              return (
                <Combobox.Option key={id} value={id} className="oc-result">
                  <PersonAvatar id={id} name={n.name_en} hasAvatar={n.has_avatar} size={30} />
                  <span className="oc-result-text">
                    <span className="oc-result-name">{n.name_en}</span>
                    <span className="oc-result-sub">{[nodeTitle(n), n.unit_name].filter(Boolean).join(' · ') || '—'}</span>
                  </span>
                </Combobox.Option>
              );
            })
          ) : (
            <Combobox.Empty className="oc-result-empty">Nobody matches “{q.trim()}”.</Combobox.Empty>
          )}
        </Combobox.Options>
      </Combobox.Dropdown>
    </Combobox>
  );
}

function Filters({ units, branches, unit, branch, onUnit, onBranch }) {
  const common = {
    size: 'sm',
    clearable: true,
    searchable: true,
    comboboxProps: { withinPortal: false, offset: 8 },
    classNames: { input: 'oc-field', dropdown: 'oc-pop' },
  };
  return (
    <>
      {units.length > 1 ? (
        <Select
          {...common}
          className="oc-filter"
          placeholder="Department"
          aria-label="Department"
          data={units}
          value={unit}
          onChange={onUnit}
          nothingFoundMessage="No department"
        />
      ) : null}
      {branches.length > 1 ? (
        <Select
          {...common}
          className="oc-filter"
          placeholder="Branch"
          aria-label="Branch"
          data={branches}
          value={branch}
          onChange={onBranch}
          nothingFoundMessage="No branch"
        />
      ) : null}
    </>
  );
}

/** A button in the capsule, with its name as a tooltip. */
function Btn({ label, onClick, children, pressed, disabled, wide }) {
  return (
    <Tooltip label={label} withinPortal={false} openDelay={350} offset={10}>
      <UnstyledButton
        className="oc-btn"
        data-wide={wide || undefined}
        aria-label={label}
        aria-pressed={pressed}
        onClick={onClick}
        disabled={disabled}
      >
        {children}
      </UnstyledButton>
    </Tooltip>
  );
}

function ZoomLabel({ camera, onReset }) {
  const k = useZoom(camera);
  return (
    <Tooltip label="Actual size" withinPortal={false} openDelay={350} offset={10}>
      <UnstyledButton
        className="oc-btn oc-zoom num"
        onClick={onReset}
        aria-label={`Zoom ${Math.round(k * 100)} percent. Reset to actual size`}
      >
        {Math.round(k * 100)}%
      </UnstyledButton>
    </Tooltip>
  );
}

function ExportMenu({ onExport, exporting, children }) {
  return (
    <Menu position="top" offset={12} withinPortal={false} classNames={{ dropdown: 'oc-pop' }}>
      <Menu.Target>{children}</Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Export what is shown</Menu.Label>
        <Menu.Item leftSection={<IconPhoto size={16} stroke={1.7} />} onClick={() => onExport('png')} disabled={exporting}>
          Image (PNG)
        </Menu.Item>
        <Menu.Item leftSection={<IconVectorBezier2 size={16} stroke={1.7} />} onClick={() => onExport('svg')} disabled={exporting}>
          Vector (SVG)
        </Menu.Item>
        <Menu.Item leftSection={<IconPrinter size={16} stroke={1.7} />} onClick={() => onExport('print')} disabled={exporting}>
          Print or save as PDF
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

/**
 * The floating controls: search, filters and the focus chip at the top left; the capsule at the bottom centre (zoom,
 * fit, levels, chart or list, fullscreen, export). Glass, because they float over the content; on a phone the capsule
 * keeps zoom and fit and folds the rest into a menu.
 */
export function OrgControls({
  camera,
  phone,
  tree,
  onPick,
  units = [],
  branches = [],
  unit,
  branch,
  onUnit,
  onBranch,
  focusName,
  onClearFocus,
  matchCount,
  level,
  onLevel,
  onView,
  full,
  onFull,
  onFit,
  onExport,
  exporting,
}) {
  const canFull = typeof document !== 'undefined' && document.fullscreenEnabled;
  const filtered = !!(unit || branch);
  const hasFilters = units.length > 1 || branches.length > 1;
  return (
    <>
      <div className="oc-top" data-oc-nodrag>
        <div className="oc-top-row">
          <Search tree={tree} onPick={onPick} compact={phone} />
          {hasFilters && phone ? (
            <Popover position="bottom-end" offset={8} withinPortal={false} classNames={{ dropdown: 'oc-pop oc-filter-pop' }}>
              <Popover.Target>
                <UnstyledButton className="oc-round hj-glass-control" aria-label="Filters" data-active={filtered || undefined}>
                  <IconAdjustmentsHorizontal size={18} stroke={1.7} />
                </UnstyledButton>
              </Popover.Target>
              <Popover.Dropdown>
                <Filters units={units} branches={branches} unit={unit} branch={branch} onUnit={onUnit} onBranch={onBranch} />
              </Popover.Dropdown>
            </Popover>
          ) : hasFilters ? (
            <Filters units={units} branches={branches} unit={unit} branch={branch} onUnit={onUnit} onBranch={onBranch} />
          ) : null}
        </div>
        {focusName || filtered ? (
          <div className="oc-chips">
            {focusName ? (
              <span className="oc-chip hj-glass-control">
                <span className="oc-chip-dot" aria-hidden />
                <span>
                  Focused on <strong>{focusName}</strong>
                </span>
                <UnstyledButton className="oc-chip-act" onClick={onClearFocus}>
                  Clear
                </UnstyledButton>
              </span>
            ) : null}
            {filtered ? (
              <span className="oc-chip hj-glass-control" aria-live="polite">
                <span className="oc-chip-dot" aria-hidden />
                <span className="num">
                  {matchCount} {matchCount === 1 ? 'person' : 'people'}
                </span>
                <UnstyledButton
                  className="oc-chip-act"
                  onClick={() => {
                    onUnit(null);
                    onBranch(null);
                  }}
                >
                  Clear
                </UnstyledButton>
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="oc-bar hj-glass-control" role="toolbar" aria-label="Chart controls" data-oc-nodrag>
        <div className="oc-group-b">
          <Btn label="Zoom out" onClick={() => camera.zoomBy(0.8)}>
            <IconMinus size={16} stroke={1.9} />
          </Btn>
          <ZoomLabel camera={camera} onReset={() => camera.zoomBy(1 / camera.get().k)} />
          <Btn label="Zoom in" onClick={() => camera.zoomBy(1.25)}>
            <IconPlus size={16} stroke={1.9} />
          </Btn>
        </div>
        <span className="oc-sep" aria-hidden />
        <Btn label="Fit the chart to the screen" onClick={onFit} wide>
          <span className="oc-word">Fit</span>
        </Btn>
        {phone ? (
          <>
            <span className="oc-sep" aria-hidden />
            <Menu position="top-end" offset={12} withinPortal={false} classNames={{ dropdown: 'oc-pop' }}>
              <Menu.Target>
                <UnstyledButton className="oc-btn" aria-label="More">
                  <IconDots size={18} stroke={1.8} />
                </UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Levels shown</Menu.Label>
                <div className="oc-seg oc-seg-menu" role="group" aria-label="Levels shown">
                  {LEVELS.map((l) => (
                    <UnstyledButton key={l.label} className="oc-seg-btn" aria-pressed={level === l.value} onClick={() => onLevel(l.value)}>
                      {l.label}
                    </UnstyledButton>
                  ))}
                </div>
                <Menu.Divider />
                <Menu.Item leftSection={<IconListTree size={16} stroke={1.7} />} onClick={() => onView('list')}>
                  Show as a list
                </Menu.Item>
                <Menu.Divider />
                <Menu.Label>Export what is shown</Menu.Label>
                <Menu.Item leftSection={<IconPhoto size={16} stroke={1.7} />} onClick={() => onExport('png')} disabled={exporting}>
                  Image (PNG)
                </Menu.Item>
                <Menu.Item leftSection={<IconVectorBezier2 size={16} stroke={1.7} />} onClick={() => onExport('svg')} disabled={exporting}>
                  Vector (SVG)
                </Menu.Item>
                <Menu.Item leftSection={<IconPrinter size={16} stroke={1.7} />} onClick={() => onExport('print')} disabled={exporting}>
                  Print or save as PDF
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </>
        ) : (
          <>
            <span className="oc-sep" aria-hidden />
            <div className="oc-seg" role="group" aria-label="Levels shown">
              <span className="oc-seg-label" aria-hidden>
                Levels
              </span>
              {LEVELS.map((l) => (
                <UnstyledButton
                  key={l.label}
                  className="oc-seg-btn"
                  aria-pressed={level === l.value}
                  aria-label={l.value === Infinity ? 'All levels' : `${l.label} ${l.value === 1 ? 'level' : 'levels'}`}
                  onClick={() => onLevel(l.value)}
                >
                  {l.label}
                </UnstyledButton>
              ))}
            </div>
            <span className="oc-sep" aria-hidden />
            <div className="oc-seg" role="group" aria-label="View">
              <UnstyledButton className="oc-seg-btn oc-seg-icon" aria-pressed aria-label="Chart">
                <IconSitemap size={16} stroke={1.7} />
                <span>Chart</span>
              </UnstyledButton>
              <UnstyledButton className="oc-seg-btn oc-seg-icon" aria-pressed={false} aria-label="List" onClick={() => onView('list')}>
                <IconListTree size={16} stroke={1.7} />
                <span>List</span>
              </UnstyledButton>
            </div>
            <span className="oc-sep" aria-hidden />
            {canFull ? (
              <Btn label={full ? 'Leave full screen' : 'Full screen'} onClick={onFull}>
                {full ? <IconMinimize size={16} stroke={1.8} /> : <IconMaximize size={16} stroke={1.8} />}
              </Btn>
            ) : null}
            <ExportMenu onExport={onExport} exporting={exporting}>
              <UnstyledButton className="oc-btn" aria-label="Export" data-busy={exporting || undefined}>
                <IconDownload size={16} stroke={1.8} />
              </UnstyledButton>
            </ExportMenu>
          </>
        )}
      </div>
    </>
  );
}
