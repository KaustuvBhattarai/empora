/*
 * Labour Act 2074 wording next to the fields the HR modules check (server: hajiri/people/labour.py, where the rules are
 * statutory rule data a platform administrator approves). The law is stated whether or not the server applies the rule.
 */

/** Sec 13: the probation end the server refuses beyond (in the AD or the BS reading of six months). */
export const PROBATION_HINT = 'At most six months after joining, extensions included (Labour Act 2074 Sec 13).';

/** What a retirement age other than the Labour Act's needs (Sec 147); null when it is the Act's or the rule is not in force. */
export function retirementNote(age, statutory) {
  if (statutory == null || !age || age === statutory) return null;
  return age < statutory
    ? `Below the ${statutory} years of the Labour Act (Sec 147): a lower age for work of a particular nature needs a bye-law approved by the Labour Council.`
    : `Above the ${statutory} years of the Labour Act (Sec 147), which retires regular employees at ${statutory}. Keep it only on professional advice.`;
}
