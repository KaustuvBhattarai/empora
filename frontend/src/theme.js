import { Badge, Checkbox, createTheme, Indicator, Pagination, Radio, rem, SegmentedControl, Stepper, Tabs, Timeline } from '@mantine/core';

/**
 * How a dialog comes and goes: it rises a little as it fades in on a wide screen, and slides up from the foot of a
 * phone as a sheet (styles.css sets --hj-sheet-from to 100% there and docks the dialog to the bottom edge).
 */
/**
 * A dialog's title bar is a <header> inside the dialog's <section role="dialog">. A role on the section takes away
 * what would otherwise make the header part of it, so assistive technology (and axe) read it as a second banner
 * beside the app's toolbar. It is only the dialog's title and close button: no landmark.
 */
const DIALOG_HEADER = { role: 'none' };

const SHEET = {
  in: { opacity: 1, transform: 'translateY(0)' },
  out: { opacity: 0, transform: 'translateY(var(--hj-sheet-from, 14px))' },
  transitionProperty: 'opacity, transform',
};

/**
 * Empora's design tokens (docs/design-system.md). The visual language follows Apple's Human Interface Guidelines:
 * system colours, the system type scale, capsule controls, and glass for the navigation layer only.
 *
 * - Colour means something. One accent marks the primary action, focus and selection. Green, orange and red are
 *   status colours and nothing else. Categories are neutral.
 * - Glass floats, content rests: the sidebar, the toolbar and overlays are glass over the wallpaper; pages are solid
 *   cards on a grouped background (HIG, Materials: "Don't use Liquid Glass in the content layer").
 * - Contrast holds in every scheme: text ≥ 4.5:1 on its surface, control boundaries ≥ 3:1.
 * - One token system: this theme plus the `--hj-*` role variables that `cssVariablesResolver` emits per scheme.
 *   Pages use Mantine props and these variables, never hex values.
 *
 * The CoreValley logo keeps its own colours (components/Brand.jsx); the brand greens are not part of the palette.
 */

/**
 * Apple system colours as 10-step ramps (HIG, Color, specifications). In each ramp:
 *   5 = the system colour (light appearance): dots, icons, chart marks, tinted fills
 *   6 = Apple's increased-contrast colour: the fill behind white text (≥ 4.5:1)
 *   7 = text on white and on the grouped background; 8 and 9 darker still
 *   4 = the increased-contrast colour of the dark appearance: text on dark surfaces
 * `tones` moves a text step a little further where a surface or a tint needs it (4.5:1 everywhere).
 *   0–3 = tints
 * `VIVID_DARK` holds the system colour of the dark appearance, used for dots and tinted fills in dark schemes.
 */
const RAMPS = {
  red: ['#FFF2F1', '#FFE6E3', '#FFCFCA', '#FEB7B4', '#FF6165', '#FF383C', '#E9152D', '#CD0B25', '#990B1A', '#6D020E'],
  orange: ['#FFF3EC', '#FEE8D9', '#FDD3B6', '#FDBC8F', '#FFA056', '#FF8D28', '#C55300', '#A94A0E', '#813401', '#582303'],
  yellow: ['#FDF6E1', '#FAECC5', '#F4DA95', '#E4CC5D', '#FEDF43', '#FFCC00', '#A16A00', '#8A5C0E', '#684301', '#482E04'],
  green: ['#E9FCEA', '#D4F8D7', '#AFEFB6', '#7FE88E', '#4AD968', '#34C759', '#008932', '#0F752D', '#01581D', '#043C14'],
  mint: ['#E7FBF7', '#D1F6EF', '#A9ECE0', '#7DE1D1', '#54DFCB', '#00C8B3', '#008575', '#117366', '#01564B', '#053B33'],
  teal: ['#E7FAFC', '#D0F5F8', '#A8EAF0', '#70E0EB', '#3BDDEC', '#00C3D0', '#008198', '#117083', '#015363', '#053944'],
  cyan: ['#E8F9FF', '#D2F4FF', '#A8E8FD', '#88D9F8', '#6DD9FF', '#00C0E8', '#007EAE', '#0F6C95', '#025172', '#04374E'],
  blue: ['#F0F7FF', '#E2EEFE', '#C6DFFE', '#A0D2FD', '#5CB8FF', '#0088FF', '#1E6EF4', '#0C5EDF', '#0043AC', '#032F77'],
  indigo: ['#F4F5FF', '#E9EBFE', '#D5DAFE', '#C3C7FD', '#A7AAFF', '#6155F5', '#564ADE', '#4C40D0', '#4331BE', '#310F9C'],
  purple: ['#FEF1FF', '#FCE3FF', '#F7CBFD', '#EFB2FD', '#EA8DFF', '#CB30E0', '#B02FC2', '#A827B9', '#840993', '#5D0168'],
  pink: ['#FFF2F2', '#FEE6E6', '#FDCFCF', '#FDB2D5', '#FF8AC4', '#FF2D55', '#E7124D', '#CB0742', '#970930', '#6C011E'],
  // Graphite: the neutral accent of macOS, for people who want no colour in the chrome.
  graphite: ['#F5F5F7', '#E8E8ED', '#D2D2D7', '#BCBCC2', '#AEAEB2', '#8E8E93', '#636366', '#545458', '#3A3A3C', '#242426'],
};
const VIVID_DARK = {
  red: '#FF4245',
  orange: '#FF9230',
  yellow: '#FFD600',
  green: '#30D158',
  mint: '#00DAC3',
  teal: '#00D2E0',
  cyan: '#3CD3FE',
  blue: '#0091FF',
  indigo: '#6D7CFF',
  purple: '#DB34F2',
  pink: '#FF375F',
  graphite: '#98989D',
};

