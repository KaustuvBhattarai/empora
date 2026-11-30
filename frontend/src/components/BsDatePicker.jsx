import {
  ActionIcon,
  Box,
  Button,
  Group,
  InputBase,
  Popover,
  SegmentedControl,
  Select,
  SimpleGrid,
  Text,
  TextInput,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconCalendar, IconChevronLeft, IconChevronRight, IconX } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { BS_MONTH_NAMES_EN, formatBs, isProjectedBsMonth, supportedBsYears } from '@/lib/bs-calendar';
import { adMonthGrid, adNextMonth, adPrevMonth, bsMonthGrid, nextMonth, parseTypedAny, prevMonth, safe, shiftAd } from '../lib/bs';
import { fmtAd, fmtDateLong, fmtGregorian, todayNpt } from '../lib/format';

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const WEEKDAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const AD_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const AD_MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];
const BS_SHORT = (m) => BS_MONTH_NAMES_EN[m - 1].slice(0, 3);
/**
 * On every control inside the open picker: Escape closes the picker only. Without it a dialog around the field (Request
 * time off, a record window) took the Escape as its own and closed with the half-filled form (Mantine's convention).
 */
const OWN_ESCAPE = { 'data-mantine-stop-propagation': true };

/** The days of a month grid as weeks (rows of seven). */
function weeksOf(cells) {
  const out = [];
  for (let i = 0; i < cells.length; i += 7) out.push(cells.slice(i, i + 7));
  return out;
}

/** "Kartik–Mangsir 2083" for the Nepali span of a Gregorian month. */
function bsSpanLabel(first, last) {
  if (!first || !last) return '';
  const a = BS_MONTH_NAMES_EN[first.month - 1];
  const b = BS_MONTH_NAMES_EN[last.month - 1];
  if (first.year === last.year) return first.month === last.month ? `${a} ${first.year}` : `${a}–${b} ${first.year}`;
  return `${a} ${first.year}–${b} ${last.year}`;
}

/** The date as the field shows it: yyyy-mm-dd in the chosen calendar ('iso'), or the long form. */
function shown(value, calendar, display) {
  if (display === 'iso') {
    if (calendar === 'ad') return value;
    const b = safe(value);
    return b ? formatBs(b) : value;
  }
  return calendar === 'ad' ? fmtGregorian(value) : fmtAd(value);
}

/** The field's text: the date in the calendar shown, then (in the long form) the same day in the other (CH-24). */
export function fieldText(value, calendar, display) {
  if (display === 'iso') return shown(value, calendar, display);
  return `${shown(value, calendar, display)} · ${shown(value, calendar === 'ad' ? 'bs' : 'ad', display)}`;
}

/** "Sep–Oct 2026" for the Gregorian span of a BS month. */
export function adSpanLabel(firstAd, lastAd) {
  const am = AD_MONTHS[Number(firstAd.slice(5, 7)) - 1];
  const bm = AD_MONTHS[Number(lastAd.slice(5, 7)) - 1];
  return firstAd.slice(0, 4) === lastAd.slice(0, 4)
    ? `${am}–${bm} ${firstAd.slice(0, 4)}`
    : `${am} ${firstAd.slice(0, 4)}–${bm} ${lastAd.slice(0, 4)}`;
}

/**
 * Date picker in either calendar. Bikram Sambat (the default): the grid is a Nepali month, big BS day numbers with the
 * Gregorian day in the corner. Gregorian (`calendar="ad"`): a Gregorian month with the BS day in the corner. Saturdays
 * (the weekly off) are tinted and public holidays dotted in both. A date can also be typed as yyyy-mm-dd in the
 * calendar shown. `display="iso"` shows the chosen date as yyyy-mm-dd in that calendar (the filter bars), otherwise the
 * long form in both calendars ("28 Ashwin 2083 · 14 Oct 2026"). Values stay ISO (AD) dates because that is what the API
 * stores.
 *
 * As in Rigo (docs/rigo-parity CH-24), the open picker has a BS/AD switch: `calendar` is where it starts. A typed date
 * may end in AD or BS to say which it is; otherwise it is read in the calendar shown, then in the other.
 */
