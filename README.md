# Empora

Self-hosted multi-biometric attendance, HR and payroll platform for companies in Nepal: a Django 6 JSON API, a
background worker and a device gateway in `server/`, and a React web app (plain JavaScript, Mantine, Vite) in
`frontend/` that Django serves from its committed build, so an install needs only Python and PostgreSQL. One install can
run several companies of a group from one sign-in ([Groups of companies](#groups-of-companies)).

The master plan and specification (plan.md) is kept outside this repository; `docs/DEVELOPMENT.md` is the developer guide; `docs/api.md` and
`/api/docs` describe the JSON endpoints; `docs/gateway.md` explains terminal onboarding; `docs/adr/` records decisions;
`docs/django-migration.md` records the move from the original TypeScript stack.

| Part | Where | Runs as |
|---|---|---|
| JSON API (`/api/v1/...`) for the web app, kiosk tablets and integrations | `server/empora/<module>/` | `waitress` serving `config.wsgi`, port 3000 |
| Web app (React 19, Mantine, react-router; plain JavaScript) | `frontend/`, built into `server/frontend_build/` (committed) | served by the same web process: `index.html` for every page address, the build's files at the site root |
| Background worker (recompute queue, notifications, reminders, nightly sweep, punch partitions) | `server/empora/worker/` | `manage.py run_worker` (scheduler + task worker), or `run_scheduler` plus `db_worker` processes |
| Device gateway (ZKTeco ADMS push, Hikvision ISAPI push) | `server/empora/gateway/` | `manage.py run_gateway`, port 8080 |
| Engines (Bikram Sambat calendar, attendance day, payroll) | `server/engines/` | pure Python, no Django |
| Demo data | `server/demo/` | `manage.py seed_demo_suite`, `manage.py seed_demo_group` |

## What is included

| Area | Capability |
|---|---|
| Attendance capture | ZKTeco/eSSL ADMS push and Hikvision ISAPI push through a hardened device gateway; clock in and out from the browser, including work from home with an encrypted photo at clock-in; field visits with GPS; shared clock-in tablets (kiosk mode: pairing code, employee PIN or rotating QR badge, selfie, server time, PIN lockout); geofenced locations (off / flag / block); breaks; optional registered devices; offline clock-in queued as a correction request; manual punches and CSV attendance upload; immutable punch log; offline-device alerts |
| Attendance processing | Pure, recomputable day engine (Frappe Shift Type semantics): pairing modes, grace, thresholds, night shifts, holidays (branch and gender aware), weekly offs, leave and hourly leave, WFH/on-duty, overtime with the Labour Act caps, versioned days, payroll locks, exceptions queue, late-arrival penalties, optional block on late clock-in, attendance issues with reminders |
| Shifts and rosters | Shifts, effective-dated assignments, weekly roster grid with publishing, shift swaps (colleague accepts, manager approves), BS holiday calendar with the 2083 default list |
| Time tracking | Clients, projects and activities, server-clock timer, manual entries, weekly timesheets approved by the manager, comparison with attendance, rounding, billable hours and budget reports |
| Leave | Statutory and company leave types in a set order with clubbing, double-entry ledger, sandwich rule across types, half-day and hourly leave, accrual, substitute leave, encashment, leave liability estimate, who's out |
| Approvals | One inbox for every request type; approval flows per request type by line manager, manager's manager, department or branch head, role, named user or user group, with conditions and amount thresholds; delegation and approver absence; who-approves preview on request forms; flow verification report; signed actions, reminders and escalation; nobody decides two steps of one request, and HR deciding a manager's step is a recorded override with a reason ([below](#approvals-and-safeguards)) |
| Payroll and tax | Formula DSL and component graph, BS-month proration, SSF/PF/gratuity regimes, CIT with optimum-CIT suggestions, versioned income-tax schedules with TDS projection and true-up, opening balances for mid-year joiners, employee tax-saving declarations (insurance, CIT, retirement fund, medical credit, donations) approved by HR, festival allowance, loans, arrears, supplementary and final settlement, Bonus Act run, expense and travel reimbursements, held pay, approval by an HR user who did not prepare the run (on by default), locked runs, statutory rule versions approved by two platform administrators, salary sheet, payslips with optional publishing, tax and salary certificates, tax deposit, retirement fund deposit, pay variance and annual tax reports. Payroll is run entirely by HR; there is no finance role and no bank or accounting export |
| People | Org structure (branches, departments, designations, heads), full employee profiles (family and nominees, education, experience, emergency contacts, encrypted ID numbers), effective-dated career events, profile change requests with maker-checker (on by default: bank and ID details, new salaries and job or status changes need a second HR user), field-level change history, directory and org chart, acting and deputation, milestones (anniversaries, contract ends, retirement), Know Your Employee reviews |
| Documents | Employee documents with verification, versions and expiry alerts; letter templates with placeholders, numbered and immutable issued letters, letter requests; company policies with acknowledgement |
| Joining and leaving | Onboarding checklists (started automatically, including hires from the careers pipeline), probation reviews and confirmation, resignations and HR-initiated exits, exit clearance, confidential exit interviews, asset register |
| Employee relations | HR help desk with response targets; confidential grievances heard by a committee with appeal; disciplinary cases with show-cause notices and warning letters |
| Expenses and travel | Expense claims with receipts and limits by grade, travel requests with daily allowance (TADA) rates and advances, settlement, all paid or recovered through payroll |
| Performance and learning | Goals and key results, KPI library, competencies (knowledge, skill, attitude), review cycles with self, manager and peer review, calibration and release, manager's journal, feedback, 1-on-1s, course catalogue, sessions, nominations, quizzes and certificates with expiry |
| Hiring | Requisitions, job openings, public careers page with applications (PDF CV, anti-abuse), pipeline board, rule-based scoring, interviews with scorecards, offers and offer letters, hire into an employee record, candidate emails and data retention |
| Engagement | Announcements (including sign-in pop-ups), kudos with company values, birthdays (opt-in) and anniversaries, anonymous surveys with eNPS, polls, suggestion box, task boards |
| Insights and reports | Workforce analytics (headcount, attrition, people cost, overtime, leave, absence), report catalogue by category, people record reports, ad-hoc report builder with saved reports, CSV everywhere with formula neutralisation |
| Groups of companies | Several companies of a group in one install and one sign-in: company switcher, access to sister companies with their own roles and employee record, group roles (admin, HR, read-only executive), consolidated dashboard, group directory with headcount breakdowns, consolidated reports, adding and attaching companies, transfers between sister companies, policy templates copied across companies ([below](#groups-of-companies)) |
| Security and privacy | Sessions with lockout and idle timeout, two-step sign-in with authenticator apps and recovery codes (can be required per role), password reset by HR (temporary password or single-use link) and by e-mailed link, active sessions, specialist roles (payroll, attendance, recruiter, executive), scoping to company, team, department and branch, field encryption for PAN, bank, ID numbers and files, hash-chained audit log, append-only punches, consent records, crypto-shredding, DSAR export, transparency page |
| Operations | One-command install, start/stop, boot services, update script, Docker stack, installable web app (PWA), per-company feature switches, English web app in the CoreValley visual identity with a command palette (Cmd+K), light and dark mode; every date is shown in Bikram Sambat (English month names) |

## Install on a new machine (macOS or Ubuntu/Debian)

```sh
git clone <your-github-url> empora
cd empora
./scripts/setup.sh --company ACME --company-name "Acme Pvt. Ltd."
```

That installs Python 3.13 and PostgreSQL 18 if missing, creates the database and your company, writes
`server/.env` and `server/gateway.env` with new secrets, builds `server/.venv`, applies the schema, seeds the BS calendar
and the statutory defaults, and creates the admin user (credentials written once into `.admin-credentials`; the admin
must change the password at first sign-in). Re-running is safe: every step is idempotent and existing files and
secrets are kept.

| Option | Effect |
|---|---|
| `--company CODE --company-name "Name"` | create your real company (code: 1–20 letters, digits, `_` or `-`) instead of the demo one |
| `--with-demo` | also load the demo company's two sample employees and terminal DEMO-01 (a trial install only; the terminal stays pending until you activate it). Without it no demo people or terminals are created (`--no-demo`, the old opt-out, is still accepted) |
| `--pg-port N` | PostgreSQL port (default 5433 on macOS, so an existing PostgreSQL on 5432 is left alone; 5432 on Linux) |
| `--with-tests` | install the test tools and run the Python test suite at the end |
| `EMPORA_ADMIN_EMAIL=…` | the admin's email (default `admin@empora.local`) |

### Moving from the TypeScript stack

Empora was first built as a TypeScript monorepo (`apps/api`, `apps/web`, `apps/gateway`, `packages/*`); that stack has
been removed and the app reads only `server/.env` and `server/gateway.env`. An install that ran it keeps its database and
must keep its secrets:

1. Stop the old services (`./scripts/stop.sh` of the old checkout, or remove its `com.empora.api` / `empora-api` boot
   units; `install-service.sh` below removes them too).
2. `git pull`. Git removes the tracked TypeScript files but leaves the ignored `apps/api/.env` and `apps/gateway/.env`.
3. Run `./scripts/setup.sh`. It copies `DATABASE_URL`, `DATA_ENCRYPTION_KEY` and `PASSWORD_PEPPER` from
   `apps/api/.env` into `server/.env`, and the gateway's `PORT` and `GATEWAY_SIGNING_KEY` from `apps/gateway/.env` into
   `server/gateway.env`, unless those files already set them (it warns when a value differs). To do it by hand, copy
   these lines unchanged into the two files (owner-only, `chmod 600`). A different key or pepper makes stored PAN, bank
   and ID numbers and every existing password unreadable; a different signing key leaves earlier punch signatures
   unverifiable.
4. The database is adopted as it is: `migrate` recognises a schema built by the TypeScript migrations (it must be at
   migration 0030, the last one; an older database has to be brought up to 0030 by the old stack first).
5. `./scripts/install-service.sh` installs the boot services and removes any older `com.empora.*` / `empora-*` units.
   Once the app runs, delete `apps/`, `packages/` and `node_modules/`. The gateway's raw archive moves from
   `apps/gateway/data/raw` to `server/data/raw` (copy it over to keep the forensic record).

## Run

| What | Command |
|---|---|
| Start everything (foreground, Ctrl+C stops) | `./scripts/start.sh` |
| Start in the background | `./scripts/start.sh --daemon` (logs in `logs/<service>.log`), stop with `./scripts/stop.sh` |
| Auto-start on boot and restart on crash | `./scripts/install-service.sh` (remove with `--uninstall`) |
| One service in the foreground (what launchd and systemd run) | `./scripts/run.sh web\|worker\|gateway` (`scheduler\|tasks\|tasks-N` with `WORKER_MODE=split`) |
| Update to the latest version from GitHub | `./scripts/update.sh` |
| Run with Docker instead | see [Docker](#docker) |

`start.sh` starts PostgreSQL if it is not running, applies pending migrations, then starts the web app, the worker and
the gateway, and checks `/health` on both ports. Open http://localhost:3000, sign in with the admin credentials, and
follow the setup checklist. Add each terminal by its serial number on Settings, Devices, then point it at
`http://<this-machine>:8080` (ZKTeco ADMS) or `http://<this-machine>:8080/hikvision/event?sn=<serial>&key=<key>`
(Hikvision). The gateway refuses serials nobody added, binds each terminal to the address it pushes from, and counts its
punches only after you activate it (`docs/gateway.md` has the full onboarding procedure).

The boot services are launchd user agents on macOS (`~/Library/LaunchAgents/com.empora.{web,worker,gateway}.plist`)
and systemd units on Linux (`empora-{web,worker,gateway}.service`; `sudo systemctl status empora-web`,
`sudo journalctl -u empora-web -f`). Each waits for PostgreSQL; the web service applies migrations before it starts
serving.

**Background work.** Jobs run on Django's task framework with the database backend (`django_tasks_db`), so nothing
but PostgreSQL is needed. A scheduler enqueues each periodic and daily job as a task at its cadence (and never queues
a job that is still waiting); task workers run them, each job under its own advisory lock. By default
(`WORKER_MODE=combined`) both live in the one `worker` service (`manage.py run_worker`). With `WORKER_MODE=split` in
`server/.env` the scripts run a `scheduler` service (`manage.py run_scheduler`, exactly one) and `TASK_WORKERS` task
workers (`tasks`, `tasks-2`, … running `manage.py db_worker`) instead; `start.sh`, `stop.sh`, `install-service.sh`
(which removes the other mode's units) and `update.sh` follow the setting.

## Configuration

Django reads `server/.env`; a variable already set in the environment wins. The gateway reads `server/.env` and then
`server/gateway.env`, whose values win for the gateway's own keys. Both files hold secrets: `setup.sh` makes them
readable by the owner only. Never commit them.

`server/.env`

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | `postgres://[user[:password]@]host[:port]/empora` |
| `DATA_ENCRYPTION_KEY` | base64 of 32 bytes: field encryption (PAN, bank, ID numbers, files, templates). Never change it on an existing install: rotate by adding a version ([KEY_MANAGEMENT.md](docs/security/KEY_MANAGEMENT.md)) |
| `PASSWORD_PEPPER` | password-hash pepper; never change it on an existing install |
| `DJANGO_SECRET_KEY` | Django's signing key (falls back to the pepper) |
| `AUDIT_ANCHOR_FILE`, `AUDIT_ANCHOR_EMAILS` | where the worker copies the audit log's head every night, outside the database: a file (best on another machine or a write-once mount) and/or `admins` or e-mail addresses ([AUDIT_CHAIN.md](docs/security/AUDIT_CHAIN.md)) |
| `GATEWAY_TRUSTED_SIGNING_KEYS` | the gateway key ids whose punch signatures count (`run_gateway --check` prints the gateway's), comma-separated ([KEY_MANAGEMENT.md](docs/security/KEY_MANAGEMENT.md) §5.1) |
| `PORT` | web port for the scripts (default 3000) |
| `WEB_THREADS` | waitress worker threads (default 8) |
| `ALLOWED_HOSTS` | host names and addresses people use to reach the web app (setup writes localhost, this machine's name and its LAN addresses) |
| `EMPORA_HOST` | interface the web app listens on (default `0.0.0.0`; `127.0.0.1` behind an HTTPS proxy on this machine). The scripts warn at start-up when it serves plain HTTP to the network |
| `HTTPS_ONLY` | `true` once an HTTPS proxy is in front: Secure cookies, redirect to HTTPS, HSTS (1 hour unless `SECURE_HSTS_SECONDS`), and `X-Forwarded-Proto` from the proxy. See [HTTPS](#https) |
| `TRUSTED_PROXIES` | addresses or networks of your reverse proxies (`127.0.0.1` for Caddy or nginx on this machine). Only their `X-Forwarded-For` and `X-Forwarded-Proto` are believed; empty (default) trusts none. A wildcard is refused |
| `COOKIE_SECURE`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `TRUST_X_FORWARDED_PROTO` | each follows `HTTPS_ONLY` unless set on its own |
| `RUN_WORKER` | `false`: the worker runs as its own service |
| `WORKER_MODE` | `combined` (default: one worker process) or `split` (a scheduler plus task workers) |
| `TASK_WORKERS` | with `WORKER_MODE=split`, how many task-worker processes to run (default 1) |
| `LOG_LEVEL` | `info` (also `debug`, `warn`, `error`) |
| `SMTP_URL` | outgoing email through Django's SMTP backend (`smtp://user:password@host:587`); without it nothing is sent and the log names only the masked recipients (whole messages only with `DEBUG`). Also turns on "Forgot password?" on the sign-in page ([Sign-in protection](#sign-in-protection)) |
| `PUBLIC_URL` | optional: the address people open Empora at (`https://hr.example.com`), used in every link an e-mail carries (password reset, payslips). Unset: payslip e-mails carry the bare path, and reset links use the address the request came to, which needs every `ALLOWED_HOSTS` entry to be an exact host name |
| `CLAMAV_URL` | optional virus scan of every upload by a ClamAV daemon you run (`tcp://127.0.0.1:3310` or `unix:///run/clamav/clamd.ctl`); when set, uploads are refused while it finds something or cannot be reached. Off when empty |
| `SMS_WEBHOOK_URL`, `EMAIL_WEBHOOK_URL`, `PUSH_WEBHOOK_URL`, `WEBHOOK_URL` | outgoing SMS, e-mail (without `SMTP_URL`), push and generic notifications through a webhook bridge: `https://` only, see [Notification webhooks](#notification-webhooks) |
| `SMS_WEBHOOK_SECRET`, `EMAIL_WEBHOOK_SECRET`, `PUSH_WEBHOOK_SECRET`, `WEBHOOK_SECRET` | the signing secret of each webhook (a long random value, different for each) |
| `WEBHOOK_ALLOW_HTTP_HOSTS` | hosts a webhook may reach over plain `http` (comma-separated; loopback is always allowed) |
| `PASSWORD_BLOCKLIST_FILE` | more passwords to refuse, one per line (plain or `.gz`), on top of the built-in list of 20,000 common ones |
| `CAREERS_DAILY_CAP_PER_JOB`, `CAREERS_DAILY_CAP_PER_COMPANY` | public applications accepted per Nepal day (defaults 200 and 1000) |
| `HIRING_PURGE_STALE_APPLICATIONS` | `false` keeps applications to open jobs that sat untouched past the retention period (default `true`: removed nightly) |
| `UPDATE_VERIFY_SIGNATURES` | `true`: `update.sh` only pulls commits signed by a key you trust |
| `CORS_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | other origins allowed to call the API with credentials, comma-separated |
| `DJANGO_DEBUG` | `true` only on a development machine |

`server/gateway.env`

| Variable | Purpose |
|---|---|
| `PORT` | gateway port (default 8080) |
| `GATEWAY_SIGNING_KEY` | Ed25519 key (base64 PKCS#8 DER) that signs every stored punch; keep it when moving an install. The gateway does not start without it (`setup.sh` and `update.sh` add one when there is none) |
| `GATEWAY_DEV_MODE` | `true` lets a development gateway start without a signing key (a throwaway key); never with `NODE_ENV=production` |
| `TEMPLATE_SEALING_PUBLIC_KEY` | the public key biometric templates are sealed to (`manage.py template_sealing_key`; `setup.sh` adds it). Not a secret; with it the gateway needs no data key |
| `DATA_ENCRYPTION_KEY` | only for a gateway without `TEMPLATE_SEALING_PUBLIC_KEY` (same value as the web app; templates are discarded without either). Delete it once the public key is set |
| `GATEWAY_MAX_CLOCK_SKEW_MIN` | punches further in the future are held for HR review (default 10) |
| `GATEWAY_PUNCH_MAX_AGE_DAYS` | punches older than this are held for HR review (default 35) |
| `GATEWAY_TRUSTED_PROXIES` | addresses or networks of reverse proxies in front of the gateway whose `X-Forwarded-For` is believed (default none) |
| `GATEWAY_RATE_LIMIT_PER_MIN` / `GATEWAY_FAILURE_LIMIT_PER_MIN` | requests, and refused requests, a minute per source address before HTTP 429 (defaults 600 and 60) |
| `GATEWAY_RAW_DIR` | raw archive directory; a relative path is relative to `server/` (default `data/raw`) |
| `GATEWAY_RAW_RETENTION_DAYS` | delete raw archive day files older than this many days, with an audit entry (default 0: keep them; preview with `manage.py raw_archive purge --keep-days N`) |
| `GATEWAY_ALLOW_DANGEROUS_COMMANDS` | `CLEAR DATA` is refused unless `true`; `SHELL`, firmware and file verbs are never allowed |
| `EMPORA_GATEWAY_HOST` | interface the gateway listens on (default `0.0.0.0`): set the address of the network card on the terminals' network |
| `GATEWAY_ALLOWED_HOSTS` | host names or addresses the terminals use for the gateway (default: any) |

### HTTPS

Without HTTPS, anyone on the office network can read sign-in passwords and session cookies. Serve the web app over
HTTPS before real use:

- **Docker:** start with `--profile tls` (see [Docker](#docker)); the bundled Caddy does the rest.
- **Scripts install:** run Caddy (or nginx) on the same machine and let only it reach the web app. A minimal Caddyfile:

  ```
  hr.example.com {
      tls internal              # or your e-mail address for a public Let's Encrypt certificate
      reverse_proxy 127.0.0.1:3000
  }
  ```

  Then set in `server/.env`: `EMPORA_HOST=127.0.0.1`, `TRUSTED_PROXIES=127.0.0.1`, `HTTPS_ONLY=true` and add
  `hr.example.com` to `ALLOWED_HOSTS`, and restart. With `tls internal` Caddy is its own certificate authority:
  install its root certificate (`caddy trust`, or copy `pki/authorities/local/root.crt` from Caddy's data folder) on
  every office computer and phone once, or browsers will warn.

`HTTPS_ONLY=true` turns on Secure cookies, the redirect from HTTP, HSTS for one hour (raise `SECURE_HSTS_SECONDS` once
everything works) and trust in the proxy's `X-Forwarded-Proto`. With it (and `DJANGO_DEBUG=false`, a long
`DJANGO_SECRET_KEY`), `manage.py check --deploy` reports only `security.W003` (by design: Empora checks each cookie
write's `Origin` or `Sec-Fetch-Site` instead of Django's CSRF token), the HSTS subdomain and preload notes
(`security.W005`, `W021`: set `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD` deliberately, for a public
domain only) and drf-spectacular schema notes. `manage.py check` warns (`empora.W001`) when `X-Forwarded-Proto` is
believed but `TRUSTED_PROXIES` is empty.

### Sign-in protection

- Each client network (an IPv4 address or an IPv6 /64, as seen through `TRUSTED_PROXIES`) may fail 30 sign-ins in
  15 minutes; then it gets `429` for a while. One person's typos never block anyone else.
- One e-mail address from one network is refused after 10 failures in 15 minutes or 30 in a day, with the same answer
  as a wrong password, so an attacker cannot tell when the limit is reached.
- After 10 wrong passwords in a row an account is paused for 15 minutes for new addresses only: from an address the
  person signed in from in the last 90 days it keeps working. The owner gets an e-mail and an in-app notice. Unknown
  accounts get the same answer and counting as known ones, and the password check takes as long (against a dummy
  hash). `manage.py reset_password` clears the pause and the counts.
- The counts live in the database (table `rate_limit_event`), so every web process and restart sees the same limits;
  a nightly job removes old rows.
- Sign-in from another site is refused (`403`); the sign-in endpoints accept only JSON. The session token is not in
  the sign-in answer: API clients that need it send `"returnToken": true` (and no `Sec-Fetch-Site` header).
- The second step of two-step sign-in counts against the same per-account limit. Signed in, a wrong current password
  or code (password change, new recovery codes, turning two-step sign-in off) is allowed 10 times in 15 minutes and
  30 times a day per account; then the action answers `429`.
- **Forgotten passwords.** HR resets them on Users & roles: a temporary password (one sign-in within a day, changed at
  that sign-in) or a single-use link (a day), shown once and never e-mailed. HR resets employees and managers; an
  account with administrator, HR or specialist rights needs an administrator, a group role needs a group
  administrator, and nobody resets their own. With `SMTP_URL` set, the sign-in page also offers "Forgot password?"
  (with the email, not the employee code, where HR resets the password or issues a new sign-in PIN): a link by e-mail
  that works once within 30 minutes, with the same answer whether or not the address has an account (10 requests per
  network in 15 minutes, 3 links per address an hour). A reset signs the account out everywhere, never turns off
  two-step sign-in, is audited without the secret, and the owner is told. Details:
  [account-recovery.md](docs/security/remediation/account-recovery.md).

### Notification webhooks

Webhook bridges receive a JSON `POST` (`{channel, to, title, body, template, payload, id}`) with:

```
X-Empora-Timestamp: 1790000000                    # Unix seconds
X-Empora-Delivery: <outbox id>                    # the same on every retry of one message: drop repeats
X-Empora-Signature: v1=<hex HMAC-SHA256(secret, "<timestamp>." + raw body)>
```

A bridge should recompute the signature over the raw body with its secret, compare it in constant time, and refuse
timestamps more than five minutes old. In Python:

```python
import hashlib, hmac, time
def genuine(secret: bytes, headers, raw_body: bytes) -> bool:
    ts = headers['X-Empora-Timestamp']
    mac = hmac.new(secret, ts.encode() + b'.' + raw_body, hashlib.sha256).hexdigest()
    return abs(time.time() - int(ts)) < 300 and hmac.compare_digest(headers['X-Empora-Signature'], 'v1=' + mac)
```

Addresses must be `https://` (plain `http` only to loopback or a host in `WEBHOOK_ALLOW_HTTP_HOSTS`); redirects are
not followed. A refused address fails each delivery with the reason, and `manage.py check` warns about it
(`empora.W002`) and about a webhook without a secret (`empora.W003`, sent unsigned).

## Groups of companies

Empora can run several companies of one group (a holding company and its sister companies) from one install, one
database and one sign-in. Each company keeps its own people, attendance, leave, payroll, documents and settings;
nothing of one company is visible from another, except in the group views below and only to the people allowed there.

> **Web app status.** The React app has the company switcher (sidebar and command palette) and the Group hub
> (`/group`: overview, people, reports, companies, access, transfers, policies). Not in it yet, only in the JSON API:
> choosing which company a fresh sign-in starts in, the switch that hides a company's pay from executives for a
> company admin who has no group role (group admins have it on the Group overview), and giving or removing access
> from the company's own Users page (the group admin does it in Group, Access).

- **The active company.** Every page works in one company at a time, shown with its name and code in the sidebar (and
  the mobile top bar). People with access to more than one company get a company switcher: it reloads the same page in
  the other company (or its hub's first page when the page showed one record). Roles and the employee record are those
  of the active company, so the same person can be HR in one company and an employee in another. Every query is scoped
  to the active company: an id of another company is "not found", on pages and JSON alike.
- **Access to a sister company.** A group admin gives a person of the group access to another company, with their
  roles there and, if they work there, their employee record there (Group, Access). People who leave lose access per
  company: the access whose employee record has ended stops counting, and the person can still sign in while they keep
  one company.
- **Group roles** give access to every company of the group, including companies added later: `group_admin` (admin in
  every company, plus group administration), `group_hr` (HR in every company, plus transfers) and `group_executive`
  (the read-only executive view everywhere).
- **Group dashboard** (`/group`): per company and for the group, in one screen: headcount (people employed today, as
  in Insights and the headcount report), joiners, leavers and
  probation reviews due; attendance today (present, late, absent, on leave) and open exceptions; approvals waiting;
  overtime this month; offline clock-in devices; expiring documents; and the latest locked pay run. Pay figures follow each company's policy: an admin can hide that company's pay from
  executives in group views.
- **Group directory** (`/group/people`): everyone in the companies the person may see, filterable by company, branch,
  department and employment type, with headcount by company, branch, department, gender and employment type.
- **Consolidated reports** (`/group/reports`): headcount, attendance summary, leave balances and usage, overtime,
  payroll summary (gross, SSF and PF, TDS and net of locked runs per BS month) and attrition, with the company as a
  column and a group total; on screen or as CSV.
- **Starting a group.** The admin of a company that is not in a group yet adds its first sister company (Group page, or
  `POST /api/v1/group/companies`): the group is created around their company and they become its first group admin.
- **Group administration** (group admins): add a company (seeded with the statutory defaults) or attach an existing
  standalone company you administer (Group, Companies); manage people's access and invite new people (Group, Access);
  copy policy templates (leave types, salary components and structures, approval flows, holidays, shifts and settings
  sections) from one company to others, with a preview of what would be created, overwritten or kept (Group, Policies).
- **Transfers between sister companies** (group HR and admins, Group, Transfers): the employment ends in the source
  company through the normal exit flow, a new employee record starts in the target on the effective date with the
  career history copied, leave balances carry over when the target company's rule allows it, the salary structure
  carries over when the target has one with the same code, and the person's sign-in follows. Both sides are audited
  and HR of the target is notified.
- **JSON** for Bearer-token clients: `/api/v1/me/companies` and `/api/v1/me/companies/switch`,
  `/api/v1/group/dashboard`, `/api/v1/group/reports/<kind>`, `/api/v1/group/roles`, and the group administration
  endpoints under `/api/v1/group/` (companies, access, transfers, transfer rules, policies); see `/api/docs`.

Payroll stays per company (each company runs, approves and locks its own pay runs, entirely by HR); the group views
only read locked results.

## Approvals and safeguards

Who may do what with pay, people and approvals.

- **Four-eyes safeguards (on by default).** Two company switches are on for every new company. A company that never
  saved them has them on too.
  - *A different HR user approves pay runs* (Settings > Company & rules > Payroll, `payroll.policy.separateApprover`).
    Nobody who created, calculated, overrode the pre-flight check of, added inputs to or reviewed a run approves it.
  - *Second HR approval for bank, ID, salary and job changes* (Employees > Org structure, `people.policy.makerChecker`).
    PAN, bank account, bank code and branch, new salary assignments, and career events with a pay or status effect
    (promotion, transfer, designation, grade or employment type change, salary revision, confirmation, separation,
    rehire) wait in the approval inbox until a different HR user approves them. The API answers `202` with the
    request. The employee form refuses those job and exit fields and points to the career history. The employee is
    told when their bank details change.
- **Who changes a safeguard.** Only an administrator changes the two switches or the roles that must use two-step
  sign-in. Switching a safeguard off (or dropping a role from the two-step requirement) needs a reason of at least 10
  characters. The reason is kept in the audit log, and the company's other administrators are notified. With a
  safeguard on and nobody else to approve, the refusal says what to do: add another HR user, or switch the safeguard
  off with a reason.
- **Nobody acts on their own record.** HR, payroll and attendance powers never apply to the user's own employee
  record, administrators included: pay, tax, leave, bank and ID details, career, exits, documents, attendance, the
  roster and their own claims. Another HR user does it, or the person asks through self-service.
- **Approvals.** Nobody decides two steps of the same request, decides their own request, or decides one they are a
  party to (the colleague in a shift swap). HR deciding a line manager's step, or an administrator deciding a step
  that is not theirs, is an override: it needs a reason, is marked on the decision and in the audit log, and is left
  out of "Approve all". A request type with no flow of its own follows the chain it ships with, and anything else
  goes to HR. Salary and career changes raised by HR are decided by HR only and stay hidden from the employee and
  their manager until they apply. Approval notices and reminders go only to people who may decide the step.
- **Accounts.** An exit date closes the linked sign-in once it passes. So only an administrator can close an
  administrator's account, only a group administrator can close (or reset, disable or re-role) the account of
  someone with a group role, and the last administrator who can sign in is never closed.
- **Statutory rules** (tax slabs, SSF/PF rates, minimum wage) are shared by every company on the install. A new
  version is added and approved, by two different people, either by platform administrators (group admins of a group
  that holds every company) in Payroll > Tax & SSF rules, or by the operator with `manage.py statutory_rules`.
  Payroll uses approved versions only.
- **Grievances** can be kept away from the HR users or committee members they are about (the filing form lists who
  would handle them). The grievance page stays available when the Help desk is switched off.

Existing companies keep the safeguard values they stored. Companies seeded with the switches off keep them off until
an administrator switches them on.

## Admin commands

Run from the repository root as `server/.venv/bin/python server/manage.py <command>` (or `cd server && .venv/bin/python manage.py …`).

| Command | What it does |
|---|---|
| `create_admin --email a@b.c [--name N] [--company DEMO]` | a new admin who must change the password at first sign-in; the password comes from `--password` or, better, `EMPORA_PASSWORD` in the environment (kept out of the process list) |
| `reset_password --email a@b.c` | new password (from `--password` or `EMPORA_PASSWORD`), clears the lockout, signs the user out everywhere and ends pending two-step sign-ins and reset links (audited; two-step sign-in stays on) |
| `create_company --code ACME --name "Acme Pvt. Ltd."` | a company with its default leave types, workflows and settings |
| `seed_defaults [--company DEMO]` | leave types, workflows, settings, rule versions, salary components (idempotent) |
| `statutory_rules inventory [--pending] [--key K] [--json]` | every statutory rule version: status, how and by whom it was approved, whether it is in force, how many pay runs used it |
| `statutory_rules add --key K --from-ad D --from-bs D --value-file F --by EMAIL` / `statutory_rules approve ID --by EMAIL` | the operator's path for install-wide rule versions: a new version waits for approval by a different account ([above](#approvals-and-safeguards)) |
| `seed_bs_calendar` | refresh the Bikram Sambat month table |
| `seed_demo --database-name <name> --yes` | the small demo set: company DEMO, a branch, a shift, two employees and a ZKTeco terminal DEMO-01, left pending (activate it with the address `127.0.0.1` to use the simulator) |
| `seed_demo_suite --database <url> --yes [--company DEMO] [--only a,b]` | sample data for every HR module ([below](#demo-data)) |
| `seed_demo_group --database <url> --yes [--sister DEMOSYS] [--sister-name N] [--group-name N] [--no-suite] [--only a,b]` | a demo group of two companies, both filled with sample data ([below](#a-demo-group-of-companies)) |
| `run_worker [--once --jobs a,b]` | the background worker: scheduler and task worker (forever, or one pass of the named jobs in this process) |
| `run_scheduler [--once]` | only the scheduler: enqueue the due jobs as tasks (`--once`: one tick, print the task ids) |
| `db_worker [--batch]` | a task worker (`django_tasks_db`) that runs queued tasks; run as many as needed next to one scheduler |
| `ensure_punch_partitions` | create the coming months' `punch_event` partitions (the worker does this nightly) |
| `reencrypt_data [--dry-run] [--only TABLE]` | after a data key is added: re-encrypt every encrypted column with the active version, in resumable batches with a verified sample ([KEY_MANAGEMENT.md](docs/security/KEY_MANAGEMENT.md) §1.1) |
| `rekey_pan_index` | after `PAN_INDEX_SCHEME=derived`: rewrite the PAN lookup index with its subkey (duplicate checks consult both meanwhile) |
| `provision_db_roles [--create-roles]` | grant the least-privileged roles their rights (Docker; script installs use `scripts/provision-db-roles.sh`; [DATABASE_ROLES.md](docs/security/DATABASE_ROLES.md)) |
| `verify_audit_chain [--json] [--anchor]` | check every audit row (links, hashes, MACs, the last anchor); `--accept ID --reason "..."` records an explained fault ([AUDIT_CHAIN.md](docs/security/AUDIT_CHAIN.md)) |
| `verify_signatures [--days N] [--public-key]` | check workflow decisions, pay-run approvals and gateway punches; exits 1 and raises a security alert if any does not verify |
| `template_sealing_key` | print `TEMPLATE_SEALING_PUBLIC_KEY` for the gateway (derived from the data key; not a secret) |
| `run_gateway [--port N] [--memory] [--check]` | the device gateway; `--check` builds it from the environment and exits; `--memory` runs it with an in-memory store |
| `gateway_simulate --url http://localhost:8080 --sn DEMO-01 --pin 1 --time "2026-09-21 10:17:03"` | a simulated terminal (`--vendor hikvision`, `--template`, `--poll N`) |
| `gateway_reconcile --all [--date YYYY-MM-DD]` | ask every active ADMS terminal to re-send a day's log; run it from cron at 01:00 |
| `spectacular --file ../docs/openapi.yaml` | regenerate the OpenAPI schema of the JSON endpoints |

Daily reconciliation from cron:
`0 1 * * * cd "<repo>/server" && .venv/bin/python manage.py gateway_reconcile --all >> ../logs/reconcile.log 2>&1`

## Demo data

`setup.sh --with-demo` loads the small demo set (company DEMO, Sita and Ram, terminal DEMO-01, which stays pending
until you activate it on the Devices page); without it, setup creates the DEMO company with no people or terminals. Never
load it on a live install: the demo terminal's serial is published here. On a database
that holds a fuller company (at least eight active employees and an HR or admin user who has set their password),
`seed_demo_suite` fills every HR module with realistic sample data: org structure and full profiles, career history,
documents, letters and policies, assets, onboarding and an exit, help-desk tickets, time tracking and timesheets, field
visits, breaks and a kiosk, a published roster with a shift swap, expense claims and trips, tax-saving declarations,
goals and a review cycle, courses and certificates, a hiring pipeline with an offer, announcements, kudos, a pulse
survey and a poll, and suggestions. It never touches payroll runs.

```sh
server/.venv/bin/python server/manage.py seed_demo_suite --database postgres://localhost:5433/empora_demo --yes
# the same, as a plain Python module:
cd server && .venv/bin/python -m demo --database postgres://localhost:5433/empora_demo --yes
```

It refuses to run unless the target database is named with `--database` and confirmed with `--yes`, and it refuses the
live database: the `DATABASE_URL` in the environment or `server/.env`, compared by host, port and database name.
Records are made through the same service functions the JSON API uses, as the HR user, the employees and their managers,
so every rule, workflow, audit entry and notification applies. Every employee without an account gets one with a
random password (reset one with `reset_password` to sign in as that person). Sections run in order, each in one
transaction, and each is recorded when it finishes (company setting `demo.suite`), so running the command again only
retries the sections that failed; `--only documents,engage` limits a run. A section whose module is switched off under
Settings, Features fails with "feature off".

### A demo group of companies

`seed_demo_group` sets up [a group of companies](#groups-of-companies) on a demo database:

```sh
server/.venv/bin/python server/manage.py seed_demo_group --database postgres://localhost:5433/empora_demo --yes
cd server && .venv/bin/python -m demo group --database postgres://localhost:5433/empora_demo --yes   # the same
```

- **Main company** (`--company`, default DEMO, created with the development seed when missing): staffed with fourteen
  people in four departments when it has fewer than eight, and its HR officer `laxmi@corevalley.test`.
- **Sister company** (`--sister DEMOSYS "Demo Systems Pvt. Ltd."`): added by that HR officer through the same service
  as the Group page's *Add a company*, so it gets the standard defaults; she becomes the group admin. It has its own
  twelve people and HR officer (`sabina@demosys.corevalley.test`).
- **One person in both companies**: the finance manager, Rajesh Karki, has an employee record in each company and one
  sign-in; the company switcher in the sidebar moves him between them.
- **A group executive**, `bhim@corevalley.test`, sees every company of the group on the Group overview, read-only.
- Then the demo suite runs for each company (`--no-suite` skips it, `--only` limits it).

Every account has a random password: set one with `reset_password --email <email>` to sign in as that person. The same
safety rules as `seed_demo_suite` apply (an explicit `--database`, `--yes`, never the live database), and running it
again adds only what is missing.

## Docker

```sh
cp infra/docker/env.example infra/docker/.env     # fill in the secrets, EMPORA_GATEWAY_BIND and EMPORA_SITE_ADDRESS
docker compose -f infra/docker-compose.yml --env-file infra/docker/.env --profile tls up -d --build
```

One image (`infra/docker/Dockerfile`, Python 3.13) runs as four services: `postgres` (PostgreSQL 18), `web` (port
3000), `worker` and `gateway` (port 8080). Nothing is published on every interface by default:

- `--profile tls` adds Caddy (`infra/docker/Caddyfile`), which serves the web app over HTTPS on ports 443 and 80
  (on every interface, or on `EMPORA_TLS_BIND`) at `EMPORA_SITE_ADDRESS`, with its own local certificate authority (`EMPORA_TLS=internal`; install its root certificate
  on office devices, from the `caddy-data` volume, `caddy/pki/authorities/local/root.crt`) or a public certificate
  (`EMPORA_TLS=<your e-mail>`). Set `HTTPS_ONLY=true` and `ALLOWED_HOSTS` to the site address. The web app trusts
  forwarded headers only from Caddy's fixed address on the `edge` network (`TRUSTED_PROXIES`, `EMPORA_EDGE_SUBNET`).
- The web container's plain-HTTP port 3000 is published on `127.0.0.1` only (`EMPORA_WEB_BIND`); the container warns at
  start-up while `HTTPS_ONLY` is off.
- The gateway's port 8080 is published only on `EMPORA_GATEWAY_BIND`, which must be set: the address of the network
  card the terminals reach (`127.0.0.1` when none connect).
- Base images are pinned by digest and Python packages by hash (`server/requirements.lock`, written by
  `scripts/lock_requirements.py`); npm packages install without running their scripts.

The `split` profile adds a `scheduler` and `tasks` workers to run in place of the worker:
`docker compose -f infra/docker-compose.yml --env-file infra/docker/.env --profile split up -d --build --scale worker=0 --scale tasks=3`.
On every start the web container waits for the database, applies migrations and the idempotent seeds for the company in
`COMPANY_CODE` (created empty if it does not exist; demo people and terminals are never loaded, so run `manage seed_demo
--database-name empora --yes` yourself for a trial), and creates the admin named in `EMPORA_ADMIN_EMAIL` /
`EMPORA_ADMIN_PASSWORD` if it does not exist; the worker and the gateway start once the web container is healthy. The
gateway's raw archive is the `gateway-raw` volume; the database is `pgdata`. Admin commands run through the same image:
`docker compose -f infra/docker-compose.yml run --rm -e EMPORA_PASSWORD=<new> web manage reset_password --email admin@empora.local`.

## Repository map

| Path | What |
|---|---|
| `server/config/` | settings (reads `server/.env`), the web URLconf, the gateway URLconf, WSGI |
| `server/engines/` | `bs_calendar` (2000–2090 BS, i.e. 1943–2034 AD; 2084 onward projected), `attendance` (the day engine), `payroll` (formula DSL, tax schedules, 28 golden fixtures); pure Python, checked against fixtures recorded from the original engines |
| `server/empora/db/` | models for every table (TextChoices for every constrained column, company-scoped managers) and the migrations |
| `server/empora/core/`, `server/empora/web/` | crypto, sessions and roles, companies and groups, audit log, clock, errors, DRF base classes; middleware, serving the web app |
| `server/empora/<module>/` | one app per module: services, serializers, `api.py` (DRF views), `urls.py`, jobs; templates only for printable HTML (certificates, offer letters, review print-outs) |
| `frontend/` | the React web app (plain JavaScript); `server/frontend_build/` is its committed production build |
| `server/empora/group/`, `server/empora/group_admin/` | group views and group administration |
| `server/demo/` | the demo seeders: the demo suite, the demo roster and the demo group of companies |
| `server/tests/` | pytest suites, one folder per app; `tests/parity/` holds the engine fixtures |
| `scripts/` | `setup.sh`, `start.sh`, `stop.sh`, `run.sh`, `install-service.sh`, `update.sh`, `build-frontend.sh` (shared helpers in `lib.sh`), `django_ops.py` (helpers they use), `django_routes.py` (URL map), `api_reference.py` (writes `docs/api.md` from `docs/openapi.yaml`) |
| `infra/` | Docker image (`infra/docker/`) and compose stack (`infra/docker-compose.yml`) |
| `docs/` | developer guide, API reference and schema, gateway guide, ADRs, migration record |

## Verification

```sh
cd server
DJANGO_TEST_DATABASE=empora_test .venv/bin/pytest -q          # the test runner creates and drops this database
.venv/bin/python manage.py check && .venv/bin/python manage.py makemigrations --check --dry-run
```

The suite covers the engines (property tests, golden fixtures and exact parity with fixtures recorded from the original
TypeScript engines), the gateway, every module's services, the JSON endpoints, serving the web app, roles and scoping, and the
groups of companies (`tests/multicompany`, `tests/group`, `tests/group_admin`, and `tests/scenario`, which walks a
holding group of three companies end to end: policies copied, hiring, a manager in two companies, attendance upload
and payroll in each company, a transfer, leave approvals, and every group figure checked against the company pages). See `docs/DEVELOPMENT.md` for running it in parallel.

## Operations notes

- The web process does not run the background worker; `start.sh`, the boot services and the Docker stack run it as its
  own process (or, split, as a scheduler and task workers). Several workers or schedulers (or a web process started
  with `RUN_WORKER=true` where the WSGI entry point starts one) never do the same work twice: each scheduler tick and
  each job takes a PostgreSQL advisory lock. Finished task results are pruned daily.
- The web app and static files are served by the web process itself (WhiteNoise), so a single machine needs no web
  server in front. The files under `/assets/` carry a content hash in their names and are cached for a year;
  `index.html`, `sw.js` and the manifest are revalidated on every load, so a release reaches browsers on their next
  page load.
- Logs are written to `logs/<service>.log` (`web`, `worker` or `scheduler` and `tasks*`, `gateway`; owner-only: they
  hold employee names and request details).
- The gateway's raw archive (`server/data/raw`) no longer keeps templates, pictures, device passwords or card numbers,
  and its files are owner-only. Clean the files written before that with `manage.py raw_archive scrub` (a report;
  `--apply` cleans them), and see [docs/gateway.md](docs/gateway.md#raw-archive) for retention.
- **Retention schedule:** the worker's nightly `retention` job deletes leavers' biometric templates (30 days after
  exit), daily attendance records (5 years) and payslips (7 years), but only in the categories HR has signed off under
  **Settings → Privacy & retention**. Until then every night is a dry run whose report HR is asked to review; each
  deletion and sign-off is audited, and a failed run changes nothing and e-mails HR and administrators. The horizons
  are the plan's recommendations, to be confirmed with counsel
  ([remediation notes](docs/security/remediation/WP6a-privacy.md)).
- Back up the database and the gateway's raw archive (`server/data/raw`), and keep `server/.env` and
  `server/gateway.env` in the password manager: without `DATA_ENCRYPTION_KEY` (and every version in
  `DATA_ENCRYPTION_KEYS`) a database backup cannot be read. Keep a retired key version as long as a backup uses it.

## Upgrade notes

### The rename from Hajiri to Empora

The product, the Python package (`server/empora`), the app label, the settings (`EMPORA_*`), the headers
(`X-Empora-*`), the session cookie (`empora_session`), the boot services and the Docker database and roles now carry
the name Empora. What an existing install needs:

- **Every install:** nothing by hand for the database. `manage.py migrate` (which `update.sh` and the Docker
  entrypoint run) first moves a database's migration log and content types from the label `hajiri` to `empora`, once.
  Everyone signs in again once, since the session cookie has a new name.
- **Native install:** `update.sh` reinstalls the boot services under their new names (`com.empora.*`,
  `empora-*.service`) and removes the old ones. `server/.env` keeps working as it is; rename any `HAJIRI_*` line in it
  to `EMPORA_*`.
- **Docker install:** after pulling, run `./scripts/rename-docker-database.sh` once, before starting the app again. It
  renames the database and roles (`hajiri`, `hajiri_app`, `hajiri_gateway` to `empora`, ...) and the `HAJIRI_*` keys of
  `infra/docker/.env`, keeping the data, passwords and volumes.
- **Webhooks:** receivers must read `X-Empora-Signature`, `X-Empora-Timestamp` and `X-Empora-Delivery`.
- **Kept on purpose:** the labels that key stored data (the key-derivation salt and info, the recovery-code salt, the
  token hash key, the template-sealing info and the approval and audit-chain domains) keep the old name, since changing
  them would make encrypted fields, signatures and the audit chain unreadable. Text already stored in a database
  (rule notes, holiday notes) is left as it was written.


### Keys, database roles and integrity (Phase 2, WP6 and WP7)

No key, pepper or credential changes, and every existing ciphertext, password, recovery code, badge and signature
keeps working. Run `manage.py migrate` (the scripts and the Docker web container do it on start); the
`audit_integrity` migration records the audit log's cut-over and its historical forks. Then, when convenient
(`manage.py check --deploy` lists what is still open;
[details](docs/security/remediation/WP6b-WP7-crypto-db.md#after-upgrading-operations-checklist)):

- **Anchor the audit log** outside the database: `AUDIT_ANCHOR_EMAILS=admins` and/or `AUDIT_ANCHOR_FILE`.
- **Pin the gateway signing key:** `run_gateway --check` prints its id; put it in `GATEWAY_TRUSTED_SIGNING_KEYS`.
- **Least-privileged database roles** (recommended): `scripts/provision-db-roles.sh`, or the two
  `EMPORA_*_DB_PASSWORD` settings with Docker ([DATABASE_ROLES.md](docs/security/DATABASE_ROLES.md)).
- **Take the data key off the gateway:** re-run `./scripts/setup.sh` (it adds `TEMPLATE_SEALING_PUBLIC_KEY` to
  `server/gateway.env`), restart, then delete `DATA_ENCRYPTION_KEY` from that file. Docker: set
  `TEMPLATE_SEALING_PUBLIC_KEY` to what `docker compose ... run --rm web manage template_sealing_key` prints.
- **The gateway now refuses to start without `GATEWAY_SIGNING_KEY`** outside development mode. `setup.sh` has always
  written one and `update.sh` adds one where a hand-made `server/gateway.env` has none; Docker already required it.
- **Kiosk tickets** changed format: a kiosk sign-in in progress at the moment of the upgrade has to identify again.
- **API clients** reading approval signatures: pay runs and workflow decisions now carry `ed25519:k<version>:<base64>`
  (decisions recorded before keep their 64-hex value).

### Sign-in and deployment hardening (Phase 2, WP4 and WP5)

Run `manage.py migrate` (new table `rate_limit_event`; the scripts and the Docker web container do it on start). Then:

- **Behind a reverse proxy, set `TRUSTED_PROXIES`** (e.g. `127.0.0.1`). Until you do, every visitor appears to come
  from the proxy: sign-in and careers limits then count everyone together. `X-Forwarded-For` from anyone else is
  ignored, and a wildcard is refused at start-up.
- **Docker: set `EMPORA_GATEWAY_BIND`** in `infra/docker/.env` (Compose refuses to start without it), and note that
  port 3000 is now published on `127.0.0.1` only: start with `--profile tls` (and set `EMPORA_SITE_ADDRESS`,
  `ALLOWED_HOSTS`, `HTTPS_ONLY=true`), or set `EMPORA_WEB_BIND=0.0.0.0` to keep plain HTTP on the network for now
  (the container warns). `COOKIE_SECURE` left blank now follows `HTTPS_ONLY`.
- **Webhooks:** `http://` addresses to other computers stop working (deliveries fail with the reason; `manage.py
  check` warns). Use `https://`, or list the host in `WEBHOOK_ALLOW_HTTP_HOSTS`. Set a secret per webhook and have the
  bridge check `X-Empora-Signature` ([Notification webhooks](#notification-webhooks)).
- **API clients that read `token` from `POST /api/v1/auth/login`** must now send `"returnToken": true`; the sign-in
  endpoints take only JSON, and a cross-site sign-in gets `403`.
- **Cookie writes** must carry an `Origin` of this site (or a `CORS_ORIGINS` / `CSRF_TRUSTED_ORIGINS` entry) or
  `Sec-Fetch-Site: same-origin`; current browsers send at least one of them. A write with neither is refused.
- **Passwords:** new and changed passwords are checked against 20,000 common passwords, keyboard runs, repeats and the
  person's name or e-mail. Existing passwords keep working.
- **Kiosk PINs:** wrong PINs pause a PIN on one tablet only and every failure gets the same message (no "tries left").
- **Careers:** applications are limited per client network and per day, CVs with scripts, attachments or encryption are
  refused, and applications to open jobs untouched past the retention period are now purged nightly (preview with
  `manage.py purge_candidates --dry-run`; `HIRING_PURGE_STALE_APPLICATIONS=false` to keep them).
- **`/health`** answers only `{"ok": true}` (or `503 {"ok": false}`) unless an admin is signed in.
- **Docker image:** Python packages now install from `server/requirements.lock` with hashes; after changing
  `server/requirements.txt`, run `scripts/lock_requirements.py`. Base images are pinned by digest: update tag and
  digest together.
- **Updates:** `UPDATE_VERIFY_SIGNATURES=true` makes `update.sh` accept only signed commits (once releases are signed).
  The systemd units are re-written with sandboxing when you re-run `./scripts/install-service.sh`.

## Web app

The web app is the React app in `frontend/` (React 19, Mantine, react-router, BS date pickers; plain JavaScript, no
TypeScript). `vite build` writes it to `server/frontend_build/`, which is **committed**: `setup.sh`, `start.sh`,
`update.sh` and the boot services serve it as it is and never need Node.js. Django answers `index.html` for every
address outside `/api/` and `/static/` (React Router shows the page, including the sign-in page and the old
addresses it redirects), and WhiteNoise serves the build's files at the site root (`/assets/*`, `sw.js`,
`manifest.webmanifest`, icons). The pages send the same Content-Security-Policy the TypeScript API sent.

| Task | Command |
|---|---|
| Rebuild after changing `frontend/` (Node.js 20.19+ or 22.12+) | `./scripts/build-frontend.sh`, then commit `server/frontend_build/` with the change |
| Develop with hot reload | Django on :3000 (`cd server && DJANGO_DEBUG=true .venv/bin/python manage.py runserver 3000`) and `cd frontend && npm ci && npm run dev`; open http://localhost:5173 (Vite proxies `/api` and `/health` to :3000; `API_URL=...` points it elsewhere) |
| Unit tests of the web app | `cd frontend && npx vitest run` |
| Check that every API call of the web app has a Django endpoint | `cd server && .venv/bin/pytest -q tests/web/test_frontend_api_paths.py` (reads `frontend/src`, no Node needed) |
| Browser tests (every route for every role, and the main flows) | `tests/e2e/`, see `docs/DEVELOPMENT.md` |

`update.sh` rebuilds the web app only when Node.js is installed and the pulled commits changed `frontend/` without a
new build, then restarts the services; the Docker image builds it in a Node stage. Restart the web process after
any rebuild: WhiteNoise lists the build's files when it starts, so files of a newer build are served from the folder
by a fallback (`empora.web.views.build_asset`), and a file deleted by the rebuild answers an error until the restart.
Open tabs whose old files are gone reload themselves once (`vite:preloadError` in `frontend/src/main.jsx`).

**The API contract.** The React app was written against the TypeScript API (git history, commit `65a9079`:
`apps/api/src/modules/<module>/routes.ts`, `docs/api.md`, `apps/api/test/*.test.ts`). Django keeps those paths,
methods, query parameters, bodies, JSON field names, status codes and the error JSON (`{error, details}` or
`{error, issues}`). All 665 routes of the TS API resolve to a Django view that answers their method; the React app
calls about 650 of them plus the groups-of-companies endpoints (`/api/v1/me/companies...`, `/api/v1/group/...`),
which are Django's own.

## Known gaps and assumptions

The open items of the move to Django and back to the React web app (group screens still missing in the React app,
the uncommitted build, leftover code) are listed in `docs/django-migration.md`, "Remaining gaps after the React
return".

These are documented in code comments and plan.md section 18, and need a decision or real hardware:

- Statutory interpretation choices to confirm with a chartered accountant: employer SSF contribution counted as taxable
  income; SST waiver for SSF, PF and CIT contributors; disability deduction; remote-area figures.
- Golden payroll fixtures are engine snapshots, not accountant-signed; a two-cycle parallel run is still required before
  payroll go-live (plan section 15).
- BS 2084 to 2090 month lengths are projections and must be verified against the official calendar when it is
  published. The built-in public holiday list covers BS 2083 only; add later years under Settings, Holidays.
- Terminal protocol details (ZKTeco status/verify codes, template layouts, Hikvision field names) come from community
  sources and must be verified on purchased units; the ZKTeco comm key is not validated (VLAN and serial allow-list are
  the controls).
- The SSF sheet layout follows a single vendor source and needs confirmation against the SSF portal.
- SMS and push are delivered through webhook bridges; there is no built-in SMS provider client.
- The Docker image, the boot-service script and the Linux branches of `setup.sh` have not been run on real
  infrastructure yet (`docs/django-migration.md`); try them on a test machine first.
- Passkeys/FIDO2, OpenBao key management and a native mobile app are not built; the web app is responsive, installable
  as an app on phones (PWA) and covers the employee and manager flows. Uploaded files are stored encrypted in PostgreSQL.
- New tax rules (donations, medical credit, remote area) and optimum CIT follow the Income Tax Act as read here and are
  marked "confirm with your accountant" in the app.