// gray: Apple's system grays for the light appearance, lightest first. 5 is systemGray; 6 is the text-safe gray
// (≥ 4.5:1 on white and on the grouped background); 1 is the grouped background itself.
const gray = ['#F9F9FB', '#F2F2F7', '#E5E5EA', '#D1D1D6', '#C7C7CC', '#8E8E93', '#6C6C70', '#48484A', '#2C2C2E', '#1C1C1E'];
// dark: Apple's elevated dark surfaces (7 page, 6 card, 5 raised) and the text steps above them (0 text, 2 secondary).
const dark = ['#F5F5F7', '#D1D1D6', '#AEAEB2', '#8E8E93', '#545458', '#3A3A3C', '#2C2C2E', '#1C1C1E', '#141416', '#000000'];

/** The accent colours a person can choose (My profile, Appearance). The first is the default. */
export const ACCENTS = [
  { value: 'blue', label: 'Blue' },
  { value: 'indigo', label: 'Indigo' },
  { value: 'purple', label: 'Purple' },
  { value: 'pink', label: 'Pink' },
  { value: 'red', label: 'Red' },
  { value: 'orange', label: 'Orange' },
  { value: 'teal', label: 'Teal' },
  { value: 'graphite', label: 'Graphite' },
];
export const DEFAULT_ACCENT = 'blue';

/** The swatch of an accent (its system colour), for the picker. */
export function accentSwatch(name) {
  return (RAMPS[name] ?? RAMPS[DEFAULT_ACCENT])[5];
}

const BADGE_HUES = new Set([
  'brand',
  'blue',
  'indigo',
  'violet',
  'grape',
  'pink',
  'red',
  'orange',
  'yellow',
  'green',
  'lime',
  'teal',
  'cyan',
]);

/** The colour name of a tag, or 'gray' for none of ours ("gray.3", a CSS colour). No colour means the accent. */
function badgeHue(color) {
  const name = String(color ?? 'brand').split('.')[0];
  return BADGE_HUES.has(name) ? name : 'gray';
}

/**
 * The form a tag (Mantine Badge) takes; styles.css, "tags", draws each. A number is a `count`: a small filled circle.
 * A filled tag stays `solid`. A gray one is a neutral `tag`. Any other colour is a `status`: a dot in that colour and
 * a word, never a pill of colour. `data-form` on the Badge picks the form outright (a neutral status, for example).
 */
export function badgeForm(props) {
  if (props['data-form']) return props['data-form'];
  const c = props.children;
  if (typeof c === 'number' || (typeof c === 'string' && /^\s*\d{1,6}\+?\s*$/.test(c))) return 'count';
  if (props.variant === 'filled' || props.variant === 'white' || props.variant === 'gradient') return 'solid';
  return badgeHue(props.color) === 'gray' ? 'tag' : 'status';
}

