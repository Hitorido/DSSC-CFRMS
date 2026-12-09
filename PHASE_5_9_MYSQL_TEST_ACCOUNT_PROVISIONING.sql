-- ============================================================================
-- PHASE 5.9 — MYSQL TEST ACCOUNT PROVISIONING SCRIPT
-- ============================================================================
-- Local MySQL Test Environment — Administrator Provisioning Only
--
-- This SQL script provisions a dedicated test database user with
-- database-level privileges for local testing on 127.0.0.1:3306.
--
-- IMPORTANT: This script must be executed by a MySQL administrator
-- with root or sufficient privileges. This is NOT for developers.
--
-- SECURITY DESIGN:
-- • User: cfrms_test (lowercase, underscore-separated)
-- • Host: 127.0.0.1 (localhost only, never remote)
-- • Privileges: Database-level only (NO global CREATE/DROP/GRANT)
-- • Password: Set by administrator (changed during review)
--
-- BEFORE EXECUTING THIS SCRIPT:
-- 1. Review all sections below
-- 2. CHANGE the password from 'your_secure_test_password_here' to actual password
-- 3. Verify test databases exist (test_dssc_cfrms_db, test_dssc_analytics_routing)
-- 4. Confirm MySQL version 8.0.41 (MySQL 8.0.x required)
-- 5. Ensure partial_revokes=0 (default for MySQL 8.0)
--
-- EXECUTION METHODS:
-- ==================
-- Option A: MySQL Workbench (Recommended)
--   1. File → Open SQL Script
--   2. Select: PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql
--   3. Edit: Replace password with actual value
--   4. Ctrl+Shift+Enter to execute entire script
--   5. Check output for errors
--
-- Option B: MySQL CLI
--   $ mysql -u root -h 127.0.0.1 -p < PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql
--   (At password prompt, enter root password)
--
-- ============================================================================
-- SECTION 1: PASSWORD PLACEHOLDER
-- ============================================================================
-- BEFORE EXECUTING: Edit the password below to something secure
-- Use strong password: at least 12 characters, mix of upper/lower/numbers/symbols
-- Example: T3st@Secure#Pwd2026!
--
-- SECURITY WARNING: Never use:
--  • Blank passwords
--  • Common passwords (password, 123456, etc.)
--  • Production passwords
--  • Passwords containing MySQL special characters without escaping
--  • Passwords matching database usernames
--
-- PASSWORD PLACEHOLDER (edit before execution):
-- ---------vvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv
SET @test_password = 'your_secure_test_password_here';
-- ---------^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

-- ============================================================================
-- SECTION 2: CHECK FOR EXISTING USER
-- ============================================================================
-- WARNING: If 'cfrms_test'@'127.0.0.1' already exists in this MySQL instance,
-- this script will fail at the CREATE USER step.
--
-- If you see "ERROR 1396": User already exists. This is EXPECTED.
--
-- Administrator Decision Required:
-- Option A: User is new and this is the first provisioning
--   → Run this script as-is. It will create the user.
--
-- Option B: User already exists from previous provisioning
--   → Either:
--     (1) Inspect existing privileges: SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';
--     (2) If correct, skip this script (user is already set up)
--     (3) If wrong, manually: DROP USER 'cfrms_test'@'127.0.0.1'; then re-run
--
-- Option C: User exists with unknown privileges
--   → (1) Inspect: SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';
--     (2) Decide whether to drop and recreate
--     (3) Contact database administrator for guidance
--
-- This design ensures we never silently overwrite an existing account.

