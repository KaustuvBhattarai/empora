import { describe, expect, it } from 'vitest';
import { daysLeftText, expiryFrom, idRows, vehiclesText } from './idDocuments';

describe('identity documents', () => {
  it('lists the vehicle categories in Rigo order', () => {
    expect(vehiclesText(['car', 'scooter', 'heavy_truck'])).toBe('Scooter, Car, Heavy trucks');
    expect(vehiclesText(null)).toBe('');
  });

  it('writes each ID as a row with its details and scan', () => {
    const rows = idRows(
      {
        citizenshipNo: '27-01-75-01234',
        citizenshipDistrict: 'Kaski',
        citizenshipIssuedOn: '2015-06-16',
        citizenshipDocId: 'd1',
        licenceNo: '01-06-0001',
        licenceCategories: ['motorbike', 'car'],
        licenceExpiry: '2030-01-01',
        passportNo: 'PA1234567',
      },
      (d) => `BS(${d})`,
    );
    expect(rows.map((r) => r.key)).toEqual(['citizenship', 'nationalId', 'licence', 'passport']);
    expect(rows[0]).toMatchObject({ number: '27-01-75-01234', detail: 'Kaski · issued BS(2015-06-16)', docId: 'd1' });
    expect(rows[2].detail).toBe('Motorbike, Car · expires BS(2030-01-01)');
    expect(rows[3].detail).toBe('');
  });

  it('keeps the old licence category text when no vehicle is ticked', () => {
    expect(idRows({ licenceNo: 'X', licenceCategory: 'A, B' })[2].detail).toBe('Category A, B');
  });

  it('works out the expiry from the validity as the server does', () => {
    expect(expiryFrom('2024-01-15', 5, 'year')).toBe('2029-01-14');
    expect(expiryFrom('2024-01-31', 1, 'month')).toBe('2024-02-28');
    expect(expiryFrom('2024-11-01', 3, 'month')).toBe('2025-01-31');
    expect(expiryFrom('2024-11-01', null, 'month')).toBeNull();
  });

  it('says how far the expiry is', () => {
    expect(daysLeftText(0)).toBe('today');
    expect(daysLeftText(1)).toBe('in 1 day');
    expect(daysLeftText(-3)).toBe('3 days ago');
  });
});