function badgeVars(props) {
  const hue = badgeHue(props.color);
  if (hue === 'gray')
    return { '--hj-badge-dot': 'var(--hj-dot-gray)', '--hj-badge-fill': 'var(--hj-count-bg)', '--hj-badge-on': 'var(--hj-count-fg)' };
  return {
    '--hj-badge-dot': `var(--hj-dot-${hue})`,
    '--hj-badge-fill': `var(--mantine-color-${hue}-filled)`,
    '--hj-badge-on': 'var(--hj-on-filled)',
  };
}

/** The five status tones. StatusBadge, stat dots and alerts use only these. */
export const TONES = {
  success: 'green',
  warning: 'orange',
  danger: 'red',
  info: 'blue',
  neutral: 'gray',
};

/**
 * The typeface. Inter (bundled, with its optical-size axis) is first, so the app looks the same on Windows, Linux,
 * Android and Chrome on a Mac; a name such as -apple-system first would let a Linux font configuration swap in an
 * unrelated font. Safari on Apple devices switches to San Francisco, the system font (styles.css, "typeface").
 * Devanagari (Nepali names, BS month names) falls through to Noto Sans Devanagari, which is self-hosted and split by
 * unicode-range: its file downloads only when Devanagari text is on screen.
 */
const sans = '"Inter Variable", "Noto Sans Devanagari Variable", Inter, "Segoe UI", Roboto, "Helvetica Neue", sans-serif';
const mono = '"JetBrains Mono Variable", "JetBrains Mono", "Noto Sans Devanagari Variable", ui-monospace, SFMono-Regular, Menlo, monospace';
/**
 * The display face: Michroma, the face of the Empora name, set in small spaced capitals for the footer of the sign-in
 * screens. Everything else, the sign-in titles included, is set in `sans`.
 */
const display = `Michroma, ${sans}`;

/** Components that compute a contrast colour in JS get the role variable instead (white on every accent fill). */
const onFilled = 'var(--hj-on-filled)';

