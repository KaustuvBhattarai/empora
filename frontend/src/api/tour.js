import { post } from './client';

/** The first-run tour (components/tour): the person finished it ('done') or skipped it ('skipped'). */
export const tour = {
  finish: (result) => post('/auth/me/tour', { result }),
};
