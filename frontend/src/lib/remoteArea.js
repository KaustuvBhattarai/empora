/**
 * The Income Tax Rules' remote areas, A to E, which RigoHR names Ka, Kha, Ga, Gha and Nga (AT-19). A work site may carry
 * one; people placed at its branch get the remote area deduction pro-rated by their days there.
 */
export const REMOTE_AREA_CLASSES = [
  { value: 'A', label: 'A (Ka)' },
  { value: 'B', label: 'B (Kha)' },
  { value: 'C', label: 'C (Ga)' },
  { value: 'D', label: 'D (Gha)' },
  { value: 'E', label: 'E (Nga)' },
];

const LABEL = Object.fromEntries(REMOTE_AREA_CLASSES.map((c) => [c.value, c.label]));

/** "Class A (Ka)", or "None" for a site or person without a class. */
export const remoteAreaName = (cls) => (cls ? `Class ${LABEL[cls] ?? cls}` : 'None');
