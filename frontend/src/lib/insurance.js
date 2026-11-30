/** Insurance policies (Rigo's Employee Insurance and Insurance Record Request, PP-19): the form and its body. */

export const KINDS = [
  { value: 'life', label: 'Life' },
  { value: 'health', label: 'Health' },
  { value: 'housing', label: 'Housing' },
];

export const PAID_BY = [
  { value: 'employee', label: 'Employee' },
  { value: 'company', label: 'Company' },
];

export const kindName = (k) => KINDS.find((x) => x.value === k)?.label ?? k;

const num = (x) => (x === null || x === undefined || x === '' ? null : Number(x));

/** An empty form, or a policy to edit; `renewing` copies the policy into next year's renewal. */
export function policyForm(p = null, { fy, kind = 'life', employeeId = null, renewing = false } = {}) {
  if (renewing && p) {
    return {
      ...policyForm(p),
      fiscalYearStart: p.fiscalYearStart + 1,
      startDate: '',
      endDate: '',
      paymentDate: '',
      annualPremium: p.annualPremium,
      document: null,
      renewedFromId: p.id,
    };
  }
  return {
    employeeId: p?.employeeId ?? employeeId,
    fiscalYearStart: p?.fiscalYearStart ?? fy,
    kind: p?.kind ?? kind,
    insurer: p?.insurer ?? '',
    policyNo: p?.policyNo ?? '',
    startDate: p?.startDate ?? '',
    endDate: p?.endDate ?? '',
    paymentDate: p?.paymentDate ?? '',
    annualPremium: p?.annualPremium ?? '',
    sumAssured: p?.sumAssured ?? '',
    paidBy: p?.paidBy ?? 'employee',
    document: null,
    renewedFromId: null,
    reason: '',
  };
}

export function policyBody(f) {
  return {
    ...(f.employeeId ? { employeeId: f.employeeId } : {}),
    fiscalYearStart: f.fiscalYearStart,
    kind: f.kind,
    insurer: f.insurer.trim(),
    policyNo: f.policyNo.trim(),
    startDate: f.startDate,
    endDate: f.endDate,
    paymentDate: f.paymentDate || null,
    annualPremium: num(f.annualPremium),
    sumAssured: num(f.sumAssured),
    paidBy: f.paidBy,
    documentFileId: f.document?.id ?? null,
    ...(f.renewedFromId ? { renewedFromId: f.renewedFromId } : {}),
    ...(f.reason?.trim() ? { reason: f.reason.trim() } : {}),
  };
}

/** HR's Renew: the new dates and premium. */
export const renewBody = (f) => ({
  fiscalYearStart: f.fiscalYearStart,
  policyNo: f.policyNo.trim(),
  startDate: f.startDate,
  endDate: f.endDate,
  paymentDate: f.paymentDate || null,
  annualPremium: num(f.annualPremium),
  sumAssured: num(f.sumAssured),
  documentFileId: f.document?.id ?? null,
});

export const policyValid = (f) =>
  !!f.insurer.trim() &&
  !!f.policyNo.trim() &&
  !!f.startDate &&
  !!f.endDate &&
  f.endDate >= f.startDate &&
  num(f.annualPremium) !== null &&
  num(f.annualPremium) >= 0;
