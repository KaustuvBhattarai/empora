import {
  Checkbox,
  createTheme,
  defaultVariantColorsResolver,
  Indicator,
  Pagination,
  parseThemeColor,
  Radio,
  rem,
  SegmentedControl,
  Stepper,
  Tabs,
  Timeline,
} from '@mantine/core';

/**
 * Hajiri's design tokens, aligned with the CoreValley brand (docs/audit/02-corevalley-brand.md §4).
 *
 * - One accent: hydro green marks the primary action, focus, selection and success. Never a large fill behind text.
 * - Neutral first: hierarchy comes from surface steps and hairlines. One shadow, for overlays only.
 * - Contrast on every pair in both schemes: text ≥ 4.5:1, body ≥ 7:1, control boundaries ≥ 3:1 (02 §4.7).
 * - One token system: this theme plus the `--hj-*` role variables that `cssVariablesResolver` emits per scheme.
 *   Pages use Mantine props and these variables, never hex values.
 */

// brand: the CoreValley hydro ramp. Index 4 is Hydro #4ADE80 (the dark-scheme primary, because Mantine always uses
// shade 4 for dark text); 7 and 8 are the live site's light action greens #007F3D and #006E33.
const hydro = ['#F0FDF4', '#D6FBE5', '#A7F3CB', '#6EE7A8', '#4ADE80', '#22C55E', '#16A34A', '#007F3D', '#006E33', '#14532D'];
// gray: the Glacier neutrals of the light theme. 3 is the decorative hairline, 4 the control boundary (≥ 3:1).
const glacier = ['#EDF1F4', '#E5EAEE', '#E1E5E8', '#D3D8DC', '#838A90', '#70777D', '#636A71', '#474E55', '#2B3138', '#11171D'];
// dark: CoreValley carbon (surfaces) and ink (text), unchanged.
const carbon = ['#E8ECEF', '#C2C8CF', '#9AA2AD', '#868D9A', '#333944', '#232B38', '#181E29', '#0B0F17', '#080C13', '#05080D'];
// Semantic ramps CoreValley's own status colours come from. Warning 7 is the live site's --warn so it passes on tints.
const danger = ['#FEF2F2', '#FEE2E2', '#FECACA', '#FCA5A5', '#F87171', '#EF4444', '#DC2626', '#B91C1C', '#991B1B', '#7F1D1D'];
const warning = ['#FFFBEB', '#FEF3C7', '#FDE68A', '#FCD34D', '#FBBF24', '#F59E0B', '#D97706', '#9D5E00', '#92400E', '#78350F'];
const info = ['#F0F9FF', '#E0F2FE', '#BAE6FD', '#7DD3FC', '#38BDF8', '#0EA5E9', '#0284C7', '#0369A1', '#075985', '#0C4A6E'];

/** The five status tones (02 §4.4). StatusBadge, StatStrip dots and alerts use only these. */
export const TONES = {
  success: 'brand',
  warning: 'orange',
  danger: 'red',
  info: 'blue',
  neutral: 'gray',
};

/**
 * Mantine picks the text colour of a filled variant once, from the light primary shade, so dark-scheme buttons got
 * white text on #4ADE80 (1.74:1). Hand it to a per-scheme variable instead: white in light, carbon in dark.
 */
function variantColorResolver(input) {
  const result = defaultVariantColorsResolver(input);
  if (input.variant !== 'filled') return result;
  const parsed = parseThemeColor({ color: input.color || input.theme.primaryColor, theme: input.theme });
  if (!parsed.isThemeColor || parsed.shade !== undefined) return result;
  return { ...result, color: 'var(--hj-on-filled)' };
}

// Devanagari (Nepali names, BS month names) has no glyphs in Inter, so it falls through to Noto Sans Devanagari, which
// is self-hosted and split by unicode-range: its file downloads only when Devanagari text is on screen (02 §4.2).
const sans =
  '"Inter Variable", "Noto Sans Devanagari Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
