/**
 * The Attrition card's split of leavers (RigoHR's Voluntary / Involuntary on every attrition card). Voluntary and
 * Involuntary always show; Other (an install's own reason column) and Not recorded only when someone falls in them.
 * The same classes make the chart's series, the table's columns and the subtitle, so the three agree.
 */
export function leaverClasses(split) {
  if (!split) return [];
  return [
    { key: 'voluntary', label: 'Voluntary' },
    { key: 'involuntary', label: 'Involuntary' },
    ...(split.other ? [{ key: 'other', label: 'Other' }] : []),
    ...(split.notRecorded ? [{ key: 'notRecorded', label: 'Not recorded' }] : []),
  ];
}

/** "3 voluntary, 1 involuntary, 2 not recorded", or '' when nobody left. */
export const splitText = (split) =>
  leaverClasses(split)
    .map((k) => `${split[k.key]} ${k.label.toLowerCase()}`)
    .join(', ');
