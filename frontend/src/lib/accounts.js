/**
 * Accounts made from employee records (AD-7, Rigo's RigoHR Users: Active, Pending and Disabled, "Activate & Invite").
 * Pure helpers for the Users page: the status chips, the filters sent to GET /auth/users, how an invitation can go,
 * and the words after creating or inviting.
 */

export const STATUS_CHIPS = [
  { value: 'active', label: 'Active' },
  { value: 'pending', label: 'Pending' },
  { value: 'disabled', label: 'Disabled' },
];

/** The chips with their counts, as the server counted them (every filter but the status). */
export function statusChips(counts) {
  return STATUS_CHIPS.map((c) => ({ ...c, count: Number(counts?.[c.value] ?? 0) }));
}

/** The query for GET /auth/users: only what is set. */
export function userQuery({ status, q, branchId, role } = {}) {
  const out = {};
  if (status && status !== 'all') out.status = status;
  if (q && q.trim()) out.q = q.trim();
  if (branchId) out.branchId = branchId;
  if (role) out.role = role;
  return out;
}

/** Logins in domains that never receive mail (the server's placeholders for code or phone sign-in). */
export function receivesMail(login) {
  const domain = String(login ?? '')
    .split('@')[1]
    ?.toLowerCase();
  if (!domain) return false;
  return !/(^|\.)(invalid|test|example|localhost)$/.test(domain) && !/^example\.(com|net|org)$/.test(domain);
}

/**
 * How the chosen people can be invited: by e-mail only when mail is set up and every one of them has a login that
 * receives mail; by sign-in PIN when each has an employee record. Returns [{value, label, disabled, why}].
 */
export function inviteMethods(rows, mailConfigured) {
  const list = rows ?? [];
  const noMail = list.filter((r) => !receivesMail(r.email));
  const noRecord = list.filter((r) => !r.employee_id);
  return [
    {
      value: 'email',
      label: 'E-mail a link',
      disabled: !mailConfigured || noMail.length > 0 || !list.length,
      why: !mailConfigured
        ? 'E-mail is not set up on this server.'
        : noMail.length
          ? `${noMail.length === 1 ? `${noMail[0].name} has` : `${noMail.length} people have`} no login that receives mail.`
          : null,
    },
    {
      value: 'phone',
      label: 'Sign-in PIN',
      disabled: noRecord.length > 0 || !list.length,
      why: noRecord.length ? 'A sign-in PIN needs an employee record.' : null,
    },
  ];
}

/** The method to start with: e-mail when it can be used, else the PIN. */
export function defaultMethod(rows, mailConfigured) {
  const m = inviteMethods(rows, mailConfigured).find((x) => !x.disabled);
  return m?.value ?? 'phone';
}

/** One line after "Create accounts". */
export function createdText(result) {
  const made = result?.created?.length ?? 0;
  const skipped = result?.skipped?.length ?? 0;
  const head = made === 1 ? '1 account created' : `${made} accounts created`;
  const tail = skipped ? `; ${skipped} skipped (already has an account, has left, or not found)` : '';
  return `${head}${tail}. They are pending: nobody can sign in until you invite them.`;
}

/** One line after an invitation. */
export function invitedText(result, method) {
  const sent = result?.invited?.length ?? 0;
  const refused = result?.refused?.length ?? 0;
  const what = method === 'email' ? (sent === 1 ? '1 invitation e-mailed' : `${sent} invitations e-mailed`) : `${sent} sign-in PINs ready`;
  return refused ? `${what}; ${refused} not invited.` : `${what}.`;
}

/** Candidates filtered by branch and department names, for the "Create accounts" sheet. */
export function filterCandidates(rows, { branch, department, q } = {}) {
  const text = (q ?? '').trim().toLowerCase();
  return (rows ?? []).filter(
    (r) =>
      (!branch || r.branch === branch) &&
      (!department || r.department === department) &&
      (!text || `${r.empCode} ${r.name}`.toLowerCase().includes(text)),
  );
}

/** Sorted distinct non-empty values of one field, as Select data. */
export function distinctOptions(rows, key) {
  return [...new Set((rows ?? []).map((r) => r[key]).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}
