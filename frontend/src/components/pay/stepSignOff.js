/** Helpers for the pay run's per-step sign-off (PP-22). */
import { fmtAd, fmtTime } from '../../lib/format';

/** "Reviewed by Asha, 12 Bhadra 2083 10:30". */
export function signOffText(done) {
  if (!done) return '';
  const who = done.byName ?? 'someone';
  return `Reviewed by ${who}, ${fmtAd(done.at)} ${fmtTime(done.at)}`;
}

/** The steps not signed off yet, by name, when the policy requires every step before Mark reviewed. */
export function stepsMissing(steps) {
  if (!steps?.required) return [];
  const names = { preflight: 'Pre-flight', inputs: 'Inputs', review: 'Calculate & review' };
  return Object.keys(names)
    .filter((k) => !steps.steps?.[k])
    .map((k) => names[k]);
}