const mono =
  '"JetBrains Mono Variable", "JetBrains Mono", "Noto Sans Devanagari Variable", ui-monospace, SFMono-Regular, Menlo, monospace';

/** Components that compute a contrast colour in JS (from the light shade) get the per-scheme variable instead. */
const onFilled = 'var(--hj-on-filled)';

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: { light: 7, dark: 4 },
  autoContrast: true,
  variantColorResolver,
  colors: {
    brand: hydro,
    green: hydro,
    // Retired hues (teal, lime) were used for "approved" and "done"; they now read as success, which passes AA.
    teal: hydro,
    lime: hydro,
    gray: glacier,
    dark: carbon,
    red: danger,
    orange: warning,
    yellow: warning,
    blue: info,
  },
  white: '#FFFFFF',
  black: '#11171D',
  fontFamily: sans,
  fontFamilyMonospace: mono,
  fontSmoothing: true,
  headings: {
    fontFamily: sans,
    fontWeight: '600',
    textWrap: 'pretty',
    sizes: {
      h1: { fontSize: rem(24), lineHeight: '1.25' },
      h2: { fontSize: rem(20), lineHeight: '1.3' },
      h3: { fontSize: rem(16), lineHeight: '1.4' },
      h4: { fontSize: rem(14), lineHeight: '1.4' },
      h5: { fontSize: rem(13), lineHeight: '1.4' },
      h6: { fontSize: rem(12), lineHeight: '1.4' },
    },
  },
  fontSizes: { xs: rem(12), sm: rem(13), md: rem(14), lg: rem(16), xl: rem(18) },
  lineHeights: { xs: '1.4', sm: '1.45', md: '1.5', lg: '1.5', xl: '1.45' },
  spacing: { xs: rem(8), sm: rem(12), md: rem(16), lg: rem(24), xl: rem(32) },
  // One radius policy (02 §4.9): 8 px controls (md, the default), 12 px containers (lg), 4/6 for nested parts.
  radius: { xs: rem(4), sm: rem(6), md: rem(8), lg: rem(12), xl: rem(16) },
  defaultRadius: 'md',
  // No shadow on in-flow content; one float shadow for overlays (02 §4.10).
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
    Button: { defaultProps: { fw: 600 } },
    Paper: { defaultProps: { radius: 'lg', shadow: 'none' } },
    Card: { defaultProps: { radius: 'lg', shadow: 'none' } },
    Modal: {
      defaultProps: { radius: 'lg', shadow: 'lg', overlayProps: { color: '#05080D', backgroundOpacity: 0.5, blur: 0 } },
    },
    Drawer: { defaultProps: { overlayProps: { color: '#05080D', backgroundOpacity: 0.5, blur: 0 } } },
    Popover: { defaultProps: { radius: 'lg', shadow: 'md' } },
    Menu: { defaultProps: { radius: 'lg', shadow: 'md' } },
    Combobox: { defaultProps: { radius: 'lg', shadow: 'md' } },
    HoverCard: { defaultProps: { radius: 'lg', shadow: 'md' } },
    Notification: { defaultProps: { radius: 'lg' } },
    Badge: { defaultProps: { variant: 'light', radius: 'xl', tt: 'none', fw: 500 } },
    ThemeIcon: { defaultProps: { radius: 'md' } },
    Tooltip: { defaultProps: { radius: 'sm', withArrow: false, openDelay: 250, multiline: true } },
    Table: { defaultProps: { fz: 'sm', highlightOnHover: true, verticalSpacing: rem(10), horizontalSpacing: 'sm' } },
    Tabs: Tabs.extend({ vars: () => ({ root: { '--tabs-text-color': onFilled } }) }),
    Checkbox: Checkbox.extend({ defaultProps: { radius: 'xs', iconColor: onFilled } }),
    Radio: Radio.extend({ defaultProps: { iconColor: onFilled } }),
    Pagination: Pagination.extend({ vars: () => ({ root: { '--pagination-active-color': onFilled } }) }),
    Stepper: Stepper.extend({ vars: () => ({ root: { '--stepper-icon-color': onFilled } }) }),
    Timeline: Timeline.extend({ vars: () => ({ root: { '--tl-icon-color': onFilled } }) }),
    Indicator: Indicator.extend({ vars: () => ({ root: { '--indicator-text-color': onFilled } }) }),
    SegmentedControl: SegmentedControl.extend({
      vars: (_theme, props) => ({ root: props.color ? { '--sc-label-color': onFilled } : {} }),
    }),
  },
});

