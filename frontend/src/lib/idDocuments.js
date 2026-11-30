/*
 * Identity documents and professional licences as Rigo keeps them (docs/rigo-parity CH-12): each ID with its number,
 * dates and scan; the driving licence's vehicle categories; licences with their validity and expiry. Unit-tested in
 * idDocuments.test.js.
 */

/** Rigo's driving licence vehicle categories, in its order. */
export const VEHICLES = [
  { value: 'scooter', label: 'Scooter' },
  { value: 'motorbike', label: 'Motorbike' },
  { value: 'car', label: 'Car' },
  { value: 'minibus', label: 'Minibus' },
  { value: 'passenger_bus', label: 'Passenger bus' },
  { value: 'medium_truck', label: 'Medium trucks' },
  { value: 'heavy_truck', label: 'Heavy trucks' },
  { value: 'construction', label: 'Construction vehicles' },
];

export const VALID_UNITS = [
  { value: 'year', label: 'Years' },
  { value: 'month', label: 'Months' },
];

/** Each ID, the document type (category code) its scan is filed under, and the profile key of the scan. */
export const ID_SCANS = {
  citizenship: { code: 'citizenship', title: 'Citizenship certificate', key: 'citizenshipDocId', expiry: null },
  nationalId: { code: 'national_id', title: 'National ID', key: 'nationalIdDocId', expiry: null },
  licence: { code: 'driving_licence', title: 'Driving licence', key: 'licenceDocId', expiry: 'licenceExpiry' },
  passport: { code: 'passport', title: 'Passport', key: 'passportDocId', expiry: 'passportExpiry' },
};

export function vehiclesText(values) {
  const set = new Set(values ?? []);
  return VEHICLES.filter((v) => set.has(v.value))
    .map((v) => v.label)
    .join(', ');
}

/**
 * The rows of the IDs section: label, number and a line of details (dates, district, categories), and the scan.
 * `fmt` writes a date (BS on screen).
 */
export function idRows(ids, fmt = (d) => d) {
  const x = ids ?? {};
  const join = (parts) => parts.filter(Boolean).join(' · ');
  return [
    {
      key: 'citizenship',
      label: 'Citizenship',
      number: x.citizenshipNo,
      detail: join([x.citizenshipDistrict, x.citizenshipIssuedOn ? `issued ${fmt(x.citizenshipIssuedOn)}` : null]),
      docId: x.citizenshipDocId,
    },
    { key: 'nationalId', label: 'National ID', number: x.nationalId, detail: '', docId: x.nationalIdDocId },
    {
      key: 'licence',
      label: 'Driving licence',
      number: x.licenceNo,
      detail: join([
        vehiclesText(x.licenceCategories) || (x.licenceCategory ? `Category ${x.licenceCategory}` : null),
        x.licenceIssuedOn ? `issued ${fmt(x.licenceIssuedOn)}` : null,
        x.licenceExpiry ? `expires ${fmt(x.licenceExpiry)}` : null,
      ]),
      docId: x.licenceDocId,
    },
    {
      key: 'passport',
      label: 'Passport',
      number: x.passportNo,
      detail: join([
        x.passportIssueDistrict,
        x.passportIssuedOn ? `issued ${fmt(x.passportIssuedOn)}` : null,
        x.passportExpiry ? `expires ${fmt(x.passportExpiry)}` : null,
      ]),
      docId: x.passportDocId,
    },
  ];
}

/**
 * The expiry of a licence issued on `issued` (YYYY-MM-DD) and valid for n years or months: the day before the same
 * date n later, clamped to a shorter month. Matches the server's add_period.
 */
export function expiryFrom(issued, n, unit) {
  if (!issued || !n || !unit) return null;
  const [y, m, d] = issued.split('-').map(Number);
  const total = m - 1 + (unit === 'year' ? n * 12 : n);
  const ty = y + Math.floor(total / 12);
  const tm = (total % 12) + 1;
  const last = new Date(Date.UTC(ty, tm, 0)).getUTCDate();
  const end = new Date(Date.UTC(ty, tm - 1, Math.min(d, last)));
  end.setUTCDate(end.getUTCDate() - 1);
  return end.toISOString().slice(0, 10);
}

/** A licence's state as a word: Expired, Expiring (within 30 days), Valid. */
export const LICENCE_STATE = {
  expired: { label: 'Expired', tone: 'danger' },
  expiring: { label: 'Expiring', tone: 'warning' },
  valid: { label: 'Valid', tone: 'success' },
  no_expiry: { label: 'No expiry', tone: 'neutral' },
};

/** "in 12 days", "today", "3 days ago". */
export function daysLeftText(days) {
  if (days == null) return '';
  if (days === 0) return 'today';
  if (days > 0) return `in ${days} day${days === 1 ? '' : 's'}`;
  return `${-days} day${days === -1 ? '' : 's'} ago`;
}
