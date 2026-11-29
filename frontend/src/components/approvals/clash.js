/*
 * Team clashes: who else is off on the days a leave request asks for, from GET /leave/team-calendar, and the sentence
 * the card says it in ("2 others in your team are off on 14 Mangsir"). No React here, so it is tested in Node.
 */
import { datesLabel } from './days';

/**
 * The people other than the requester who are off (approved or pending) between `from` and `to`. `inTeam(id)`, when
 * given, keeps only the requester's team (the team calendar of HR covers the whole company). Returns {people: [{id,
 * name, dates, pending}], dates}: people in the order of their first day off, then by name; `pending` when none of
 * their days is approved yet; `dates`, every day on which at least one of them is off.
 */
export function teamClash(days, { requesterId, from, to, inTeam } = {}) {
  const byId = new Map();
  const dates = new Set();
  for (const d of days ?? []) {
    if (!d?.date || d.date < from || d.date > to) continue;
    for (const o of d.off ?? []) {
      if (!o?.employeeId || o.employeeId === requesterId) continue;
      if (inTeam && !inTeam(o.employeeId)) continue;
      let p = byId.get(o.employeeId);
      if (!p) {
        p = { id: o.employeeId, name: o.nameEn || 'Someone', dates: [], pending: true };
        byId.set(o.employeeId, p);
      }
      if (!p.dates.includes(d.date)) p.dates.push(d.date);
      if (o.status !== 'pending') p.pending = false;
      dates.add(d.date);
    }
  }
  const people = [...byId.values()];
  for (const p of people) p.dates.sort();
  people.sort((a, b) => a.dates[0].localeCompare(b.dates[0]) || a.name.localeCompare(b.name));
  return { people, dates: [...dates].sort() };
}

/**
 * The card's sentence for a clash: "2 others in your team are off on 14 Mangsir", "1 other in their team is off on
 * 14 and 15 Mangsir", "3 others are off between 14 and 18 Mangsir". `team`: 'your' (the viewer manages the
 * requester), 'their' (someone else does) or null (the team is not known). Null when nobody else is off.
 */
export function clashSentence(clash, { team = null, today } = {}) {
  const n = clash?.people?.length ?? 0;
  if (!n) return null;
  const who = `${n} ${n === 1 ? 'other' : 'others'}${team ? ` in ${team} team` : ''}`;
  const when =
    clash.dates.length > 2 ? `between ${datesLabel(clash.dates, { spanWord: 'and', today })}` : `on ${datesLabel(clash.dates, { today })}`;
  return `${who} ${n === 1 ? 'is' : 'are'} off ${when}`;
}

/**
 * Who the requester's team is, from the org chart ({id, manager_id, unit_name} nodes): the people with the same line
 * manager, or, for someone without one, the same department. Null when the requester is not in the chart (then the
 * team calendar is taken as it is).
 */
export function teamOf(nodes, requesterId) {
  const me = (nodes ?? []).find((n) => n.id === requesterId);
  if (!me || (!me.manager_id && !me.unit_name)) return null;
  const ids = new Set(
    nodes.filter((n) => (me.manager_id ? n.manager_id === me.manager_id : n.unit_name === me.unit_name)).map((n) => n.id),
  );
  return (id) => ids.has(id);
}