/** The theme for one accent colour. `brand` is the accent's ramp, so `color="brand"` follows the person's choice. */
export function createEmporaTheme(accent = DEFAULT_ACCENT) {
  const name = RAMPS[accent] ? accent : DEFAULT_ACCENT;
  return createTheme({
    primaryColor: 'brand',
    primaryShade: { light: 6, dark: 6 },
    autoContrast: true,
    colors: {
      brand: RAMPS[name],
      blue: RAMPS.blue,
      indigo: RAMPS.indigo,
      violet: RAMPS.purple,
      grape: RAMPS.purple,
      pink: RAMPS.pink,
      red: RAMPS.red,
      orange: RAMPS.orange,
      yellow: RAMPS.yellow,
      green: RAMPS.green,
      lime: RAMPS.green,
      teal: RAMPS.teal,
      cyan: RAMPS.cyan,
      gray,
      dark,
    },
    other: { accent: name, vividDark: { ...VIVID_DARK, brand: VIVID_DARK[name] }, graphite: RAMPS.graphite },
    white: '#FFFFFF',
    black: '#1D1D1F',
    fontFamily: sans,
    fontFamilyMonospace: mono,
    fontSmoothing: true,
    headings: {
      fontFamily: sans,
      fontWeight: '700',
      textWrap: 'balance',
      sizes: {
        h1: { fontSize: rem(28), lineHeight: '1.2', fontWeight: '700' },
        h2: { fontSize: rem(22), lineHeight: '1.25', fontWeight: '700' },
        h3: { fontSize: rem(17), lineHeight: '1.3', fontWeight: '600' },
        h4: { fontSize: rem(15), lineHeight: '1.35', fontWeight: '600' },
        h5: { fontSize: rem(13), lineHeight: '1.4', fontWeight: '600' },
        h6: { fontSize: rem(12), lineHeight: '1.35', fontWeight: '600' },
      },
    },
    // Apple's text styles: caption 12, footnote 13, the app's body 14, headline 17, title-3 20.
    fontSizes: { xs: rem(12), sm: rem(13), md: rem(14), lg: rem(17), xl: rem(20) },
    lineHeights: { xs: '1.35', sm: '1.4', md: '1.45', lg: '1.35', xl: '1.3' },
    spacing: { xs: rem(8), sm: rem(12), md: rem(16), lg: rem(24), xl: rem(32) },
    // Concentric shapes: 8 for small parts inside a control, 12 for controls, 20 for cards, 28 for panes and sheets.
    // Buttons, chips and toolbar items are capsules (radius xl on a control height is a full capsule).
    radius: { xs: rem(6), sm: rem(8), md: rem(12), lg: rem(20), xl: rem(28) },
    defaultRadius: 'md',
    // Content does not cast shadows; only the floating layer (glass, overlays) does.
    shadows: {
      xs: 'none',
      sm: 'none',
      md: 'var(--hj-shadow-float)',
      lg: 'var(--hj-shadow-float)',
      xl: 'var(--hj-shadow-float)',
    },
    focusRing: 'auto',
    respectReducedMotion: true,
    cursorType: 'pointer',
    components: {
      Button: { defaultProps: { radius: 'xl' } },
      ActionIcon: { defaultProps: { radius: 'xl' } },
      // Every close button is named (UX-003): a dialog's "×" was announced as just "button".
      CloseButton: { defaultProps: { radius: 'xl', 'aria-label': 'Close' } },
      Paper: { defaultProps: { radius: 'lg', shadow: 'none' } },
      Card: { defaultProps: { radius: 'lg', shadow: 'none' } },
      // A choice not made yet reads as a prompt, never as an empty box.
      Select: { defaultProps: { placeholder: 'Select' } },
      Modal: {
        defaultProps: {
          radius: 'xl',
          shadow: 'lg',
          centered: true,
          overlayProps: { color: '#000000', backgroundOpacity: 0.4 },
          closeButtonProps: { 'aria-label': 'Close' },
          transitionProps: { transition: SHEET, duration: 260, timingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)' },
          attributes: { header: DIALOG_HEADER },
        },
      },
      Drawer: {
        defaultProps: {
          overlayProps: { color: '#000000', backgroundOpacity: 0.4 },
          closeButtonProps: { 'aria-label': 'Close' },
          attributes: { header: DIALOG_HEADER },
        },
      },
      Popover: { defaultProps: { radius: 'lg', shadow: 'md' } },
      Menu: { defaultProps: { radius: 'lg', shadow: 'md' } },
      Combobox: { defaultProps: { radius: 'lg', shadow: 'md' } },
      HoverCard: { defaultProps: { radius: 'lg', shadow: 'md' } },
      Notification: { defaultProps: { radius: 'lg' } },
      Alert: { defaultProps: { radius: 'lg' } },
      Badge: Badge.extend({
        defaultProps: { variant: 'light', radius: 'xs', tt: 'none', fw: 500 },
        classNames: (_theme, props) => ({ root: `hj-badge-${badgeForm(props)}` }),
        vars: (_theme, props) => ({ root: badgeVars(props) }),
      }),
      Chip: { defaultProps: { radius: 'xl' } },
      ThemeIcon: { defaultProps: { radius: 'md' } },
      Avatar: { defaultProps: { radius: 'xl' } },
      Tooltip: { defaultProps: { radius: 'sm', withArrow: false, openDelay: 250, multiline: true } },
      Table: { defaultProps: { fz: 'sm', highlightOnHover: true, verticalSpacing: rem(11), horizontalSpacing: 'sm' } },
      SegmentedControl: SegmentedControl.extend({
        defaultProps: { radius: 'xl' },
        vars: (_theme, props) => ({ root: props.color ? { '--sc-label-color': onFilled } : {} }),
      }),
      Tabs: Tabs.extend({ vars: () => ({ root: { '--tabs-text-color': onFilled } }) }),
      Checkbox: Checkbox.extend({ defaultProps: { radius: 'xs', iconColor: onFilled } }),
      Radio: Radio.extend({ defaultProps: { iconColor: onFilled } }),
      Pagination: Pagination.extend({ defaultProps: { radius: 'xl' }, vars: () => ({ root: { '--pagination-active-color': onFilled } }) }),
      Stepper: Stepper.extend({ vars: () => ({ root: { '--stepper-icon-color': onFilled } }) }),
      Timeline: Timeline.extend({ vars: () => ({ root: { '--tl-icon-color': onFilled } }) }),
      Indicator: Indicator.extend({ vars: () => ({ root: { '--indicator-text-color': onFilled } }) }),
    },
  });
}

