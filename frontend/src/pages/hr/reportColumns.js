/**
 * A dataset's columns as Mantine's grouped options, in the order the server lists them: Who, Job, Placement, IDs on
 * file, Contact, Permanent address, Temporary address, Personal (RigoHR's report customizer groups). A column without a
 * group falls under "Columns".
 */
export function groupedColumns(columns) {
  const groups = new Map();
  for (const c of columns ?? []) {
    const g = c.group || 'Columns';
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push({ value: c.key, label: c.label });
  }
  return [...groups].map(([group, items]) => ({ group, items }));
}
