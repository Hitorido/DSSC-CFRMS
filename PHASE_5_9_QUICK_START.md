# PHASE 5.9 — QUICK START GUIDE

**Local MySQL Test Environment — Ready for Administrator Provisioning**

---

## ✅ WHAT WAS IMPLEMENTED

All project-side implementation is **COMPLETE** and **READY**.

### New Files Created
1. **test.py** — Dedicated test entry point with fail-closed safety
2. **TESTING.md** — Comprehensive testing guide (1000+ lines)
3. **PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql** — Administrator provisioning script

### Files Modified
1. **config/settings_test.py** — Uses cfrms_test user + environment variable
2. **CONTRIBUTING.md** — Updated with safe test execution instructions
3. **.gitignore** — Prevents test credentials from being committed

### Documentation Created
1. **PHASE_5_9_IMPLEMENTATION_REPORT.md** — Complete implementation details

---

## 🔒 PRODUCTION SAFETY GUARANTEES

✅ **Fail-closed design** — Tests NEVER connect to Aiven  
✅ **Hardcoded local host** — 127.0.0.1 is enforced  
✅ **Limited privileges** — Database-level only (no global CREATE/DROP)  
✅ **Environment variable** — Password never hardcoded  
✅ **Safety checks** — Validated before any test runs  

---

## 👨‍💼 FOR ADMINISTRATOR

### Step 1: Review Provisioning Script

```bash
cat PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql
```

Located in project root. Contains:
- Create test user (cfrms_test@127.0.0.1)
- Grant database-level privileges to test databases
- Verification queries

### Step 2: Prepare for Execution

Before running the script:

**Verify prerequisites:**
```bash
# Check MySQL version
mysql -u root -h 127.0.0.1 -e "SELECT version();"
# Should be: 8.0.41

# Check partial_revokes setting
mysql -u root -h 127.0.0.1 -e "SELECT @@partial_revokes;"
# Should be: 0

# Check test databases exist
mysql -u root -h 127.0.0.1 -e "SHOW DATABASES LIKE 'test_%';"
# Should show:
# test_dssc_cfrms_db
# test_dssc_analytics_routing

# If databases don't exist, create them:
mysql -u root -h 127.0.0.1 -e "
  CREATE DATABASE test_dssc_cfrms_db CHARACTER SET utf8mb4;
  CREATE DATABASE test_dssc_analytics_routing CHARACTER SET utf8mb4;
"
```

### Step 3: Choose Strong Password

Before executing script, choose a strong test database password:
- At least 12 characters
- Mix of uppercase, lowercase, numbers, symbols
- Example: `T3st@Pwd#2026!`

### Step 4: Execute Provisioning Script

**Option A — MySQL Workbench (Recommended):**
1. Open MySQL Workbench
2. File → Open SQL Script
3. Select: `PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql`
4. REPLACE: `'your_secure_test_password_here'` with actual password
5. Ctrl+Shift+Enter to execute
6. Review output

**Option B — MySQL CLI:**
```bash
# Edit script first to replace password:
sed -i "s/your_secure_test_password_here/ACTUAL_PASSWORD/g" \
  PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql

# Then execute:
mysql -u root -h 127.0.0.1 -p < PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql
```

**Option C — Manual Execution:**
```bash
mysql -u root -h 127.0.0.1 -p
# Enter root password

# Then copy/paste script contents section by section
```

### Step 5: Verify Success

After execution, verify user was created:

```bash
mysql -u root -h 127.0.0.1 -e "SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';"
```

**Expected output (3 lines):**
```
GRANT USAGE ON *.* TO `cfrms_test`@`127.0.0.1`
GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE ON `test_dssc_cfrms_db`.* TO `cfrms_test`@`127.0.0.1`
GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE ON `test_dssc_analytics_routing`.* TO `cfrms_test`@`127.0.0.1`
```

**Red flags (problems to fix):**
- If you see `GRANT ... ON *.*` → User has global privileges (WRONG)
- If you see SUPER privilege → User has admin privileges (WRONG)
- If you see different host than 127.0.0.1 → User can connect remotely (WRONG)

### Step 6: Test Connection

Verify the user can connect:

```bash
mysql -u cfrms_test -h 127.0.0.1 -p
# Enter password: (whatever you set)
# Then:
SELECT USER();
EXIT;
```

Expected: `cfrms_test@127.0.0.1`

### Step 7: Communicate to Developers

Send this to all developers:

