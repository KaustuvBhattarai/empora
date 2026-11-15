import { useCallback, useMemo, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';

/*
 * Page filters kept in the URL query string, so an insight number (or a shared link) can open a page already
 * filtered (audit 03 §4.3). Convention: the parameter is named after the page's filter (for example `filter`, `kind`,
 * `status`) and takes the same values the page used before; a filter equal to its default is left out of the URL.
 *
 *   const [filters, setFilters] = useUrlFilters({ filter: 'all', q: '' });
 *   setFilters({ filter: 'late' });                 // merges into the query, replacing the history entry
 *   <StatStrip stats={[{ key: 'late', label: 'Late', value: 3, to: withFilters('/attendance', { filter: 'late' }) }]} />
 *
 * Defaults decide the type: strings stay strings, booleans read 'true'/'false', numbers are parsed, and arrays are
 * comma-separated lists of strings.
 */

function encode(value) {
  if (Array.isArray(value)) return value.join(',');
  if (value === null || value === undefined) return '';
  return String(value);
}

/** The filters in `params` (a URLSearchParams), with `defaults` for the ones that are absent or unreadable. */
export function readFilters(params, defaults) {
  const out = {};
  for (const [name, def] of Object.entries(defaults)) {
    const raw = params.get(name);
    if (raw === null) out[name] = def;
    else if (Array.isArray(def)) out[name] = raw === '' ? [] : raw.split(',');
    else if (typeof def === 'boolean') out[name] = raw === 'true';
    else if (typeof def === 'number') out[name] = Number.isFinite(Number(raw)) && raw !== '' ? Number(raw) : def;
    else out[name] = raw;
  }
  return out;
}

/** A copy of `params` with `patch` applied; a value equal to its default (or empty) removes the parameter. */
export function patchParams(params, patch, defaults) {
  const next = new URLSearchParams(params);
  for (const [name, value] of Object.entries(patch)) {
    const str = encode(value);
    if (str === '' || (name in defaults && str === encode(defaults[name]))) next.delete(name);
    else next.set(name, str);
  }
  return next;
}

/** `path` with `filters` in its query string; empty values are left out. */
export function withFilters(path, filters) {
  const query = patchParams(new URLSearchParams(), filters || {}, {}).toString();
  return query ? `${path}?${query}` : path;
}

/** `[filters, setFilters]` for the current page, read from and written to the URL query string. */
export function useUrlFilters(defaults) {
  const [params, setParams] = useSearchParams();
  const defaultsRef = useRef(defaults);
  defaultsRef.current = defaults;
  const key = JSON.stringify(defaults);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const filters = useMemo(() => readFilters(params, defaultsRef.current), [params, key]);
  const setFilters = useCallback(
    (patch, { replace = true } = {}) =>
      setParams((prev) => patchParams(prev, patch, defaultsRef.current), { replace }),
    [setParams],
  );
  return [filters, setFilters];
}
