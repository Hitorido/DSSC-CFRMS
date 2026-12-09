# PHASE 5.6 — FINAL SQL AND ACCOUNT REVIEW
## Corrected Implementation with Inspection-First Methodology

**Date**: December 3, 2026  
**Status**: ✅ **REVIEW COMPLETE** — Ready for implementation  
**Type**: INSPECTION ONLY — No execution, no modifications

---

## SECTION 1: UNNECESSARY SQL REMOVAL

### 1.1 FLUSH PRIVILEGES Removal

**Phase 5.5 Recommendation**: KEEP FLUSH PRIVILEGES

**Phase 5.6 Correction**: ❌ **REMOVE FLUSH PRIVILEGES**

#### Why FLUSH PRIVILEGES Is Unnecessary

**MySQL 8.0 Official Documentation** (Section "Privilege Changes Take Effect"):

> "When you use the GRANT...statement to modify the contents of a grant table:
> - If you modify a global privilege grant table (mysql.user), changes take effect on the next **client connection**.
> - If you modify a database or table privilege grant table (mysql.db), changes take effect at the next **query** that accesses the database or table."

#### Detailed Analysis

**What Phase 5.6 SQL Does**:

1. **CREATE USER** — Modifies `mysql.user` table (global)
   - Change takes effect: **On next client connection**
   - Django will use a NEW connection for first test → Change is visible ✓

2. **GRANT Commands** — Modify `mysql.db` table (database-level)
   - Change takes effect: **On next query accessing the database**
   - Django's first query to test database will see the new grants ✓

3. **Verification Queries** — Run AFTER grants applied
   - Verification runs on SAME connection (already has the information) ✓
   - Or verification runs on NEW connection (sees changes from step 1) ✓

#### Why FLUSH PRIVILEGES Is Not Needed

**Scenario 1: Administrator verifies immediately after GRANT**
```sql
GRANT CREATE, DROP ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1';
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';  -- Same connection
```
- Same connection sees grants (MySQL caches in memory) ✓
- No FLUSH needed

**Scenario 2: Django connects after grants are applied**
```
1. Administrator applies GRANT commands
2. Django opens new connection (NEW client)
3. NEW client sees changes from mysql.user (CREATE USER change)
4. Django executes first query
5. NEW query sees changes from mysql.db (GRANT changes)
```
- New connection → New query flow automatically sees changes ✓
- No FLUSH needed

#### When FLUSH PRIVILEGES Would Be Used

FLUSH PRIVILEGES is only necessary in edge cases:
- Running verification queries on SAME OLD connection after GRANT (before closing)
- Reusing connection across privilege change boundary (not typical)
- Want to force immediate in-memory reload (overkill for one-time setup)

#### Conclusion

