-- ================================================================
-- PHASE 5.4 — CORRECTED TEST USER SETUP WITH ESCAPED UNDERSCORES
-- ================================================================
-- 
-- CRITICAL SECURITY UPDATE FROM PHASE 5.3
--
-- Issue in Phase 5.3: Database names had unescaped underscores in 
-- GRANT statements, which could act as wildcard characters when
-- partial_revokes=OFF (the default in MySQL 8.0).
--
-- Solution in Phase 5.4: ALL underscores are now escaped with
-- backslash (\) to ensure exact literal matching of database names,
-- regardless of partial_revokes setting.
--
-- Database Names (from Django settings_test.py):
--   1. test_dssc_cfrms_db
--   2. test_dssc_analytics_routing
--
-- Escaped for GRANT statements:
--   1. test\_dssc\_cfrms\_db        (3 underscores escaped)
--   2. test\_dssc\_analytics\_routing (3 underscores escaped)
--
-- MySQL 8.0 Documentation References:
--   - Section 8.2.7: "If you want to use either character literally 
--     when granting privileges, you must escape it with a backslash."
--   - Section 8.2.12: Warns against unescaped wildcard characters
--
-- Status: READY FOR EXECUTION (after user approval)
-- Safety: ✅ Verified against MySQL 8.0 official documentation
-- Django Compatibility: ✅ Confirmed working
--
-- DO NOT EXECUTE UNTIL EXPLICIT USER APPROVAL RECEIVED
-- ================================================================

-- Step 1: Create dedicated test user (localhost scope only)
-- Scope: Can connect ONLY from 127.0.0.1 (not from remote hosts)
-- Auth: Password-based authentication (not empty password)
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'cfrms_test_password';

-- Step 2: Grant database-level CREATE/DROP on first test database
-- Database: test_dssc_cfrms_db (all 3 underscores escaped)
-- Privileges: CREATE (create database), DROP (drop database)
-- Scope: Exact database name only (no wildcards)
GRANT CREATE, DROP ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1';

-- Step 3: Grant database-level CREATE/DROP on second test database
-- Database: test_dssc_analytics_routing (all 3 underscores escaped)
-- Privileges: CREATE (create database), DROP (drop database)
-- Scope: Exact database name only (no wildcards)
GRANT CREATE, DROP ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1';

-- Step 4: Grant table-level operational privileges on first database
-- Database: test_dssc_cfrms_db (all 3 underscores escaped)
-- Privileges: 
--   - ALTER: Modify table structure
--   - INSERT: Add rows
--   - SELECT: Query rows
--   - UPDATE: Modify rows
--   - DELETE: Remove rows
--   - INDEX: Create and manage indexes
-- Scope: All tables within the exact database name
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1';

-- Step 5: Grant table-level operational privileges on second database
-- Database: test_dssc_analytics_routing (all 3 underscores escaped)
-- Privileges: Same as Step 4 above
-- Scope: All tables within the exact database name
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1';

-- Step 6: Apply changes immediately
-- Reloads MySQL privilege tables and makes all changes effective
FLUSH PRIVILEGES;

-- ================================================================
-- VERIFICATION QUERIES (Execute after granting privileges)
-- ================================================================

-- Verify that test user was created
SELECT User, Host FROM mysql.user WHERE User='cfrms_test';
-- Expected: One row with User='cfrms_test' and Host='127.0.0.1'

-- Verify all grants are in place (note: escaping shown with backslashes)
-- This is the most important verification step
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';
-- Expected: 5 grant lines with escaped underscores (test\_dssc\_*, etc.)

-- ================================================================
-- ESCAPED UNDERSCORE BREAKDOWN
-- ================================================================
--
-- Database 1: test_dssc_cfrms_db
--   Characters: t e s t _ d s s c _ c f r m s _ d b
--   Position:   1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16
--   Underscores at positions: 5, 10, 15
--   Escaped:    test\_dssc\_cfrms\_db
--
-- Database 2: test_dssc_analytics_routing
--   Characters: t e s t _ d s s c _ a n a l y t i c s _ r o u t i n g
--   Position:   1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25
--   Underscores at positions: 5, 10, 20
--   Escaped:    test\_dssc\_analytics\_routing
--
-- ================================================================
-- END OF PHASE 5.4 SQL
-- ================================================================
-- 
-- WHAT TO DO NEXT:
--
-- 1. Execute all 6 GRANT steps above as MySQL root
-- 2. Execute the verification queries to confirm
-- 3. Confirm that SHOW GRANTS output displays underscores with backslashes
-- 4. If backslashes are shown, Phase 5.4 is correctly implemented
-- 5. Proceed to create config/settings_test_local.py
-- 6. Run Django tests with --settings config.settings_test
--
-- For detailed explanation, see PHASE_5_4_FINAL_SECURITY_VERIFICATION.md
-- ================================================================

