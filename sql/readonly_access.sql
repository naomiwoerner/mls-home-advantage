-- readonly_access.sql - Step 7: read-only database login for the app and the
-- instructor (role mls_readonly). Safe to rerun.
--
-- What the role can do: read the 4 tables and the 3 views. Nothing else:
-- no INSERT, UPDATE, DELETE, no CREATE, no TRUNCATE.
--
-- Why policies are needed, not only GRANTs: Row Level Security is on for all
-- four tables and there are no policies, so every role except the table owner
-- sees zero rows. The views use security_invoker = true, so they check the
-- caller's rights too and would also come back empty. The SELECT policies
-- below open the tables for reading to mls_readonly only. Supabase's API roles
-- (anon, authenticated) stay blocked, as before.
--
-- When to run:
--   * once by hand in the Supabase SQL Editor (creates the role), then set the
--     password there with one ALTER ROLE line (see the end of this file);
--   * after every rebuild: run_pipeline.py runs this file after 05_load.py,
--     because 05_load.py --reset drops the tables, and with them their GRANTs
--     and policies. The role itself and its password are not affected.
--
-- The password is never stored in this file or in the repository.

-- 1. Role (created without a password; NOLOGIN until the password is set)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mls_readonly') THEN
        CREATE ROLE mls_readonly NOLOGIN;
    END IF;
END
$$;

-- Extra safety settings for every session of this role
ALTER ROLE mls_readonly SET default_transaction_read_only = on;  -- even a GRANT mistake cannot write
ALTER ROLE mls_readonly SET statement_timeout = '30s';           -- a runaway query stops after 30 s
ALTER ROLE mls_readonly SET idle_in_transaction_session_timeout = '60s';

-- 2. Read access to the schema, tables and views
GRANT USAGE ON SCHEMA public TO mls_readonly;
GRANT SELECT ON team, stadium, game, game_weather TO mls_readonly;
GRANT SELECT ON team_home_base, game_conditions, game_analysis TO mls_readonly;

-- 3. Row Level Security: allow mls_readonly to read every row (read only)
DROP POLICY IF EXISTS mls_readonly_select ON team;
DROP POLICY IF EXISTS mls_readonly_select ON stadium;
DROP POLICY IF EXISTS mls_readonly_select ON game;
DROP POLICY IF EXISTS mls_readonly_select ON game_weather;
CREATE POLICY mls_readonly_select ON team         FOR SELECT TO mls_readonly USING (true);
CREATE POLICY mls_readonly_select ON stadium      FOR SELECT TO mls_readonly USING (true);
CREATE POLICY mls_readonly_select ON game         FOR SELECT TO mls_readonly USING (true);
CREATE POLICY mls_readonly_select ON game_weather FOR SELECT TO mls_readonly USING (true);

-- ---------------------------------------------------------------------------
-- Set the password ONCE, by hand, in the Supabase SQL Editor (not saved here).
-- Do not save that line as a snippet. Use a long random password without
-- @ : / ? # characters (they would have to be escaped in the connection URL):
--
--   ALTER ROLE mls_readonly WITH LOGIN PASSWORD 'paste-the-password-here';
--
-- Connection string for .env (Session pooler; same host as DATABASE_URL,
-- only the user name and password change):
--   READONLY_DATABASE_URL=postgresql://mls_readonly.[PROJECT-REF]:[PASSWORD]@[POOLER-HOST]:5432/postgres
--
-- To remove the login later:
--   ALTER ROLE mls_readonly NOLOGIN;
-- ---------------------------------------------------------------------------