/**
 * Role variables per colour scheme (02 §4.5, §4.10). Surfaces: canvas behind panels, panel, overlay, sunken band.
 * Lines: decorative hairlines and the control boundary (≥ 3:1). Text tones for status words.
 */
export function cssVariablesResolver() {
  return {
    variables: {
      '--hj-mono': mono,
      '--hj-radius-control': rem(8),
      '--hj-radius-container': rem(12),
      '--hj-header-h': rem(56),
      '--hj-nav-w': rem(256),
      '--hj-ease': 'cubic-bezier(0.2, 0, 0.2, 1)',
      // Older names still used by some pages; they follow the role variables above.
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
      '--hj-canvas': '#F8FAFD',
      '--hj-surface': '#FFFFFF',
      '--hj-raised': '#FFFFFF',
      '--hj-sunken': '#EDF1F4',
      '--hj-hover': '#EDF1F4',
      '--hj-line': '#D3D8DC',
      '--hj-line-soft': '#E1E5E8',
      '--hj-line-strong': '#838A90',
      '--hj-muted': '#636A71',
      '--hj-text-2': '#474E55',
      '--hj-selected': 'rgba(0, 127, 61, 0.08)',
      '--hj-on-filled': '#FFFFFF',
      '--hj-accent': '#007F3D',
      '--hj-accent-text': '#006E33',
      '--hj-success-text': 'var(--mantine-color-brand-text)',
      '--hj-warning-text': 'var(--mantine-color-orange-text)',
      '--hj-danger-text': 'var(--mantine-color-red-text)',
      '--hj-info-text': 'var(--mantine-color-blue-text)',
      '--hj-neutral-text': '#636A71',
      '--hj-shadow-float': '0 0 0 1px rgba(17, 23, 29, 0.06), 0 12px 32px -12px rgba(17, 23, 29, 0.22)',
      '--mantine-color-error': 'var(--mantine-color-red-7)',
      '--mantine-color-success': 'var(--mantine-color-brand-7)',
      '--mantine-color-body': '#FFFFFF',
    },
    dark: {
      '--hj-canvas': '#05080D',
      '--hj-surface': '#0B0F17',
      '--hj-raised': '#11161F',
      '--hj-sunken': '#080C13',
      '--hj-hover': '#181E29',
      '--hj-line': 'rgba(232, 236, 239, 0.12)',
      '--hj-line-soft': 'rgba(232, 236, 239, 0.07)',
      '--hj-line-strong': '#656D76',
      '--hj-muted': '#9AA2AD',
      '--hj-text-2': '#C2C8CF',
      '--hj-selected': 'rgba(74, 222, 128, 0.10)',
      '--hj-on-filled': '#05080D',
      '--hj-accent': '#4ADE80',
      '--hj-accent-text': '#4ADE80',
      '--hj-success-text': 'var(--mantine-color-brand-4)',
      '--hj-warning-text': 'var(--mantine-color-orange-4)',
      '--hj-danger-text': 'var(--mantine-color-red-4)',
      '--hj-info-text': 'var(--mantine-color-blue-4)',
      '--hj-neutral-text': '#9AA2AD',
      '--hj-shadow-float': '0 0 0 1px rgba(232, 236, 239, 0.08), 0 16px 40px -12px rgba(0, 0, 0, 0.65)',
      '--mantine-color-error': 'var(--mantine-color-red-4)',
      '--mantine-color-success': 'var(--mantine-color-brand-4)',
      '--mantine-color-default-border': '#656D76',
    },
  };
}
