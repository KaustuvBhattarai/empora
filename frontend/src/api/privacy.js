import { get, post } from './client';

/** The retention schedule (SEC-B-14): dry-run reports that HR signs off per category before anything is deleted. */
export const retention = {
  get: () => get('/privacy/retention'),
  refresh: () => post('/privacy/retention/report'),
  signOff: (reviewId, categories, note) => post('/privacy/retention/sign-off', { reviewId, categories, note }),
  disable: (categories) => post('/privacy/retention/disable', { categories }),
};
