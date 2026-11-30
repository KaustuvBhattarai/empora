/**
 * Personal information as Rigo keeps it (docs/rigo-parity CH-10): its option lists, the address helpers over Nepal's
 * provinces, districts and local bodies (GET /reference/nepal-divisions), and small pure rules the profile forms use.
 * Unit-tested in personalInfo.test.js.
 */

const opts = (pairs) => pairs.map(([value, label]) => ({ value, label }));

/** The marital status in Rigo's five words; the tax status (single or couple) is kept apart. */
export const CIVIL_STATUS = opts([
  ['single', 'Single'],
  ['married', 'Married'],
  ['divorced', 'Divorced'],
  ['widow', 'Widow'],
  ['widower', 'Widower'],
]);
export const TAX_STATUS = opts([
  ['single', 'Single'],
  ['couple', 'Couple'],
]);
export const ADDRESS_TYPES = opts([
  ['own', 'I own the house'],
  ['family', 'My family owns the house'],
  ['rent', 'The house is on rent'],
]);
export const CORRESPONDENCE = opts([
  ['permanent', 'Permanent address'],
  ['current', 'Current address'],
]);
export const HEALTH_STATUS = opts([
  ['normal', 'Normal'],
  ['health_issue', 'Health issue'],
  ['critical', 'Critical'],
]);
export const OCCUPATIONS = ['Business', 'Profession', 'Agriculture and Farming', 'Service (Job)', 'Social Service', 'Other'];
export const EMERGENCY_RELATIONS = [
  'Father',
  'Mother',
  'Grandfather',
  'Grandmother',
  'Spouse',
  'Son',
  'Daughter',
  'Sibling',
  'Brother',
  'Sister',
  'Father-in-Law',
  'Mother-in-Law',
  'Others',
];
/** Rigo's caste and ethnic groups, as its Religion and Ethnicity report lists them. */
export const ETHNICITIES = [
  'Baniyan',
  'Bankariya',
  'Bantawa',
  'Bhote',
  'Bishwokarma',
  'Brahman',
  'Chamar/Harijan/Ram',
  'Chamling',
  'Chepang/Praja',
  'Chhantyal/Chhantel',
  'Chhettri',
  'Chidimar',
  'Churaute',
  'Damai',
  'Danuwar',
  'Dhimal',
  'Dhobi',
  'Dhunia',
  'Dura',
  'Ghale',
  'Gurung',
  'Hajam/Thakur',
  'Hyolmo/Yholmopa',
  'Kshetri',
  'Kulung',
  'Kushwaha',
  'Magar',
  'Majhi',
  'Marwadi',
  'Mijar',
  'Musalman',
  'Nachhiring',
  'Natuwa',
  'Newa (Newar)',
  'Oraon/Kudukh',
  'Pariyar',
  'Punjabi/Sikh',
  'Rai',
  'Rajbanshi',
  'Ranatharu',
  'Santhal',
  'Sarki',
  'Sherpa',
  'Sundi',
  'Sunuwar',
  'Tajpuriya',
  'Tamang',
  'Teli',
  'Thakali',
  'Thakuri',
  'Thami',
  'Tharu',
  'Yadav',
  'Yakthung/Limbu',
  'Other',
];

const key = (s) =>
  String(s ?? '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ');

/** The tax status a marital status suggests: married files as a couple; single, divorced and widowed as single. */
export function suggestedTax(civil) {
  if (!civil) return null;
  return civil === 'married' ? 'couple' : 'single';
}

/** Whole years from an AD date of birth to `today` (both YYYY-MM-DD), or null. */
export function ageOn(dob, today) {
  if (!dob || !today) return null;
  const [y, m, d] = dob.split('-').map(Number);
  const [ty, tm, td] = today.split('-').map(Number);
  let age = ty - y;
  if (tm < m || (tm === m && td < d)) age -= 1;
  return age >= 0 ? age : null;
}

/** Select options with the record's own value kept (shown first) when the list does not have it. */
export function withCurrent(options, current) {
  const list = options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o));
  if (!current || list.some((o) => key(o.value) === key(current))) return list;
  return [{ value: current, label: current }, ...list];
}

/** The option a stored text names (any case), so the select shows it; else the text itself. */
export function matchOption(options, current) {
  if (!current) return null;
  const hit = options.find((o) => key(typeof o === 'string' ? o : o.value) === key(current));
  return hit ? (typeof hit === 'string' ? hit : hit.value) : current;
}

const provincesOf = (divs) => divs?.provinces ?? [];

/** The districts of a province (all districts when none is chosen), by name. */
export function districtOptions(divs, province) {
  const ps = provincesOf(divs).filter((p) => !province || key(p.name) === key(province));
  return ps.flatMap((p) => p.districts.map((d) => d.name)).sort((a, b) => a.localeCompare(b));
}

function findDistrict(divs, district) {
  for (const p of provincesOf(divs)) {
    const d = p.districts.find((x) => key(x.name) === key(district));
    if (d) return { province: p.name, district: d };
  }
  return null;
}

/** The province a district is in, or null. */
export function provinceOf(divs, district) {
  return findDistrict(divs, district)?.province ?? null;
}

/** The local bodies of a district, by name ("Birgunj Metropolitan City"). */
export function localBodyOptions(divs, district) {
  return findDistrict(divs, district)?.district.localBodies.map((l) => l.name) ?? [];
}

/** How many wards a local body has (its name with or without the type), or null. */
export function wardsOf(divs, district, localBody) {
  const lbs = findDistrict(divs, district)?.district.localBodies ?? [];
  const k = key(localBody);
  if (!k) return null;
  return lbs.find((l) => key(l.name) === k || key(l.name).startsWith(`${k} `))?.wards ?? null;
}

/** An address on one line: locality, ward, local body, district, province (and the country when not Nepal). */
export function addressText(a) {
  if (!a) return '—';
  const country = a.country && key(a.country) !== 'nepal' ? a.country : null;
  return (
    [
      a.street,
      a.street2,
      a.ward ? `Ward ${a.ward}` : null,
      a.municipality,
      a.district,
      a.province ? `${a.province} Province` : null,
      country,
    ]
      .filter(Boolean)
      .join(', ') || '—'
  );
}

/** An address object without empty parts, or null when nothing is left. */
export function cleanAddress(a) {
  if (!a || typeof a !== 'object') return null;
  const out = Object.fromEntries(Object.entries(a).filter(([, v]) => v !== '' && v !== null && v !== undefined));
  return Object.keys(out).length ? out : null;
}

let divisionsCache = null;
/** Nepal's divisions, fetched once per page load. */
export function loadDivisions(fetcher) {
  if (!divisionsCache)
    divisionsCache = fetcher().catch((e) => {
      divisionsCache = null;
      throw e;
    });
  return divisionsCache;
}
