/**
 * Rate heads (PS-21; Rigo's Daily Rate and Hourly Rate methods, Unit and Daily Allowance Rates, Hours Input for Hourly
 * Income): an earning whose salary amount is a rate per unit, day or hour. A run pays rate × units, the units from a
 * run input or, for days and hours, from attendance (a half day counts 0.5).
 */

export const RATE_BASES = [
  { value: 'none', label: 'An amount' },
  { value: 'day', label: 'A rate per day' },
  { value: 'hour', label: 'A rate per hour' },
  { value: 'unit', label: 'A rate per unit' },
];

const WORDS = { day: 'days', hour: 'hours', unit: 'units' };
const PER = { day: 'a day', hour: 'an hour', unit: 'a unit' };

export const unitsWord = (basis) => WORDS[basis] ?? 'units';

/** The salary field's label: "SITE_DAY, rate a day (NPR)" for a rate head, the code for any other. */
export const amountLabel = (code, basis) => (basis ? `${code}, rate ${PER[basis] ?? 'a unit'} (NPR)` : code);

/** Where a rate head's units come from, in words. */
export const unitsSource = (basis) =>
  basis === 'unit'
    ? 'Units from pay run inputs.'
    : `${unitsWord(basis)[0].toUpperCase()}${unitsWord(basis).slice(1)} from attendance, or from a pay run input.`;

/** A pay run input's value: its units for a rate head, its amount otherwise. */
export const inputValueText = (input, basis, money) =>
  input.units != null
    ? `${Number(input.units).toLocaleString('en-IN', { maximumFractionDigits: 2 })} ${unitsWord(basis)}`
    : money(input.amount);

/** Units typed for a rate head: a positive number with up to 2 decimals. */
export const unitsOk = (v) => /^\d{1,8}(\.\d{1,2})?$/.test(String(v ?? '').trim()) && Number(v) > 0;

/** The value sent for the component: null clears the rate basis (an amount head). */
export const rateBasisValue = (v) => (v && v !== 'none' ? v : null);
