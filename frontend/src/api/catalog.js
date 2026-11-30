import { get, post, put, del, download } from './client';

/** Settings → Features: the modules a company can switch off. */
export const features = {
  get: () => get('/settings/features'),
  save: (enabled) => put('/settings/features', { enabled }),
};

/** Turn `{ a: 1, b: undefined }` into a query string the API helpers accept. */
const clean = (q) => Object.fromEntries(Object.entries(q).filter(([, v]) => v !== undefined && v !== null && v !== ''));

/** `{ a: 1, b: ['x', 'y'] }` as `a=1&b=x&b=y`: a list repeats its key (the People reports' filter bar). */
export function repeatQuery(q) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(clean(q))) {
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.append(k, String(v));
  }
  return p.toString();
}
const withQuery = (path, q) => {
  const s = repeatQuery(q);
  return s ? `${path}?${s}` : path;
};

export const catalog = {
  people: (name, q = {}) => get(`/reports/people/${name}`, clean(q)),
  peopleCsv: (name, q, filename) => {
    const p = new URLSearchParams(Object.entries(clean({ ...q, format: 'csv' })).map(([k, v]) => [k, String(v)]));
    return download(`/reports/people/${name}?${p.toString()}`, filename);
  },
  /** Any report endpoint that answers `{ columns, rows }` as JSON and CSV with `?format=csv`. */
  table: (path, q = {}) => get(withQuery(path, q)),
  tableCsv: (path, q, filename) => download(withQuery(path, { ...q, format: 'csv' }), filename),
  /** Level, job title, unit and job status choices of the People reports' filter bar. */
  peopleOptions: () => get('/reports/people-options'),
  /** Remind people of what is missing from their record or documents: `{ employeeIds, kind, items }`. */
  remind: (b) => post('/reports/people/remind', b),
  datasets: () => get('/reports/adhoc/datasets'),
  /** A builder column's pick list: `{ values }`. */
  options: (dataset, column) => get('/reports/adhoc/options', { dataset, column }),
  run: (def) => post('/reports/adhoc/run', def),
  runCsv: async (def, filename) => {
    const res = await fetch('/api/v1/reports/adhoc/run?format=csv', {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(def),
    });
    if (!res.ok) {
      let msg = `Export failed (${res.status})`;
      try {
        const b = await res.json();
        msg = b.issues?.map((i) => i.message).join('; ') ?? b.error ?? msg;
      } catch {
        /* not JSON */
      }
      throw new Error(msg);
    }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  saved: () => get('/reports/adhoc/saved'),
  save: (b) => post('/reports/adhoc/saved', b),
  update: (id, b) => put(`/reports/adhoc/saved/${id}`, b),
  remove: (id) => del(`/reports/adhoc/saved/${id}`),
};