-- ============================================================================
-- SECTION 3: CREATE TEST USER
-- ============================================================================
-- Create the dedicated test user for local MySQL only
-- User: cfrms_test
-- Host: 127.0.0.1 (HARDCODED, never allows remote connections)
-- Auth: mysql_native_password (compatible with MySQL 8.0.41)
--
-- DESIGN RATIONALE:
-- • Dedicated user prevents mixing test and production credentials
-- • Host restriction to 127.0.0.1 ensures local-only access
-- • Separate password allows rotation without affecting production
-- • Non-admin user (no SUPER/FILE/GRANT) limits damage from accidents
--
CREATE USER 'cfrms_test'@'127.0.0.1' 
  IDENTIFIED WITH mysql_native_password BY @test_password;

-- ============================================================================
-- SECTION 4: GRANT DATABASE-LEVEL PRIVILEGES (PRIMARY TEST DB)
-- ============================================================================
-- Database: test_dssc_cfrms_isolated
-- Purpose: Primary application database for tests (ISOLATED, not shared)
--
-- Privileges Granted:
--   ALTER — Modify table structure
--   CREATE — Create new tables
--   DROP — Delete tables (required for Django test cleanup)
--   INDEX — Create/modify indexes
--   INSERT — Insert rows (populate test data)
--   SELECT — Read data (run queries)
--   UPDATE — Modify rows (test updates)
--   DELETE — Remove rows (test cleanup)
--
-- Privileges NOT Granted (security-critical):
--   SUPER — Dangerous, can bypass other limits
--   GRANT — Would allow this user to grant to others
--   CREATE TEMPORARY TABLES — Unnecessary for tests
--   LOCK TABLES — Unnecessary for tests
--   EXECUTE — No stored procedures in test
--   EVENT — No scheduled events in test
--   TRIGGER — Minimal use in tests
--
-- MySQL 8.0 Underscore Escaping:
--   The backticks (`) and backslash escapes (\_ ) ensure underscores
--   in database names are treated as literal characters, not wildcards.
--   This is critical for MySQL 8.0.41 with partial_revokes=0.
--
GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE
  ON `test\_dssc\_cfrms\_isolated`.*
  TO 'cfrms_test'@'127.0.0.1';

-- ============================================================================
-- SECTION 5: GRANT DATABASE-LEVEL PRIVILEGES (ANALYTICS TEST DB)
-- ============================================================================
-- Database: test_dssc_analytics_isolated
-- Purpose: Analytics routing and dual-database tests (ISOLATED, not shared)
--
-- Same privileges as primary test DB, but scoped to analytics isolated database.
--
-- DESIGN RATIONALE:
-- • Separate database allows testing analytics routing without contamination
-- • Same privilege set ensures consistent behavior across test databases
-- • Underscore escaping ensures literal matching, not wildcard
-- • ISOLATED naming ensures no confusion with any existing databases
--
GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE
  ON `test\_dssc\_analytics\_isolated`.*
  TO 'cfrms_test'@'127.0.0.1';

-- ============================================================================
-- SECTION 6: VERIFICATION QUERIES
-- ============================================================================
-- Run these queries to verify the user was created correctly.
-- Expected output documented below each query.
--
-- QUERY 1: Check user exists
-- Expected: Shows 'cfrms_test' and '127.0.0.1' in output
SELECT 'User account verification:' AS verification_step;
SELECT user, host, authentication_string FROM mysql.user 
  WHERE user='cfrms_test' AND host='127.0.0.1';

-- QUERY 2: Check all grants for the user
-- Expected: Should show 3 blocks:
--   Block 1: USAGE on *.*  (default, all users have this)
--   Block 2: Specific privileges on test_dssc_cfrms_db.*
--   Block 3: Specific privileges on test_dssc_analytics_routing.*
SELECT '' AS '';  -- Blank line for readability
SELECT 'All grants for cfrms_test@127.0.0.1:' AS grant_verification;
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';

-- QUERY 3: Check specific database privileges
-- Expected: Shows privileges for both test databases
-- Columns: User, Host, Db, Select_priv, Insert_priv, Update_priv, Delete_priv,
--          Create_priv, Drop_priv, Grant_priv, etc.
SELECT '' AS '';  -- Blank line for readability
SELECT 'Database-level privileges for cfrms_test:' AS privilege_verification;
SELECT user, host, Db, Select_priv, Insert_priv, Update_priv, Delete_priv, 
       Create_priv, Drop_priv, Alter_priv, Index_priv
  FROM mysql.db 
  WHERE user='cfrms_test' AND host='127.0.0.1'
  ORDER BY Db;

-- ============================================================================
-- SECTION 7: CONNECTION TEST (FOR ADMINISTRATOR)
-- ============================================================================
-- After running this script, administrator should test the connection:
--
-- From MySQL CLI:
--   $ mysql -u cfrms_test -h 127.0.0.1 -p
--   (At password prompt, enter the password set above)
--
-- Should see:
--   mysql> _  (command prompt, not error)
--
-- Then exit:
--   mysql> EXIT;
--
-- If you get "Access denied":
--   • Wrong password entered at prompt
--   • User not created successfully (check output from Section 6)
--   • MySQL not running
--
-- ============================================================================
-- SECTION 8: DEVELOPER NEXT STEPS
-- ============================================================================
-- After administrator confirms this script ran successfully:
--
-- 1. Administrator provides the test password to developer (securely)
--
-- 2. Developer sets environment variable BEFORE running tests:
--      export CFRMS_TEST_DB_PASSWORD='password_from_admin'
--
-- 3. Developer runs tests:
--      python test.py --keepdb
--
-- 4. Expected: Tests pass using local MySQL (127.0.0.1:3306)
--             Never connects to Aiven
--
-- ============================================================================
-- SECTION 9: TROUBLESHOOTING FOR ADMINISTRATOR
-- ============================================================================
--
-- PROBLEM: "Access denied for user 'cfrms_test'@'127.0.0.1'"
-- SOLUTION: 
--   • Verify user was created: SELECT user, host FROM mysql.user WHERE user='cfrms_test';
--   • Check password was set: ALTER USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'new_password';
--   • Flush privileges: FLUSH PRIVILEGES;
--   • Try again with new password
--
-- PROBLEM: "Database privileges not showing in SHOW GRANTS"
-- SOLUTION:
--   • Run Section 6 verification queries to check mysql.db table
--   • If not found, re-run GRANT statements
--   • Flush privileges: FLUSH PRIVILEGES;
--
-- PROBLEM: Developer says "CFRMS_TEST_DB_PASSWORD environment variable is required"
-- SOLUTION:
--   • Confirm this script ran without errors (Section 6 output)
--   • Confirm user exists in MySQL: SELECT user, host FROM mysql.user WHERE user='cfrms_test';
--   • Provide the test password to developer (securely, NOT via email/unencrypted)
--   • Developer must set environment variable: export CFRMS_TEST_DB_PASSWORD='...'
--
-- PROBLEM: "Database '%test\_%' does not exist"
-- SOLUTION:
--   • Verify test databases exist: SHOW DATABASES LIKE 'test_%';
--   • If not found, create them manually:
--       CREATE DATABASE test_dssc_cfrms_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
--       CREATE DATABASE test_dssc_analytics_routing CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
--   • Then re-run this provisioning script
--
-- ============================================================================
-- SECTION 10: SECURITY REMINDERS
-- ============================================================================
-- • This user has database-level privileges ONLY (no global privileges)
-- • No privileges on mysql.*, information_schema, etc.
-- • No SUPER privilege (cannot kill connections, change settings, etc.)
-- • No FILE privilege (cannot read/write OS files)
-- • No GRANT privilege (cannot grant privileges to others)
-- • Host is HARDCODED to 127.0.0.1 (cannot be changed except here)
-- • If this user is compromised, impact is LIMITED to test databases only
-- • Production database (Aiven) is completely protected
--
-- ============================================================================
-- END OF PHASE 5.9 MYSQL TEST ACCOUNT PROVISIONING SCRIPT
-- ============================================================================