```
Test environment is ready. To run tests:

1. Set password environment variable:
   export CFRMS_TEST_DB_PASSWORD='PASSWORD_HERE'

2. Run tests:
   python test.py --keepdb

3. All tests use local MySQL (127.0.0.1) - never Aiven

Questions? See: TESTING.md
```

Replace `PASSWORD_HERE` with the actual password you created.

---

## 👨‍💻 FOR DEVELOPERS

### After Administrator Provisions Test User

**Step 1: Set Environment Variable**

```bash
# bash / zsh
export CFRMS_TEST_DB_PASSWORD='password_from_admin'

# PowerShell (Windows)
$env:CFRMS_TEST_DB_PASSWORD = 'password_from_admin'

# cmd.exe (Windows)
set CFRMS_TEST_DB_PASSWORD=password_from_admin
```

**Step 2: Run Tests**

```bash
# All tests
python test.py --keepdb

# Specific module
python test.py analytics --keepdb

# With verbose output
python test.py --keepdb --verbosity=2
```

**Expected output:**
```
✓ Test safety check passed: Using local test databases only
✓ Settings module: config.settings_test
✓ Databases: default, analytics

[Tests run here...]

OK
```

**Step 3: Reference TESTING.md for Questions**

All testing documentation is in: `TESTING.md`

---

## 📋 CHECKLIST FOR ADMINISTRATOR

Before executing provisioning script:

- [ ] MySQL 8.0.41 installed and running
- [ ] partial_revokes = 0 verified
- [ ] Test databases exist (or created)
- [ ] Root password known
- [ ] Strong test password created
- [ ] Script reviewed and understood
- [ ] Password replaced in script (if using CLI)
- [ ] Root access available to execute script
- [ ] Time available to verify after execution
- [ ] Developers standing by to test

---

## 📋 CHECKLIST FOR DEVELOPERS

After administrator confirms provisioning complete:

- [ ] Environment variable CFRMS_TEST_DB_PASSWORD set
- [ ] Can run: `python test.py --keepdb`
- [ ] Tests pass with safety checks confirmation
- [ ] Read TESTING.md for reference
- [ ] Ready to submit PRs with test coverage

---

## 🚀 FINAL VERIFICATION

**After everything is set up, verify safety:**

```bash
# This should work:
python test.py --keepdb
✓ Uses local MySQL 127.0.0.1
✓ Never connects to Aiven
✓ All tests pass

# This should FAIL:
python manage.py test
# → Uses production settings (blocked by configuration)
# → Or connects to wrong database (safe failure)
```

---

## 📚 DOCUMENTATION REFERENCE

| Document | Purpose | Audience |
|----------|---------|----------|
| `TESTING.md` | Complete testing guide | Developers |
| `CONTRIBUTING.md` | Development workflow | Developers |
| `PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql` | Setup script | Administrators |
| `PHASE_5_9_IMPLEMENTATION_REPORT.md` | Technical details | Technical leads |

---

## ❓ TROUBLESHOOTING

**Tests won't run — "CFRMS_TEST_DB_PASSWORD not set":**
- Set environment variable: `export CFRMS_TEST_DB_PASSWORD='password'`

**Tests fail — "Access denied for user 'cfrms_test'":**
- Verify password is correct
- Verify user exists: `SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';`
- Ask administrator to re-run provisioning script

**Tests blocked — "[FAIL-CLOSED] Database host is NOT local":**
- Never modify test.py or settings_test.py
- This is intentional safety feature
- Contact technical lead if problem persists

**MySQL not running:**
- Windows: Start MySQL service (Services app)
- macOS: `brew services start mysql-community-server`
- Linux: `sudo service mysql start`

---

## ✨ SUCCESS INDICATORS

You'll know everything is working when:

✅ Administrator successfully runs provisioning script  
✅ User `cfrms_test@127.0.0.1` exists in MySQL  
✅ Developers can set CFRMS_TEST_DB_PASSWORD environment variable  
✅ `python test.py --keepdb` runs successfully  
✅ Safety confirmation prints: "✓ Test safety check passed..."  
✅ All tests pass using local database  
✅ No connection attempts to Aiven appear in logs  

---

## 🎯 SUMMARY

**What:** Secure, isolated local test environment  
**How:** Dedicated test user + environment variable + fail-closed entry point  
**Why:** Prevent accidental production database connection  
**Status:** ✅ Project implementation complete, awaiting admin provisioning  
**Next:** Administrator executes provisioning SQL, developers run tests  

---

**Ready to proceed? See above for your role (Administrator or Developer).**