export function DateField({
  value,
  onChange,
  label,
  description,
  holidays,
  minDate,
  maxDate,
  required,
  disabled,
  error,
  w,
  placeholder,
  calendar = 'bs',
  display = 'long',
  size,
  'aria-label': ariaLabel,
}) {
  const [opened, { open, close, toggle }] = useDisclosure(false);
  const today = todayNpt();
  const [cal, setCal] = useState(calendar);
  useEffect(() => setCal(calendar), [calendar]);
  const ad = cal === 'ad';
  const selBs = value ? safe(value) : null;
  const viewOf = (iso) => (ad ? { year: Number(iso.slice(0, 4)), month: Number(iso.slice(5, 7)) } : safe(iso));
  const start = (value ? viewOf(value) : null) ?? viewOf(today) ?? { year: supportedBsYears().min, month: 1, day: 1 };
  const [view, setView] = useState({ year: start.year, month: start.month });
  const [mode, setMode] = useState('days');
  const [focus, setFocus] = useState(null);
  const [typed, setTyped] = useState('');
  const [typedErr, setTypedErr] = useState(null);
  const gridRef = useRef(null);
  const triggerRef = useRef(null);

  useEffect(() => {
    if (!opened) return;
    const b = (value ? viewOf(value) : null) ?? viewOf(today);
    if (b) setView({ year: b.year, month: b.month });
    setMode('days');
    setFocus(value ?? today);
    setTyped(value ? (ad ? value : selBs ? formatBs(selBs) : '') : '');
    setTypedErr(null);
  }, [opened, cal]); // eslint-disable-line react-hooks/exhaustive-deps

  const cells = useMemo(() => {
    try {
      return ad ? adMonthGrid(view.year, view.month) : bsMonthGrid(view.year, view.month);
    } catch {
      return [];
    }
  }, [view, ad]);
  const prev = () => setView(ad ? adPrevMonth(view.year, view.month) : prevMonth(view.year, view.month));
  const next = () => setView(ad ? adNextMonth(view.year, view.month) : nextMonth(view.year, view.month));
  const inBounds = (iso) => (!minDate || iso >= minDate) && (!maxDate || iso <= maxDate);
  // After a pick focus goes back to the field (UX-004): before, it fell to the page, and inside a dialog it left the
  // dialog altogether. Escape returns it there too (Mantine); a click elsewhere leaves focus where the click put it.
  const pick = (iso) => {
    if (!inBounds(iso)) return;
    onChange(iso);
    close();
    window.requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
  };
  const clear = () => {
    onChange(null);
    window.requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
  };

  useEffect(() => {
    if (opened && mode === 'days') gridRef.current?.querySelector('[data-focus="true"]')?.focus();
  }, [focus]); // eslint-disable-line react-hooks/exhaustive-deps

  const move = (from, days) => {
    const to = shiftAd(from, days);
    const b = viewOf(to);
    if (!b) return;
    setFocus(to);
    if (b.year !== view.year || b.month !== view.month) setView({ year: b.year, month: b.month });
  };
  const onGridKey = (e) => {
    const f = focus ?? today;
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (e.key in step) {
      e.preventDefault();
      move(f, step[e.key]);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      pick(f);
    } else if (e.key === 'PageUp') {
      e.preventDefault();
      prev();
    } else if (e.key === 'PageDown') {
      e.preventDefault();
      next();
    }
  };

  /** Enter commits and closes (even if the date is unchanged); blur only commits a changed date. */
  const commitTyped = (fromEnter = false) => {
    if (!typed.trim()) {
      setTypedErr(null);
      if (fromEnter) close();
      return;
    }
    const iso = parseTypedAny(typed, cal)?.iso;
    if (!iso) {
      setTypedErr(
        ad
          ? 'Use YYYY-MM-DD, for example 2026-10-14, or add BS for a Nepali date'
          : 'Use YYYY-MM-DD, for example 2083-06-28, or add AD for an English date',
      );
      return;
    }
    if (!inBounds(iso)) {
      setTypedErr('That date is outside the allowed range');
      return;
    }
    setTypedErr(null);
    if (iso !== value) pick(iso);
    else if (fromEnter) {
      close();
      window.requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
    }
  };

  const years = useMemo(() => {
    const r = supportedBsYears();
    // The Gregorian years the BS table covers (a BS year starts in mid-April of AD year − 57).
    const [lo, hi] = ad ? [r.min - 57, r.max - 56] : [r.min, r.max];
    const out = [];
    for (let y = hi; y >= lo; y--) out.push(String(y));
    return out;
  }, [ad]);
  const inMonth = cells.filter((c) => c.inMonth);
  const subLabel = !inMonth.length
    ? ''
    : ad
      ? bsSpanLabel(inMonth[0].bs, inMonth[inMonth.length - 1].bs)
      : adSpanLabel(inMonth[0].ad, inMonth[inMonth.length - 1].ad);
  const monthNames = ad ? AD_MONTH_NAMES : BS_MONTH_NAMES_EN;
  const title = `${monthNames[view.month - 1]} ${view.year}`;
  // The field's name says what it is and what it holds, beginning with the visible label (WCAG 2.5.3): a button named
  // only "From" hid the chosen date from screen readers.
  const valueText = value ? fieldText(value, cal, display) : (placeholder ?? 'Pick a date');
  const fieldName = typeof label === 'string' && label ? label : ariaLabel;
  const name = fieldName ? `${fieldName}, ${valueText}` : undefined;
  const canClear = !!value && !required && !disabled;

  return (
    <Box w={w}>
      <Popover
        opened={opened}
        onChange={(o) => (o ? open() : close())}
        onClose={close}
        closeOnClickOutside
        closeOnEscape
        // Tab stays inside the open picker, so Escape always reaches it (UX-004).
        trapFocus
        position="bottom-start"
        shadow="md"
        withinPortal
        radius="lg"
        offset={6}
      >
        <Popover.Target>
          <InputBase
            ref={triggerRef}
            component="button"
            type="button"
            pointer
            onClick={toggle}
            disabled={!!disabled}
            aria-haspopup="dialog"
            aria-expanded={opened}
            {...(name ? { 'aria-label': name } : {})}
            {...(opened ? OWN_ESCAPE : {})}
            {...(size ? { size } : {})}
            required={!!required}
            {...(label !== undefined ? { label } : {})}
            {...(description !== undefined ? { description } : {})}
            {...(error ? { error } : {})}
            leftSection={<IconCalendar size={16} stroke={1.6} />}
            rightSectionPointerEvents={canClear ? 'all' : 'none'}
            rightSection={
              canClear ? (
                // A real button beside the field (it was a span inside it, out of reach of the keyboard).
                <ActionIcon
                  size="sm"
                  variant="subtle"
                  color="gray"
                  aria-label={fieldName ? `Clear ${fieldName}` : 'Clear date'}
                  onClick={(e) => {
                    e.stopPropagation();
                    clear();
                  }}
                >
                  <IconX size={14} />
                </ActionIcon>
              ) : null
            }
            styles={{ input: { textAlign: 'left', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } }}
          >
            {value ? (
              fieldText(value, cal, display)
            ) : (
              <Text span c="dimmed" size="sm">
                {placeholder ?? 'Pick a date'}
              </Text>
            )}
          </InputBase>
        </Popover.Target>
        <Popover.Dropdown p={12} w={316} style={{ background: 'var(--hj-surface)' }}>
          <SegmentedControl
            size="xs"
            fullWidth
            mb={8}
            value={cal}
            onChange={setCal}
            data={[
              { value: 'bs', label: 'BS (Nepali)' },
              { value: 'ad', label: 'AD (English)' },
            ]}
            aria-label="Calendar"
            {...OWN_ESCAPE}
          />
          <Group justify="space-between" mb={8} wrap="nowrap">
            <ActionIcon variant="subtle" color="gray" aria-label="Previous month" onClick={prev} {...OWN_ESCAPE}>
              <IconChevronLeft size={18} />
            </ActionIcon>
            <UnstyledButton
              onClick={() => setMode(mode === 'days' ? 'months' : 'days')}
              style={{ textAlign: 'center', borderRadius: 6, padding: '2px 10px' }}
              aria-label={`${title}, choose month and year`}
              {...OWN_ESCAPE}
            >
              <Text fw={700} size="sm" lh={1.25}>
                {title}
              </Text>
              <Text className="mono" fz={11} c="dimmed" lh={1.3} style={{ letterSpacing: '0.04em' }}>
                {subLabel}
              </Text>
            </UnstyledButton>
            <ActionIcon variant="subtle" color="gray" aria-label="Next month" onClick={next} {...OWN_ESCAPE}>
              <IconChevronRight size={18} />
            </ActionIcon>
          </Group>

          {mode === 'months' ? (
            <Box>
              <Select
                size="xs"
                mb={10}
                data={years}
                value={String(view.year)}
                onChange={(v) => v && setView({ ...view, year: Number(v) })}
                searchable
                allowDeselect={false}
                aria-label={ad ? 'Year (AD)' : 'Year (BS)'}
                comboboxProps={{ withinPortal: false }}
                {...OWN_ESCAPE}
              />
              <SimpleGrid cols={3} spacing={6}>
                {monthNames.map((m, i) => (
                  <Button
                    key={m}
                    size="xs"
                    variant={i + 1 === view.month ? 'filled' : 'default'}
                    {...OWN_ESCAPE}
                    onClick={() => {
                      setView({ ...view, month: i + 1 });
                      setMode('days');
                    }}
                  >
                    {ad ? m.slice(0, 3) : m}
                  </Button>
                ))}
              </SimpleGrid>
            </Box>
          ) : (
            <div
              ref={gridRef}
              role="grid"
              aria-label={title}
              onKeyDown={onGridKey}
              style={{ display: 'flex', flexDirection: 'column', gap: 2 }}
            >
              {/* Rows of a real grid (UX-004: the cells had no rows, which screen readers need to move by week). */}
              <div role="row" className="hj-cal-row">
                {WEEKDAYS.map((d, i) => (
                  <Text
                    key={d}
                    role="columnheader"
                    aria-label={WEEKDAY_NAMES[i]}
                    ta="center"
                    className="mono"
                    fz={11}
                    fw={500}
                    pb={4}
                    c={i === 6 ? 'var(--hj-bad)' : 'dimmed'}
                    style={{ letterSpacing: '0.06em', textTransform: 'uppercase' }}
                  >
                    {d}
                  </Text>
                ))}
              </div>
              {weeksOf(cells).map((week) => (
                <div role="row" className="hj-cal-row" key={week[0].ad}>
                  {week.map((c) => {
                    const selected = value === c.ad;
                    const isToday = c.ad === today;
                    const hol = holidays?.get(c.ad);
                    const off = !inBounds(c.ad);
                    const adDay = Number(c.ad.slice(8));
                    // Big number: the day in the calendar shown; corner: the same day in the other calendar.
                    const big = ad ? adDay : c.bs.day;
                    const corner = ad
                      ? c.bs
                        ? c.bs.day === 1
                          ? BS_SHORT(c.bs.month)
                          : c.bs.day
                        : ''
                      : adDay === 1
                        ? AD_MONTHS[Number(c.ad.slice(5, 7)) - 1]
                        : adDay;
                    const focusable = c.ad === (focus ?? today);
                    // Days of the next or last month are drawn in the secondary colour, not faded with opacity, so
                    // they stay readable (4.5:1); only days outside the allowed range fade, as disabled controls.
                    const tone = selected
                      ? 'var(--hj-on-hydro)'
                      : c.saturday
                        ? 'var(--hj-bad)'
                        : c.inMonth
                          ? undefined
                          : 'var(--mantine-color-dimmed)';
                    const cell = (
                      <UnstyledButton
                        key={c.ad}
                        role="gridcell"
                        disabled={off}
                        tabIndex={focusable ? 0 : -1}
                        data-focus={c.ad === focus}
                        {...(focusable && opened ? { 'data-autofocus': true } : {})}
                        {...OWN_ESCAPE}
                        aria-selected={selected}
                        aria-label={`${ad ? fmtGregorian(c.ad) : fmtDateLong(c.ad)} (${ad ? (c.bs ? fmtDateLong(c.ad) : '') : fmtGregorian(c.ad)})${hol ? `, ${hol}` : ''}`}
                        onClick={() => pick(c.ad)}
                        onFocus={() => setFocus(c.ad)}
                        style={{
                          position: 'relative',
                          height: 42,
                          borderRadius: 6,
                          opacity: off ? 0.3 : 1,
                          cursor: off ? 'not-allowed' : 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          background: selected
                            ? 'var(--hj-accent-fill)'
                            : c.saturday && c.inMonth
                              ? 'color-mix(in srgb, var(--hj-danger) 7%, transparent)'
                              : undefined,
                          color: tone,
                          boxShadow:
                            isToday && !selected
                              ? 'inset 0 0 0 1.5px var(--hj-hydro)'
                              : c.ad === focus && !selected
                                ? 'inset 0 0 0 1px var(--hj-line-strong)'
                                : undefined,
                        }}
                      >
                        <Text component="span" fw={selected || isToday ? 800 : 600} fz={15} lh={1} className="num" mt={-8} c="inherit">
                          {big}
                        </Text>
                        <Text
                          component="span"
                          className="mono"
                          fz={10}
                          lh={1}
                          c={selected ? 'inherit' : 'dimmed'}
                          style={{ position: 'absolute', right: 4, bottom: 3 }}
                        >
                          {corner}
                        </Text>
                        {hol ? (
                          <span
                            aria-hidden
                            style={{
                              position: 'absolute',
                              left: 5,
                              bottom: 5,
                              width: 5,
                              height: 5,
                              borderRadius: 999,
                              background: selected ? 'var(--hj-on-hydro)' : 'var(--hj-warn)',
                            }}
                          />
                        ) : null}
                      </UnstyledButton>
                    );
                    return hol ? (
                      <Tooltip key={c.ad} label={hol} withinPortal={false}>
                        {cell}
                      </Tooltip>
                    ) : (
                      cell
                    );
                  })}
                </div>
              ))}
            </div>
          )}

          <TextInput
            mt={10}
            size="xs"
            placeholder={ad ? 'Type a date, e.g. 2026-10-14 (or 2083-06-28 BS)' : 'Type a date, e.g. 2083-06-28 (or 2026-10-14 AD)'}
            value={typed}
            error={typedErr}
            onChange={(e) => {
              setTyped(e.currentTarget.value);
              setTypedErr(null);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                commitTyped(true);
              }
            }}
            onBlur={() => {
              if (opened) commitTyped();
            }}
            aria-label={ad ? 'Type a date (English, or add BS)' : 'Type a date (Nepali, or add AD)'}
            classNames={{ input: 'mono' }}
            {...OWN_ESCAPE}
          />
          <Group justify="space-between" mt={10} wrap="nowrap" gap="xs">
            <Text size="xs" c="dimmed" lh={1.3}>
              {!ad && isProjectedBsMonth(view.year, view.month)
                ? 'Projected month: may shift when the official calendar is published'
                : value
                  ? ad
                    ? `${fmtAd(value)} in the Nepali calendar`
                    : `${fmtGregorian(value)} in the Gregorian calendar`
                  : 'Saturdays in red, holidays dotted'}
            </Text>
            <Button size="compact-xs" variant="light" disabled={!inBounds(today)} onClick={() => pick(today)} {...OWN_ESCAPE}>
              Today
            </Button>
          </Group>
        </Popover.Dropdown>
      </Popover>
    </Box>
  );
}

/** Kept so existing pages compile; same component. */
export const BsDatePicker = DateField;

/**
 * Payroll and statutory periods follow the Nepali fiscal calendar, so months are picked by their official
 * (English-transliterated) names, e.g. "Ashwin 2083".
 */
export function BsMonthPicker({ value, onChange, label }) {
  const r = supportedBsYears();
  const years = [];
  for (let y = r.max; y >= r.min; y--) years.push(String(y));
  const months = BS_MONTH_NAMES_EN.map((m, i) => ({ value: String(i + 1), label: m }));
  return (
    <Group gap="xs" align="flex-end">
      <Select
        label={label}
        aria-label={label ? undefined : 'Month'}
        data={months}
        value={String(value.month)}
        onChange={(v) => v && onChange({ ...value, month: Number(v) })}
        allowDeselect={false}
        w={140}
      />
      <Select
        aria-label="Year"
        data={years}
        value={String(value.year)}
        onChange={(v) => v && onChange({ ...value, year: Number(v) })}
        allowDeselect={false}
        searchable
        w={100}
      />
    </Group>
  );
}
