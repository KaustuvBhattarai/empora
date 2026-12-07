-- Least-privileged database roles for Empora (SEC-B-13, SEC-C-08, SEC-B-08). docs/security/DATABASE_ROLES.md.
--
-- Plain SQL, run connected to the Empora database after `manage.py migrate`, with three settings naming the roles:
--   empora.owner_role, empora.runtime_role, empora.gateway_role (empty: no gateway role)
-- Runners: scripts/provision-db-roles.sh (psql as a PostgreSQL superuser, settings through PGOPTIONS) and
-- `manage.py provision_db_roles` (the Docker entrypoint, whose owner role is the container's superuser). Idempotent: run
-- it again after an upgrade that adds tables. It never drops anything, never changes a password and never alters the
-- owner role; it refuses a runtime or gateway role that is privileged or owns objects. Run by the owner alone (not a
-- superuser) it applies the grants and skips what needs a superuser (creating roles, moving ownership, DDL alerts).
--
--   owner role:    owns every table, sequence and function in schema public; `manage.py migrate` connects with it
--                  (MIGRATE_DATABASE_URL). Usually the role the install already uses.
--   runtime role:  what the web app, worker and task workers connect with (DATABASE_URL): SELECT, INSERT, UPDATE and
--                  DELETE on tables, nothing else; audit_log only through the SECURITY DEFINER functions; punch_event
--                  append-only; never TRUNCATE; owns nothing.
--   gateway role:  the device gateway (GATEWAY_DATABASE_URL): only the tables and columns it reads and writes; no user,
--                  salary or personal tables, no template ciphertexts, no audit_log (its audit events are queued in
--                  gateway_audit_event for the worker).

DO $provision$
DECLARE
  owner text := current_setting('empora.owner_role');
  app text := current_setting('empora.runtime_role');
  gw text := nullif(current_setting('empora.gateway_role', true), '');
  super boolean := (SELECT rolsuper FROM pg_roles WHERE rolname = current_user);
  managed text;
  r record;
  kind text;
BEGIN
  IF owner = '' OR app = '' OR owner = app OR owner = gw OR app = gw THEN
    RAISE EXCEPTION 'owner_role, runtime_role and gateway_role must be set and different';
  END IF;
  IF to_regprocedure('public.hj_audit_append(bigint, timestamptz, uuid, text, text, text, jsonb, jsonb, text)') IS NULL
     OR to_regclass('public.gateway_audit_event') IS NULL OR to_regclass('public.punch_signing_key') IS NULL THEN
    RAISE EXCEPTION 'the schema is older than this script: run manage.py migrate first';
  END IF;

  -- 1. Roles. The owner is created if missing (a new dedicated owner) and otherwise left as it is.
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = owner) THEN
    EXECUTE format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', owner);
  ELSIF NOT super AND current_user <> owner THEN
    RAISE EXCEPTION 'run this as a superuser or as the owner role %', owner;
  END IF;
  FOREACH managed IN ARRAY array_remove(ARRAY[app, gw], NULL) LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = managed) THEN
      EXECUTE format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT',
                     managed);
    ELSIF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = managed
                  AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
      RAISE EXCEPTION 'role % is privileged (superuser, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS); choose a new role name', managed;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class WHERE relowner = (SELECT oid FROM pg_roles WHERE rolname = managed))
       OR EXISTS (SELECT 1 FROM pg_proc WHERE proowner = (SELECT oid FROM pg_roles WHERE rolname = managed)) THEN
      RAISE EXCEPTION 'role % owns objects; the runtime and gateway roles must own nothing', managed;
    END IF;
  END LOOP;

  -- 2. Ownership: every relation and function of schema public belongs to the owner (extension members excepted).
  -- Only a superuser can move objects owned by others; run by the owner alone, there is nothing it may move.
  IF super THEN
    FOR r IN
      SELECT c.oid, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f') AND c.relowner <> owner::regrole
        AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('e', 'a', 'i'))
    LOOP
      kind := CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
                             WHEN 'f' THEN 'FOREIGN TABLE' ELSE 'TABLE' END;
      EXECUTE format('ALTER %s %s OWNER TO %I', kind, r.oid::regclass, owner);
    END LOOP;
    FOR r IN
      SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
      WHERE n.nspname = 'public' AND p.proowner <> owner::regrole
        AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')
    LOOP
      EXECUTE format('ALTER ROUTINE %s OWNER TO %I', r.oid::regprocedure, owner);
    END LOOP;
  END IF;

  -- 3. Database and schema access. Nobody but the owner creates objects in public.
  EXECUTE 'REVOKE CREATE ON SCHEMA public FROM PUBLIC';
  EXECUTE format('GRANT USAGE, CREATE ON SCHEMA public TO %I', owner);
  FOREACH managed IN ARRAY array_remove(ARRAY[app, gw], NULL) LOOP
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), managed);
    EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', managed);
    EXECUTE format('REVOKE CREATE ON SCHEMA public FROM %I', managed);
  END LOOP;

  -- 4. Runtime role: DML on every table, then the append-only and owner-only tables narrowed.
  EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', app);
  EXECUTE format('REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM %I', app);
  EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', app);
  -- The audit log is appended to only through hj_audit_append (SECURITY DEFINER, owned by the owner).
  EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON public.audit_log FROM %I', app);
  EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON public.django_migrations FROM %I', app);
  FOR r IN SELECT 'public.punch_event'::regclass AS rel
           UNION ALL SELECT inhrelid::regclass FROM pg_inherits WHERE inhparent = 'public.punch_event'::regclass
  LOOP
    EXECUTE format('REVOKE UPDATE, DELETE ON %s FROM %I', r.rel, app);
  END LOOP;
  -- The verifier's checkpoints come from the migrations and hj_accept_audit_row; alerts only from SECURITY DEFINER
  -- functions (event triggers, hj_security_alert). The runtime role may read both and only mark alerts notified.
  EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON public.audit_chain_checkpoint FROM %I', app);
  -- Gateway signing keys are recorded by the gateway alone: a key the runtime role could add would make punches it
  -- forged verify (SEC-B-16).
  EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON public.punch_signing_key FROM %I', app);
  EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON public.security_alert FROM %I', app);
  EXECUTE format('GRANT UPDATE (notified_at) ON public.security_alert TO %I', app);
  -- Append-only tables of the other modules: read and add rows, never change or remove one. Every table's decision is
  -- in server/empora/db/privileges.py; a table listed there as narrower gets its line here too (the run as the runtime
  -- role checks that the two agree). A table that does not exist yet is skipped.
  FOR r IN SELECT to_regclass(v.t) AS rel FROM (VALUES ('public.salary_assignment_history'), ('public.bs_calendar_month'),
                                                 ('public.audit_context'), ('public.signature_event')) AS v(t)
           WHERE to_regclass(v.t) IS NOT NULL
  LOOP
    EXECUTE format('REVOKE UPDATE, DELETE ON %s FROM %I', r.rel, app);
  END LOOP;
  -- Records kept for good: added and updated (a status, a withdrawal), never removed by the application. Password
  -- reset links are marked used or revoked, never removed (docs/security/remediation/account-recovery.md).
  FOR r IN SELECT to_regclass(v.t) AS rel
             FROM (VALUES ('public.holiday_calendar'), ('public.holiday_adjustment'),
                          ('public.bs_calendar_correction'), ('public.password_reset_token'),
                          ('public.flexi_settlement'),
                          ('public.leave_encashment')) AS v(t)
           WHERE to_regclass(v.t) IS NOT NULL
  LOOP
    EXECUTE format('REVOKE DELETE ON %s FROM %I', r.rel, app);
  END LOOP;
  -- Tables the owner creates in later migrations get the same DML grants (and the gateway role nothing), and its new
  -- functions are executable by the runtime role even when their migration revokes them from PUBLIC (as each SECURITY
  -- DEFINER function's does), so an upgrade never needs this script to keep the application working. A new table that
  -- must be narrower is narrowed when this script runs again after migrate (the Docker web container on every start,
  -- scripts/update.sh as the owner); until then the nightly privilege check reports it.
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
                 owner, app);
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I', owner, app);
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO %I', owner, app);

  -- 5. The SECURITY DEFINER entry points (owned by the owner): only the runtime role may call them. The gateway calls
  -- none (the worker appends its audit events).
  FOR r IN
    SELECT p.oid::regprocedure AS fn FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public' AND p.prosecdef AND p.prorettype <> 'event_trigger'::regtype
  LOOP
    EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', r.fn);
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO %I', r.fn, app);
  END LOOP;

  -- 6. Gateway role: its own tables, and only the columns it needs of the others.
  IF gw IS NOT NULL THEN
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', gw);
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', gw);
    EXECUTE format('GRANT SELECT ON public.device, public.device_user_map, public.consent_record TO %I', gw);
    EXECUTE format('GRANT UPDATE (last_seen_at, last_handshake_at, push_version, fw_version, attlog_stamp, oplog_stamp, '
                   'clock_drift_sec, last_source_ip, source_cidr, source_learned_at, source_confirmed_at, '
                   'source_confirmed_by, source_refused_ip, source_refused_at) ON public.device TO %I', gw);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.device_command, public.recompute_queue TO %I', gw);
    EXECUTE format('GRANT SELECT, INSERT ON public.punch_quarantine TO %I', gw);
    FOR r IN SELECT 'public.punch_event'::regclass AS rel
             UNION ALL SELECT inhrelid::regclass FROM pg_inherits WHERE inhparent = 'public.punch_event'::regclass
    LOOP
      EXECUTE format('GRANT SELECT, INSERT ON %s TO %I', r.rel, gw);
    END LOOP;
    EXECUTE format('GRANT INSERT ON public.biometric_template TO %I', gw);
    EXECUTE format('GRANT SELECT (id, employee_id, device_user_pin, modality, vendor_format, key_version, aad_hash, '
                   'enrolled_on_device_id, consent_id, created_at, shredded_at) ON public.biometric_template TO %I', gw);
    EXECUTE format('GRANT SELECT (id, company_id, status) ON public.employee TO %I', gw);
    EXECUTE format('GRANT SELECT (id, company_id, start_ad, end_ad, attendance_locked_at, attendance_cutoff) ON public.payroll_period TO %I', gw);
    EXECUTE format('GRANT SELECT (id, employee_id, local_date, version, locked_at) ON public.attendance_day TO %I', gw);
    -- A terminal user number for every terminal of a branch, the fallback after device_user_map (industrial baseline).
    EXECUTE format('GRANT SELECT (branch_id, device_user_pin, valid, employee_id) ON public.branch_device_user TO %I', gw);
    -- What it would audit goes to a queue the worker appends to the audit log (it has no access to audit_log). It may
    -- only add to that queue, not read it.
    EXECUTE format('GRANT INSERT ON public.gateway_audit_event TO %I', gw);
    -- The public key its punches name (SEC-B-16); only the gateway records keys.
    EXECUTE format('GRANT SELECT, INSERT ON public.punch_signing_key TO %I', gw);
  END IF;
END
$provision$;

-- 7. DDL alerts (SEC-B-08): schema changes to the audit and punch tables, their triggers and the integrity functions are
-- recorded in security_alert (the worker tells the administrators). Event triggers need a superuser; the functions they
-- call come from the migrations (hj_record_ddl, hj_record_drop).
DO $alerts$
BEGIN
  IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
    RAISE NOTICE 'not a superuser: DDL alerts (event triggers) skipped; run scripts/provision-db-roles.sh as a superuser';
  ELSIF to_regprocedure('public.hj_record_ddl()') IS NULL THEN
    RAISE NOTICE 'hj_record_ddl() is missing: run manage.py migrate first, then this again for the DDL alerts';
  ELSE
    DROP EVENT TRIGGER IF EXISTS hj_ddl_alert;
    DROP EVENT TRIGGER IF EXISTS hj_drop_alert;
    CREATE EVENT TRIGGER hj_ddl_alert ON ddl_command_end EXECUTE FUNCTION public.hj_record_ddl();
    CREATE EVENT TRIGGER hj_drop_alert ON sql_drop EXECUTE FUNCTION public.hj_record_drop();
  END IF;
END
$alerts$;