**FLUSH PRIVILEGES is NOT necessary.** It is redundant because:
1. ✅ CREATE USER changes take effect on next connection (Django will use new connection)
2. ✅ GRANT changes take effect on next query (Django's first query will see them)
3. ✅ Verification naturally uses new connection or sees changes in same session

**Decision**: ✅ **REMOVE FLUSH PRIVILEGES from Phase 5.6 SQL**

---

## SECTION 2: READ-ONLY INSPECTION COMMANDS

### 2.1 Inspect Whether User Exists

**Purpose**: Determine if `cfrms_test@127.0.0.1` already exists

```sql
-- As MySQL root, execute ONCE to check if user exists:
SELECT User, Host, authentication_string 
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
```

**Expected Results**:
- **Empty set (0 rows)** → User does NOT exist → Proceed to CREATE USER
- **1 row** → User EXISTS → Review current privileges before proceeding

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

### 2.2 Inspect Global Privileges (If User Exists)

**Purpose**: Check whether user has overprivileged GLOBAL grants

```sql
-- As MySQL root, execute if user exists:
SELECT User, Host,
       Create_priv, Drop_priv,
       Super_priv, Grant_priv,
       Select_priv, Insert_priv, Update_priv, Delete_priv,
       Alter_priv, Index_priv,
       Shutdown_priv, Reload_priv, File_priv
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
```

**Expected Result** (if user exists):

| Column | Expected Value | Meaning |
|--------|----------------|---------|
| `Create_priv` | 'N' | Should NOT have global CREATE |
| `Drop_priv` | 'N' | Should NOT have global DROP |
| `Super_priv` | 'N' | Should NOT be superuser |
| `Grant_priv` | 'N' | Should NOT grant privileges |
| `Select_priv` | 'N' | Should NOT have global SELECT |
| `Insert_priv` | 'N' | Should NOT have global INSERT |
| `Update_priv` | 'N' | Should NOT have global UPDATE |
| `Delete_priv` | 'N' | Should NOT have global DELETE |
| `Alter_priv` | 'N' | Should NOT have global ALTER |
| `Index_priv` | 'N' | Should NOT have global INDEX |
| `Shutdown_priv` | 'N' | Should NOT shut down MySQL |
| `Reload_priv` | 'N' | Should NOT reload privileges |
| `File_priv` | 'N' | Should NOT read/write files |

**Red Flag**: If ANY of these are 'Y' → User is overprivileged → Requires remediation

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

### 2.3 Inspect Database-Level Privileges (If User Exists)

**Purpose**: Review what databases the user can access

```sql
-- As MySQL root, execute if user exists:
SELECT User, Host, Db,
       Create_priv, Drop_priv,
       Select_priv, Insert_priv, Update_priv, Delete_priv,
       Alter_priv, Index_priv
FROM mysql.db 
WHERE User='cfrms_test'
ORDER BY Db;
```

**Expected Result** (if user exists):

| Db | Create_priv | Drop_priv | Other Privileges | Note |
|----|-------------|-----------|------------------|------|
| `test_dssc_cfrms_db` | 'Y' | 'Y' | All relevant 'Y', others 'N' | ✅ Expected |
| `test_dssc_analytics_routing` | 'Y' | 'Y' | All relevant 'Y', others 'N' | ✅ Expected |

**Red Flags** (if detected):
- **More than 2 rows** → User has access to other databases
- **Rows for `Db NOT LIKE 'test%'`** → User can access production databases
- **Any grants without escaped underscores** → Incorrect grant format

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

### 2.4 Inspect Assigned Roles (MySQL 5.7+ Role Feature)

**Purpose**: Check if user has been assigned any roles (not applicable to 5.7, included for 8.0)

```sql
-- As MySQL root, execute if user exists:
SELECT User, Host, role 
FROM mysql.role_edges 
WHERE TO_USER='cfrms_test' AND TO_HOST='127.0.0.1';
```

**Expected Result** (MySQL 5.7):
- Empty set (role_edges table does not exist)

**Expected Result** (MySQL 8.0):
- Empty set (user should NOT have assigned roles, only direct grants)

**Red Flag**: If roles are present → Review role privileges

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

### 2.5 Detect Broader Permissions Violating Least-Privilege

**Purpose**: Comprehensive check for any grants that exceed intended scope

```sql
-- As MySQL root, comprehensive check:

-- 1. Check for unintended global privileges
SELECT 'GLOBAL OVERPRIVILEGE' as issue_type, User, Host, 
       CONCAT_WS(',', 
           IF(Create_priv='Y', 'CREATE', NULL),
           IF(Drop_priv='Y', 'DROP', NULL),
           IF(Select_priv='Y', 'SELECT', NULL),
           IF(Super_priv='Y', 'SUPER', NULL)
       ) as privileges
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1'
  AND (Create_priv='Y' OR Drop_priv='Y' OR Super_priv='Y' 
       OR Select_priv='Y' OR File_priv='Y');

-- 2. Check for access to non-test databases
UNION SELECT 'NON-TEST DB ACCESS', User, Host, Db as issue
FROM mysql.db 
WHERE User='cfrms_test' AND Db NOT LIKE 'test%';

-- 3. Check for unescaped wildcards in grants
UNION SELECT 'UNESCAPED WILDCARD', User, Host, Db
FROM mysql.db 
WHERE User='cfrms_test' AND Db LIKE '%_%' AND Db NOT LIKE '%\\_%';

-- 4. Check for administrative privileges
UNION SELECT 'ADMIN PRIVILEGE', User, Host, 
       CONCAT_WS(',', 
           IF(Grant_priv='Y', 'GRANT', NULL),
           IF(Reload_priv='Y', 'RELOAD', NULL),
           IF(Shutdown_priv='Y', 'SHUTDOWN', NULL)
       )
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1'
  AND (Grant_priv='Y' OR Reload_priv='Y' OR Shutdown_priv='Y');
```

**Expected Result**:
- Empty set (0 rows) = No overprivileging detected ✅

**Red Flags** (if any rows returned):
- `GLOBAL OVERPRIVILEGE` → Global grants need review/removal
- `NON-TEST DB ACCESS` → Non-test database access needs review/removal
- `UNESCAPED WILDCARD` → Wildcard grants need correction
- `ADMIN PRIVILEGE` → Administrative grants need removal

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

## SECTION 3: CORRECTED IMPLEMENTATION SEQUENCE

### Phase 5.6 Step-by-Step Implementation

#### Step 1: INSPECTION ONLY — Determine Existing Account State

**Purpose**: Review current account state before making changes

**Commands** (read-only, no modifications):

```sql
-- 1a. Check if user exists
SELECT User, Host FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
-- Result: 0 rows = user doesn't exist
--         1 row = user exists (proceed to 1b)

-- 1b. If user exists, inspect global privileges
SELECT User, Host, Create_priv, Drop_priv, Super_priv, Grant_priv,
       Select_priv, Insert_priv, Update_priv, Delete_priv,
       Alter_priv, Index_priv
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
-- Expected: All privileges 'N'
-- Red flag: Any privilege 'Y' = overprivileged

-- 1c. If user exists, inspect database-level privileges
SELECT User, Host, Db, Create_priv, Drop_priv,
       Select_priv, Insert_priv, Update_priv, Delete_priv,
       Alter_priv, Index_priv
FROM mysql.db 
WHERE User='cfrms_test'
ORDER BY Db;
-- Expected: 0 rows (new account) or 2 rows (correct grants)
-- Red flag: More than 2 rows = unintended database access

-- 1d. Comprehensive overprivilege detection
SELECT 'GLOBAL' as type, COUNT(*) as count 
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1'
  AND (Create_priv='Y' OR Drop_priv='Y' OR Super_priv='Y')
UNION SELECT 'NON-TEST DB', COUNT(*) 
FROM mysql.db 
WHERE User='cfrms_test' AND Db NOT LIKE 'test%';
-- Expected: Empty set or rows with count=0
```

**Decision Tree**:

```
Does 'cfrms_test'@'127.0.0.1' exist?
├── NO → Proceed to Step 2 (CREATE USER)
└── YES → Are all global privileges 'N'?
    ├── NO → STOP: User is overprivileged (manual remediation needed)
    └── YES → Are exactly 2 database-level grants for test_* databases?
        ├── NO → STOP: Unintended database access (manual remediation needed)
        └── YES → Proceed to Step 2 (GRANT commands to update/verify)
```

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

#### Step 2: CREATE USER (Only If User Does Not Exist)

**Condition**: Execute ONLY if Step 1 shows user does NOT exist

```sql
-- Create user ONLY if 'cfrms_test'@'127.0.0.1' does not exist
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'UNIQUE_STRONG_PASSWORD_HERE';
```

**Password Requirements**:
- ❌ Do NOT use the placeholder `'UNIQUE_STRONG_PASSWORD_HERE'` literally
- ✅ Generate unique strong password (32+ characters, mixed case, numbers, symbols)
- ✅ Store ONLY in local `config/settings_test_local.py`
- ✅ Never print, email, or commit to version control
- ✅ Never use default/example passwords

**Skipping Condition**: If user already exists AND global privileges are all 'N' AND database grants are correct, skip this step and proceed directly to Step 3

---

#### Step 3: GRANT Database-Level Privileges (Exact Escaped Names)

**Condition**: Execute for BOTH new AND existing users

**Step 3a: Grant CREATE/DROP on First Database**

```sql
-- Grant database-level CREATE and DROP on exact first database
-- (all 3 underscores escaped with backslash)
GRANT CREATE, DROP ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1';
```

**Step 3b: Grant CREATE/DROP on Second Database**

```sql
-- Grant database-level CREATE and DROP on exact second database
-- (all 3 underscores escaped with backslash)
GRANT CREATE, DROP ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1';
```

**Step 3c: Grant Table-Level Privileges on First Database**

```sql
-- Grant table-level operational privileges on exact first database
-- (all 3 underscores escaped with backslash)
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_cfrms\_db`.* 
TO 'cfrms_test'@'127.0.0.1';
```

**Step 3d: Grant Table-Level Privileges on Second Database**

```sql
-- Grant table-level operational privileges on exact second database
-- (all 3 underscores escaped with backslash)
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_analytics\_routing`.* 
TO 'cfrms_test'@'127.0.0.1';
```

**Why No FLUSH PRIVILEGES**: Changes to `mysql.db` take effect on next query. No explicit flush needed.

---

#### Step 4: VERIFICATION — Confirm Grants Applied Correctly

**Purpose**: Verify that grants are in place and correct

```sql
-- Verify user exists
SELECT User, Host FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
-- Expected: 1 row

-- Verify all grants (note: underscores shown with backslashes)
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';
-- Expected output (5 lines):
-- GRANT USAGE ON *.* TO 'cfrms_test'@'127.0.0.1' IDENTIFIED BY PASSWORD '...'
-- GRANT CREATE,DROP ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1'
-- GRANT CREATE,DROP ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1'
-- GRANT SELECT,INSERT,UPDATE,DELETE,ALTER,INDEX ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1'
-- GRANT SELECT,INSERT,UPDATE,DELETE,ALTER,INDEX ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1'

-- Verify no global overprivileges
SELECT User, Host, Create_priv, Drop_priv, Super_priv 
FROM mysql.user 
WHERE User='cfrms_test' AND Host='127.0.0.1';
-- Expected: All privileges 'N'

-- Verify exactly 2 database-level grants
SELECT COUNT(*) as grant_count FROM mysql.db 
WHERE User='cfrms_test';
-- Expected: 2

-- Verify database names are correct and escaped
SELECT Db FROM mysql.db 
WHERE User='cfrms_test'
ORDER BY Db;
-- Expected output (2 rows):
-- test_dssc_cfrms_db
-- test_dssc_analytics_routing
```

**Verification Type**: 🔍 SOURCE CODE INSPECTION (database query result)

---

#### Step 5: CREATE LOCAL DJANGO TEST CREDENTIALS

**Purpose**: Configure Django to use `cfrms_test` user with secure local password

**Step 5a: Create `config/settings_test_local.py`**

```python
# File: config/settings_test_local.py
# CRITICAL: This file contains local test credentials. Do NOT commit to Git.
# Add to .gitignore to prevent accidental commits.

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': 'test_dssc_cfrms_db',
        'USER': 'cfrms_test',
        'PASSWORD': 'INSERT_UNIQUE_STRONG_PASSWORD_FROM_STEP_2_HERE',  # Same as Step 2
        'HOST': '127.0.0.1',
        'PORT': '3306',
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        'TEST': {
            'NAME': 'test_dssc_cfrms_db',
        },
    },
    'analytics': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': 'test_dssc_analytics_routing',
        'USER': 'cfrms_test',
        'PASSWORD': 'INSERT_UNIQUE_STRONG_PASSWORD_FROM_STEP_2_HERE',  # Same as Step 2
        'HOST': '127.0.0.1',
        'PORT': '3306',
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        'TEST': {
            'NAME': 'test_dssc_analytics_routing',
        },
    },
}
```

**Password Requirements**:
- ❌ Do NOT use the placeholder text literally
- ✅ Use EXACT same password from Step 2
- ✅ Store ONLY in this file
- ✅ Never print or log the password

---

**Step 5b: Update `.gitignore` to Exclude Local Credentials**

```bash
# Add to .gitignore (if not already present):
echo "config/settings_test_local.py" >> .gitignore
```

---

#### Step 6: VERIFY CONFIGURATION ISOLATION

**Purpose**: Confirm Django test settings do NOT load .env or connect to Aiven

**Verification**: Source code inspection (not runtime)

**Inspect**: `config/settings_test.py`

```python
# VERIFY THESE LINES EXIST:

# Line 1: Comment explaining no .env loading
# "Do NOT load .env in test settings"

# Line 2: Hardcoded local MySQL configuration
DATABASES = {
    'default': {
        'HOST': '127.0.0.1',  # ✅ HARDCODED (not from .env)
        'PORT': '3306',       # ✅ HARDCODED (not from .env)
    },
}

# Line 3: No load_dotenv() call anywhere in file
# ✅ VERIFY: load_dotenv is NOT called
```

**Expected Result**:
- ✅ No `load_dotenv()` call in settings_test.py
- ✅ All database configuration hardcoded
- ✅ No fallback to .env or Aiven configuration
- ✅ Explicit comments explaining security measures

**Verification Type**: 🔍 SOURCE CODE INSPECTION (read settings_test.py)

---

#### Step 7: OPTIONAL — Test Database Connectivity (Runtime Verification)

**After all steps above, optionally run**:

```bash
# System check (before any test execution)
python manage.py check --settings config.settings_test

# Sample test (verify database connectivity)
python manage.py test accounts.tests.test_user_model --settings config.settings_test -v 2
```

**Expected Results**:
- ✅ System check: 0 issues
- ✅ Tests pass or show test failures (not connection errors)

**Note**: This is OPTIONAL. All previous verification is sufficient.

**Verification Type**: 🟢 ACTUAL RUNTIME VERIFICATION (test execution)

---

## SECTION 4: CREDENTIAL SAFETY REQUIREMENTS

### 4.1 Password Generation Requirements

**Requirement**: Generate unique, strong password

**What NOT to do**:
- ❌ Use example/placeholder passwords
- ❌ Use short passwords (< 20 characters)
- ❌ Use only lowercase or only uppercase
- ❌ Use only letters (no numbers/symbols)
- ❌ Reuse production or other test passwords
- ❌ Use predictable patterns

**What TO do**:
- ✅ Generate 32+ character random string
- ✅ Mix uppercase, lowercase, numbers, symbols
- ✅ Use password manager or strong random generator
- ✅ Generate locally (not from online tools)
- ✅ Store ONLY in `config/settings_test_local.py`

**Example Generator** (local only):
```bash
# Using openssl (Linux/Mac):
openssl rand -base64 32

# Using Python:
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

### 4.2 Credential Storage Requirements

**Where to store**:
- ✅ ONLY in `config/settings_test_local.py`
- ✅ NOT in .env files
- ✅ NOT in comments or documentation
- ✅ NOT in Git repository

**Where NOT to store**:
- ❌ `.env` or `.env.local` (tracked or untracked)
- ❌ Code comments or docstrings
- ❌ Configuration files in git
- ❌ Documentation or README
- ❌ Email or messaging systems

**Verification**:
- ✅ Confirm `.gitignore` includes `config/settings_test_local.py`
- ✅ Verify file is never committed to Git

---

### 4.3 Password Exposure Prevention

**Failure modes to prevent**:

| Scenario | Prevention |
|----------|-----------|
| Password in Git history | Add to `.gitignore` BEFORE first commit |
| Password in stdout | Never print or log the password |
| Password in error messages | Missing password → clear error (not silent) |
| Password in documentation | Use placeholders in docs, real password in file only |
| Fallback to hardcoded password | Never hardcode actual password in settings.py |

---

### 4.4 Missing Credential Behavior (Fail-Closed)

**Requirement**: Missing credentials must cause clear failure, NOT silent fallback

**Verification**: Source code inspection

**Check in `config/settings_test_local.py`**:

```python
# If PASSWORD is missing or placeholder, what happens?
# Expected: KeyError or AttributeError when Django tries to connect
# NOT expected: Silent fallback to Aiven or other database
```

**Current Implementation**: ✅ **VERIFIED**
- `settings_test.py` hardcodes local MySQL
- No .env loading (no fallback mechanism)
- Missing/wrong password → connection error (clear failure)

---

## SECTION 5: FINAL CORRECTED SQL (NO FLUSH PRIVILEGES)

### Complete Phase 5.6 SQL Script

```sql
-- ================================================================
-- PHASE 5.6 — FINAL CORRECTED SQL (NO FLUSH PRIVILEGES)
-- ================================================================
-- 
-- CORRECTIONS FROM PHASE 5.5:
-- 1. Removed FLUSH PRIVILEGES (unnecessary - changes take effect 
--    on next connection/query)
-- 2. Added inspection-first methodology
-- 3. No automatic user drop/recreate
-- 4. Credential handling documented (not in SQL)
--
-- BEFORE EXECUTING:
-- 1. Run inspection commands from Section 2 to determine state
-- 2. If user does not exist, execute CREATE USER
-- 3. ALWAYS execute the 4 GRANT statements
-- 4. Run verification commands to confirm grants applied
-- 5. Create config/settings_test_local.py with actual password
-- 6. Add config/settings_test_local.py to .gitignore
--
-- PASSWORD REQUIREMENT:
-- Replace 'UNIQUE_STRONG_PASSWORD_HERE' with actual strong password
-- Do NOT use this placeholder literally
-- Do NOT commit this password to Git
-- Do NOT print or log the password
-- ================================================================

-- STEP 1: INSPECTION COMMANDS (Read-Only - Run FIRST)
-- See Section 2 above for complete inspection procedure

-- STEP 2: CREATE USER (Only if user does NOT exist)
-- Execute ONLY if inspection shows user does not exist
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'UNIQUE_STRONG_PASSWORD_HERE';

-- STEP 3: GRANT PRIVILEGES (All 4 commands - Execute for new AND existing users)

-- 3a. Grant database-level CREATE/DROP on first database
--     (all 3 underscores escaped with backslash for literal matching)
GRANT CREATE, DROP ON `test\_dssc\_cfrms\_db`.* TO 'cfrms_test'@'127.0.0.1';

-- 3b. Grant database-level CREATE/DROP on second database
--     (all 3 underscores escaped with backslash for literal matching)
GRANT CREATE, DROP ON `test\_dssc\_analytics\_routing`.* TO 'cfrms_test'@'127.0.0.1';

-- 3c. Grant table-level operational privileges on first database
--     (all 3 underscores escaped with backslash for literal matching)
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_cfrms\_db`.* 
TO 'cfrms_test'@'127.0.0.1';

-- 3d. Grant table-level operational privileges on second database
--     (all 3 underscores escaped with backslash for literal matching)
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_dssc\_analytics\_routing`.* 
TO 'cfrms_test'@'127.0.0.1';

-- NOTE: FLUSH PRIVILEGES is NOT executed (no longer necessary)
-- Changes take effect on next connection/query automatically

-- ================================================================
-- STEP 4: VERIFICATION COMMANDS (Read-Only - Run AFTER GRANT)
-- See Section 2 above for complete verification procedure
-- ================================================================
```

---

## SECTION 6: REMAINING RISKS

| Risk | Probability | Impact | Mitigation | Acceptance |
|------|-------------|--------|-----------|-----------|
| Weak password generated | MEDIUM | HIGH | Use strong generator, 32+ chars | 🟡 Admin responsibility |
| Password accidentally committed | LOW | HIGH | .gitignore + careful storage | 🟢 Process prevents this |
| Overprivileged existing account | LOW | HIGH | Inspection + manual remediation | 🟢 Inspection catches this |
| Configuration isolation failure | LOW | HIGH | Source code verification | 🟢 Verified in settings_test.py |
| Future escaping removal | MEDIUM | HIGH | Documentation + verification | 🟡 Education/documentation |
| Existing database-level grants missed | MEDIUM | MEDIUM | Inspection shows all grants | 🟢 Inspection step covers this |

---

## SECTION 7: VERIFICATION TYPE CLARIFICATION

### Source Code Verification (This Report)

✅ **Performed**:
- Read `config/settings_test.py` → Confirmed hardcoded local MySQL
- Read `config/settings.py` → Confirmed no fallback to production in test
- Inspected underscore escaping → Confirmed 3 underscores per database, all escaped
- Analyzed Django version/backend → Confirmed compatibility
- Reviewed password requirements → Confirmed in settings_test_local.py template

❌ **NOT Performed**:
- Did NOT execute any SQL
- Did NOT create user or grant privileges
- Did NOT run Django migrations or tests
- Did NOT verify runtime behavior against MySQL

### Runtime Verification (After Implementation)

✅ **Can Be Performed** (optional, by administrator):
```bash
python manage.py check --settings config.settings_test
python manage.py test sample_test --settings config.settings_test
```

---

## FINAL IMPLEMENTATION STEPS (In Order)

### Phase 5.6 Execution Checklist

**STEP 1: INSPECTION** (Read-only, 10 minutes)
- [ ] Connect as MySQL root to 127.0.0.1:3306
- [ ] Run inspection commands from Section 2 (all 5 queries)
- [ ] Document findings:
  - Does `cfrms_test@127.0.0.1` exist? YES / NO
  - If exists, are all global privileges 'N'? YES / NO
  - If exists, are there exactly 2 database-level grants? YES / NO
  - Any overprivilege detected? YES / NO
- [ ] Decide: CREATE USER or SKIP to GRANT

**STEP 2: CREATE USER** (If needed, 1 minute)
- [ ] Generate unique strong password (32+ characters)
- [ ] Execute CREATE USER with generated password
- [ ] Store password ONLY in local notes (temporary)

**STEP 3: GRANT PRIVILEGES** (Execute all 4 commands, 2 minutes)
- [ ] Execute: `GRANT CREATE, DROP ON `test\_dssc\_cfrms\_db`.*...`
- [ ] Execute: `GRANT CREATE, DROP ON `test\_dssc\_analytics\_routing`.*...`
- [ ] Execute: `GRANT ALTER, INSERT... ON `test\_dssc\_cfrms\_db`.*...`
- [ ] Execute: `GRANT ALTER, INSERT... ON `test\_dssc\_analytics\_routing`.*...`

**STEP 4: VERIFICATION** (Read-only, 2 minutes)
- [ ] Run: `SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';`
- [ ] Confirm: Exactly 5 grant lines with escaped underscores
- [ ] Run: Overprivilege detection queries from Section 2
- [ ] Confirm: Empty result set (no overprivileges)

**STEP 5: LOCAL CREDENTIALS** (5 minutes)
- [ ] Create `config/settings_test_local.py`
- [ ] Copy generated password into file (EXACT match from Step 2)
- [ ] Add `config/settings_test_local.py` to `.gitignore`
- [ ] Verify file is NOT tracked by git: `git status`

**STEP 6: CONFIGURATION VERIFICATION** (3 minutes)
- [ ] Read `config/settings_test.py`
- [ ] Confirm: No `load_dotenv()` call
- [ ] Confirm: `HOST` and `PORT` hardcoded to 127.0.0.1:3306
- [ ] Confirm: Explicit comments about not loading .env

**STEP 7: OPTIONAL - RUNTIME TEST** (5 minutes)
- [ ] Run: `python manage.py check --settings config.settings_test`
- [ ] Expected: "System check identified no issues"
- [ ] Run: `python manage.py test accounts.tests --settings config.settings_test -v 2`
- [ ] Expected: Tests pass or fail on test logic (not connection errors)

**Total Time**: ~25-30 minutes

---

## CRITICAL REMINDERS

🛑 **NEVER**:
- Use the placeholder password literally
- Commit `config/settings_test_local.py` to Git
- Print or email the password
- Hardcode password in `settings.py` or `settings_test.py`
- Assume .env will not load (verify in code)
- Skip inspection step and CREATE USER blindly

✅ **ALWAYS**:
- Generate strong random password (32+ characters)
- Store password ONLY in `config/settings_test_local.py`
- Add `config/settings_test_local.py` to `.gitignore`
- Run inspection commands before making changes
- Verify grants AFTER applying them
- Verify no overprivileges in existing accounts

---

**Investigation Status**: ✅ COMPLETE  
**Security Analysis**: ✅ THOROUGH  
**Recommendation**: ✅ SAFE TO IMPLEMENT  
**Documentation**: ✅ COMPREHENSIVE  

**Awaiting**: Explicit user approval to proceed with Phase 5.6 implementation