/** The default theme (blue accent). main.jsx builds the theme for the person's chosen accent. */
export const theme = createEmporaTheme();

function rgba(hex, alpha) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

// Contrast arithmetic (WCAG 2.x), for the text steps that are worked out here instead of picked by eye.
function toRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function luminance(rgb) {
  const [r, g, b] = rgb.map((c) => c / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrastOf(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
/** `hex` at `alpha` over the opaque `surface`: the colour a tint really has there, as [r, g, b]. */
function over(hex, alpha, surface) {
  const s = toRgb(surface);
  return toRgb(hex).map((c, i) => c * alpha + s[i] * (1 - alpha));
}
/** What the computed steps aim for: 4.5:1 with room for the rounding of a blended colour. */
const READABLE = 4.6;
/**
 * `text`, moved toward `toward` in steps of 5% until it is readable on `ground` (an opaque [r, g, b]). Most colours
 * need no step; a few (red on a dark surface, any colour on its own tint) need one or two.
 */
function legible(text, toward, ground) {
  const from = toRgb(text);
  const to = toRgb(toward);
  for (let i = 0; i <= 20; i += 1) {
    const c = from.map((v, k) => Math.round(v + ((to[k] - v) * i) / 20));
    if (contrastOf(c, ground) >= READABLE) return `#${c.map((v) => v.toString(16).padStart(2, '0')).join('')}`.toUpperCase();
  }
  return toward;
}

const HUES = ['brand', 'blue', 'indigo', 'violet', 'grape', 'pink', 'red', 'orange', 'yellow', 'green', 'lime', 'teal', 'cyan'];
const VIVID_KEY = { violet: 'purple', grape: 'purple', lime: 'green' };
/**
 * The surface on which coloured text is hardest to read: in the light scheme the darkest one (the page behind the
 * cards, a hovered row), in the dark scheme the lightest (a hovered row, a band inside a card).
 */
const HARDEST = { light: '#F2F2F7', dark: '#3A3A3C' };
/** How strong a tint is: at rest, under the pointer, and under the pointer of an outlined control. */
const TINT = { light: [0.13, 0.2, 0.08], dark: [0.16, 0.24, 0.1] };
/** Secondary text and the card it is most often read on. */
const DIMMED = { light: '#6C6C70', dark: '#AEAEB2' };
const CARD = { light: '#FFFFFF', dark: '#2C2C2E' };

/**
 * `text` moved toward `toward` until it is readable on every one of `grounds` (opaque [r, g, b] each): the tertiary
 * text step, which sits on cards, the page, bands, gray fills and selected rows.
 */
function legibleOnAll(text, toward, grounds) {
  const from = toRgb(text);
  const to = toRgb(toward);
  for (let i = 0; i <= 20; i += 1) {
    const c = from.map((v, k) => Math.round(v + ((to[k] - v) * i) / 20));
    if (grounds.every((g) => contrastOf(c, g) >= READABLE))
      return `#${c.map((v) => v.toString(16).padStart(2, '0')).join('')}`.toUpperCase();
  }
  return toward;
}

/** The tint of a selected card or row: as strong as it can be while secondary text on it stays readable. */
function selectionTint(mark, scheme) {
  for (let pct = scheme === 'light' ? 12 : 22; pct > 6; pct -= 1) {
    if (contrastOf(toRgb(DIMMED[scheme]), over(mark, pct / 100, CARD[scheme])) >= READABLE) return rgba(mark, pct / 100);
  }
  return rgba(mark, 0.06);
}

/** Every opaque surface of a scheme that text sits on (theme.test.js SURFACES). */
const TEXT_GROUNDS = {
  light: ['#FFFFFF', '#F2F2F7', '#F7F7FA'],
  dark: ['#2C2C2E', '#1C1C1E', '#323234', '#3A3A3C', '#000000'],
};

/**
 * Tertiary text (captions, menu group headings, the "planned" tag, placeholders): Apple's gray where it reads, darker
 * in light and lighter in dark until it holds 4.5:1 on every surface of the scheme and on a selected row for this
 * accent (UX-009: it was #8E8E93 everywhere, 3.0:1 on the page and 2.7:1 on a selected row in dark). It never becomes
 * more prominent than secondary text: where it would, it is the secondary colour.
 */
export function tertiaryText(scheme, selectedMark) {
  const light = scheme === 'light';
  const grounds = TEXT_GROUNDS[scheme].map(toRgb);
  if (selectedMark) grounds.push(over(selectedMark, (light ? 12 : 22) / 100, CARD[scheme]));
  const c = legibleOnAll('#8E8E93', light ? '#1D1D1F' : '#FFFFFF', grounds);
  const prominence = (hex) => contrastOf(toRgb(hex), toRgb(CARD[scheme]));
  return prominence(c) > prominence(DIMMED[scheme]) ? DIMMED[scheme] : c;
}

/**
 * One colour's parts in one scheme. `mark` is the system colour (dots, tints). `text` is the colour as text on any
 * surface of the scheme. `tintText` is the text of a tinted control and `outlineText` of an outlined one: each holds
 * 4.5:1 on its own tint, under the pointer, on the hardest surface, for every accent a person can choose.
 */
export function tones(t, name, scheme) {
  const ramp = t.colors[name];
  const light = scheme === 'light';
  const mark = light ? ramp[5] : (t.other.vividDark[VIVID_KEY[name] ?? name] ?? ramp[5]);
  const toward = light ? ramp[9] : '#FFFFFF';
  const ground = HARDEST[scheme];
  const [rest, hover, outlineHover] = TINT[scheme];
  const text = legible(light ? ramp[7] : ramp[4], toward, toRgb(ground));
  return {
    mark,
    text,
    tint: rgba(mark, rest),
    tintHover: rgba(mark, hover),
    tintText: legible(text, toward, over(mark, hover, ground)),
    outlineHover: rgba(mark, outlineHover),
    outlineText: legible(text, toward, over(mark, outlineHover, ground)),
  };
}

/**
 * Mantine derives each colour's variants from one shade. Apple's colours need more: the system colour for tints and
 * marks, the increased-contrast colour behind white text, and text steps that stay readable (`tones`). Set per scheme.
 */
function variantVariables(t, scheme) {
  const out = {};
  for (const name of HUES) {
    const ramp = t.colors[name];
    const c = tones(t, name, scheme);
    const p = `--mantine-color-${name}`;
    // The mark of a status (a dot): the system colour itself.
    out[`--hj-dot-${name}`] = c.mark;
    out[`${p}-filled`] = ramp[6];
    out[`${p}-filled-hover`] = scheme === 'light' ? ramp[7] : ramp[5];
    out[`${p}-light`] = c.tint;
    out[`${p}-light-hover`] = c.tintHover;
    out[`${p}-light-color`] = c.tintText;
    out[`${p}-outline`] = c.outlineText;
    out[`${p}-outline-hover`] = c.outlineHover;
    out[`${p}-text`] = c.text;
  }
  out['--hj-dot-gray'] = '#8E8E93';
  return out;
}

/**
 * Role variables per colour scheme. Surfaces: the grouped page background (canvas), cards (surface), overlays
 * (raised), bands inside a card (sunken). Lines: hairlines and the control boundary (≥ 3:1). Text tones for status
 * words. Glass materials for the navigation layer. The pitch-black scheme (data-hj-dark="black") and the wallpapers
 * override some of these in styles.css.
 */
export function cssVariablesResolver(t) {
  const brand = t.colors.brand;
  const vividDark = t.other.vividDark.brand;
  // Coloured text per scheme (`tones`): the accent and the status words.
  const text = (name, scheme) => tones(t, name, scheme).text;
  return {
    variables: {
      '--hj-mono': mono,
      '--hj-display': display,
      '--hj-radius-control': rem(12),
      '--hj-radius-container': rem(20),
      '--hj-radius-pane': rem(28),
      '--hj-gap': rem(12),
      '--hj-toolbar-h': rem(44),
      '--hj-header-h': rem(68),
      '--hj-nav-w': rem(264),
      '--hj-ease': 'cubic-bezier(0.32, 0.72, 0, 1)',
      '--hj-ease-out': 'cubic-bezier(0.22, 1, 0.36, 1)',
      '--hj-on-filled': '#FFFFFF',
      // Older names still used by some pages; they follow the role variables.
      '--hj-ok': 'var(--hj-success-text)',
      '--hj-warn': 'var(--hj-warning-text)',
      '--hj-bad': 'var(--hj-danger-text)',
      '--hj-info': 'var(--hj-info-text)',
      '--hj-idle': 'var(--hj-neutral-text)',
      '--hj-hydro': 'var(--hj-accent)',
      '--hj-hydro-soft': 'var(--hj-selected)',
      '--hj-on-hydro': 'var(--hj-on-filled)',
    },
    light: {
      ...variantVariables(t, 'light'),
      '--hj-canvas': '#F2F2F7',
      '--hj-surface': '#FFFFFF',
      '--hj-raised': '#FFFFFF',
      '--hj-sunken': '#F7F7FA',
      '--hj-hover': '#F2F2F7',
      '--hj-fill': 'rgba(120, 120, 128, 0.12)',
      '--hj-fill-strong': 'rgba(120, 120, 128, 0.2)',
      '--hj-fill-soft': 'rgba(120, 120, 128, 0.07)',
      '--hj-line': 'rgba(60, 60, 67, 0.16)',
      '--hj-line-soft': 'rgba(60, 60, 67, 0.09)',
      '--hj-line-strong': '#86868B',
      '--hj-muted': DIMMED.light,
      '--hj-text-2': '#3A3A3C',
      '--hj-text-3': tertiaryText('light', brand[5]),
      '--hj-selected': selectionTint(brand[5], 'light'),
      '--hj-accent': brand[5],
      '--hj-accent-fill': brand[6],
      '--hj-accent-text': text('brand', 'light'),
      '--hj-success': t.colors.green[5],
      '--hj-warning': t.colors.orange[5],
      '--hj-danger': t.colors.red[5],
      '--hj-success-text': text('green', 'light'),
      '--hj-warning-text': text('orange', 'light'),
      '--hj-danger-text': text('red', 'light'),
      '--hj-info-text': text('blue', 'light'),
      '--hj-neutral-text': '#6C6C70',
      '--hj-count-bg': '#6C6C70',
      '--hj-count-fg': '#FFFFFF',
      // Glass (HIG, Materials): the regular material for the sidebar and overlays, a thinner one for small controls.
      // Solid, not see-through and not live-blurred: a backdrop blur is recomputed on every keystroke and scroll
      // (typing in a dialog went from ~100 ms to one frame without it), and text behind a tint reads as clutter.
      '--hj-glass': '#FFFFFF',
      '--hj-glass-thick': '#FFFFFF',
      '--hj-glass-thin': '#FFFFFF',
      '--hj-glass-edge': 'rgba(255, 255, 255, 0.75)',
      '--hj-glass-line': 'rgba(60, 60, 67, 0.1)',
      '--hj-glass-filter': 'none',
      '--hj-shadow-float': '0 0 0 0.5px rgba(0, 0, 0, 0.06), 0 10px 30px -8px rgba(15, 23, 42, 0.16), 0 2px 6px rgba(15, 23, 42, 0.05)',
      '--hj-shadow-pane': '0 0 0 0.5px rgba(0, 0, 0, 0.05), 0 18px 48px -18px rgba(15, 23, 42, 0.18)',
      '--hj-shadow-card': '0 0 0 0.5px rgba(0, 0, 0, 0.05), 0 1px 2px rgba(15, 23, 42, 0.04), 0 12px 32px -16px rgba(15, 23, 42, 0.14)',
      '--hj-focus': rgba(brand[5], 0.32),
      '--mantine-color-text': '#1D1D1F',
      // Mantine paints cards, menus and dialogs in the body colour; the page behind them is --hj-canvas (styles.css).
      '--mantine-color-body': '#FFFFFF',
      '--mantine-color-dimmed': DIMMED.light,
      '--mantine-color-placeholder': tertiaryText('light', brand[5]),
      '--mantine-color-anchor': text('brand', 'light'),
      '--mantine-color-error': text('red', 'light'),
      '--mantine-color-success': text('green', 'light'),
      '--mantine-color-default': '#FFFFFF',
      '--mantine-color-default-hover': '#F2F2F7',
      '--mantine-color-default-color': '#1D1D1F',
      '--mantine-color-default-border': '#86868B',
      // Neutral tags and gray buttons read as Apple's fills, with secondary-label text.
      '--mantine-color-gray-light': 'rgba(120, 120, 128, 0.12)',
      '--mantine-color-gray-light-hover': 'rgba(120, 120, 128, 0.2)',
      '--mantine-color-gray-light-color': '#48484A',
      '--mantine-color-gray-outline': '#6C6C70',
      '--mantine-color-gray-text': '#6C6C70',
      '--mantine-color-gray-filled': '#6C6C70',
      '--mantine-color-gray-filled-hover': '#545458',
    },
    dark: {
      ...variantVariables(t, 'dark'),
      '--hj-canvas': '#1C1C1E',
      '--hj-surface': '#2C2C2E',
      '--hj-raised': '#3A3A3C',
      '--hj-sunken': '#323234',
      '--hj-hover': '#3A3A3C',
      '--hj-fill': 'rgba(120, 120, 128, 0.32)',
      '--hj-fill-strong': 'rgba(120, 120, 128, 0.44)',
      '--hj-fill-soft': 'rgba(120, 120, 128, 0.2)',
      '--hj-line': 'rgba(235, 235, 245, 0.16)',
      '--hj-line-soft': 'rgba(235, 235, 245, 0.09)',
      '--hj-line-strong': '#7C7C80',
      '--hj-muted': DIMMED.dark,
      '--hj-text-2': '#D1D1D6',
      '--hj-text-3': tertiaryText('dark', vividDark),
      '--hj-selected': selectionTint(vividDark, 'dark'),
      '--hj-accent': vividDark,
      '--hj-accent-fill': brand[6],
      '--hj-accent-text': text('brand', 'dark'),
      '--hj-success': t.other.vividDark.green,
      '--hj-warning': t.other.vividDark.orange,
      '--hj-danger': t.other.vividDark.red,
      '--hj-success-text': text('green', 'dark'),
      '--hj-warning-text': text('orange', 'dark'),
      '--hj-danger-text': text('red', 'dark'),
      '--hj-info-text': text('blue', 'dark'),
      '--hj-neutral-text': '#AEAEB2',
      '--hj-count-bg': '#AEAEB2',
      '--hj-count-fg': '#1C1C1E',
      '--hj-glass': '#2C2C2E',
      '--hj-glass-thick': '#2C2C2E',
      '--hj-glass-thin': '#2C2C2E',
      '--hj-glass-edge': 'rgba(255, 255, 255, 0.14)',
      '--hj-glass-line': 'rgba(0, 0, 0, 0.4)',
      '--hj-glass-filter': 'none',
      '--hj-shadow-float': '0 0 0 0.5px rgba(255, 255, 255, 0.1), 0 14px 36px -8px rgba(0, 0, 0, 0.6), 0 2px 6px rgba(0, 0, 0, 0.3)',
      '--hj-shadow-pane': '0 0 0 0.5px rgba(255, 255, 255, 0.08), 0 20px 48px -18px rgba(0, 0, 0, 0.7)',
      '--hj-shadow-card': '0 0 0 0.5px rgba(255, 255, 255, 0.07), 0 12px 32px -16px rgba(0, 0, 0, 0.55)',
      '--hj-focus': rgba(vividDark, 0.45),
      '--mantine-color-text': '#F5F5F7',
      '--mantine-color-body': '#2C2C2E',
      '--mantine-color-dimmed': DIMMED.dark,
      '--mantine-color-placeholder': tertiaryText('dark', vividDark),
      '--mantine-color-anchor': text('brand', 'dark'),
      '--mantine-color-error': text('red', 'dark'),
      '--mantine-color-success': text('green', 'dark'),
      '--mantine-color-default': '#2C2C2E',
      '--mantine-color-default-hover': '#3A3A3C',
      '--mantine-color-default-color': '#F5F5F7',
      '--mantine-color-default-border': '#7C7C80',
      '--mantine-color-gray-light': 'rgba(120, 120, 128, 0.3)',
      '--mantine-color-gray-light-hover': 'rgba(120, 120, 128, 0.42)',
      '--mantine-color-gray-light-color': '#D1D1D6',
      '--mantine-color-gray-outline': '#AEAEB2',
      '--mantine-color-gray-text': '#AEAEB2',
      '--mantine-color-gray-filled': '#636366',
      '--mantine-color-gray-filled-hover': '#7C7C80',
    },
  };
}
