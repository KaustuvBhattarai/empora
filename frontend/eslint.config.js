import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';

/*
 * Lint for the web app (`npm run lint`): JavaScript's recommended rules, the two rules of React hooks, and the rules of
 * the app's design language, so drift is caught when it is written instead of in an audit (UX-017, UX-018):
 *
 * - every date is picked in the Nepali calendar (components/BsDatePicker DateField), never a browser date input;
 * - Nepal time comes from lib/format (nptIso, nptDateOf, splitNpt, nptInstant, fmtTime, todayNpt), never from the
 *   device's clock or a copy of the +05:45 offset;
 * - pages take colours from the theme (theme.js, CSS variables, Mantine colour names), never hex values;
 * - pages never mute text or controls with opacity: the theme's secondary and tertiary text colours are computed to
 *   stay readable (4.5:1), opacity is not.
 */

const DATE_INPUT = {
  selector: "JSXAttribute[name.name='type'][value.value=/^(date|datetime-local|month|week)$/]",
  message: 'Use DateField from components/BsDatePicker: dates are picked in the Nepali calendar.',
};
const NEPAL_TIME = [
  {
    selector: "BinaryExpression[operator='*'][left.value=345]",
    message: "Use lib/format's Nepal-time helpers (NPT_OFFSET_MIN, nptIso, nptDateOf) instead of the offset itself.",
  },
  {
    selector: 'Literal[value=/\\+05:45/], TemplateElement[value.raw=/\\+05:45/]',
    message: "Use nptInstant(date, time) from lib/format to send a Nepal date and time.",
  },
  {
    selector:
      'CallExpression[callee.property.name=/^(getHours|getMinutes|getDate|getDay|getMonth|getFullYear|toLocaleTimeString|toLocaleDateString)$/]',
    message: "This reads the device's time zone. Use lib/format (fmtTime, nptDateOf, splitNpt), which shows Nepal time.",
  },
];
const PAGE_DESIGN = [
  {
    selector: 'Literal[value=/^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/]',
    message: 'Use a theme colour (a Mantine colour name, var(--hj-…) or theme.js), not a hex value.',
  },
  {
    selector: "Property[key.name='opacity'], JSXAttribute[name.name='opacity']",
    message: 'Do not mute with opacity: use c="dimmed" or var(--hj-text-2) / var(--hj-text-3), which stay readable.',
  },
];

export default [
  { ignores: ['dist/**', 'node_modules/**', 'public/**'] },
  js.configs.recommended,
  {
    files: ['**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser },
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',
      'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none', ignoreRestSiblings: true, varsIgnorePattern: '^_' }],
      'no-restricted-syntax': ['error', DATE_INPUT, ...NEPAL_TIME],
    },
  },
  { files: ['src/pages/**/*.{js,jsx}'], rules: { 'no-restricted-syntax': ['error', DATE_INPUT, ...NEPAL_TIME, ...PAGE_DESIGN] } },
  // Where Nepal time is defined, and the calendar code that works in UTC by design.
  { files: ['src/lib/format.js', 'src/lib/bs-calendar*.js'], rules: { 'no-restricted-syntax': ['error', DATE_INPUT] } },
  {
    files: ['**/*.test.js', '*.config.js'],
    languageOptions: { globals: { ...globals.node } },
    rules: { 'no-restricted-syntax': 'off' },
  },
];
