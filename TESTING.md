# 🧪 Testing Guide — DSSC-CFRMS

Complete guide for setting up, configuring, and running automated tests for the DSSC Facility Reservation Management System.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Test Environment Setup](#test-environment-setup)
3. [Running Tests](#running-tests)
4. [Understanding --keepdb](#understanding---keepdb)
5. [Production Safety](#production-safety)
6. [Database Credentials](#database-credentials)
7. [Troubleshooting](#troubleshooting)
8. [Advanced Topics](#advanced-topics)

---

## Quick Start

### Essential Command

```bash
# This is the ONLY way to run tests safely:
python test.py --keepdb

# This command:
# ✅ Uses local MySQL (127.0.0.1:3306)
# ✅ Never connects to Aiven cloud
# ✅ Preserves database between runs (faster)
# ✅ Requires CFRMS_TEST_DB_PASSWORD environment variable
```

### First Time Setup

```bash
# 1. Set test database password environment variable
export CFRMS_TEST_DB_PASSWORD='your_test_password'

# 2. Run tests
python test.py --keepdb

# Expected: All tests pass, using local MySQL
```

---

## Test Environment Setup

### Architecture Overview

```
┌─────────────────────────────────┐
│      Your Computer (Local)      │
├─────────────────────────────────┤
│                                 │
│  ┌─────────────────────────┐    │
│  │   Python / Django       │    │
│  │   (config.settings_      │    │
│  │    test.py)             │    │
│  └──────────┬──────────────┘    │
│             │                   │
│  ┌──────────▼──────────────┐    │
│  │   Local MySQL 8.0.41    │    │
│  │   127.0.0.1:3306        │    │
│  │                         │    │
│  │   Databases:            │    │
│  │   - test_dssc_cfrms_db  │    │
│  │   - test_dssc_          │    │
│  │     analytics_routing   │    │
│  └─────────────────────────┘    │
│                                 │
│  ┌─────────────────────────┐    │
│  │   User: cfrms_test      │    │
│  │   Host: 127.0.0.1       │    │
│  │   Pass: (env variable)  │    │
│  └─────────────────────────┘    │
└─────────────────────────────────┘

                                 ┌──────────────────────────┐
                                 │   Aiven Cloud (Production)│
                                 ├──────────────────────────┤
                                 │ Database: dssc_analytics │
                                 │ Host: mysql-*.aivencloud │
                                 │ User: avnadmin           │
                                 │ Status: NOT USED BY TESTS│
                                 └──────────────────────────┘
```

**Key Design:**
- ✅ Tests run ONLY against local 127.0.0.1
- ✅ Production Aiven database is never touched
- ✅ Complete isolation between test and production
- ✅ Dedicated test user with limited privileges

### Step 1: Verify Local MySQL Installation

```bash
# Check if MySQL is running
mysql -u root -p -e "SELECT version();"

# Expected output: 8.0.41 or similar
# Should NOT prompt for root password if no password set

# If error "Access denied":
# - MySQL is not running, OR
# - Root password is set (you need to know it)

# If error "command not found":
# - MySQL is not installed
# - Install: https://dev.mysql.com/downloads/mysql/
```

### Step 2: Verify Test Databases Exist

```bash
# Check if test databases exist
mysql -u root -p -e "
  SHOW DATABASES LIKE 'test_%';
"

# Expected output:
# +----------------------------------+
# | Database (%test\_%%)             |
# +----------------------------------+
# | test_dssc_cfrms_db               |
# | test_dssc_analytics_routing      |
# +----------------------------------+

# If NOT found:
# Ask administrator to provision databases OR
# Wait for initial setup instructions
```

### Step 3: Create Test User (Administrator Only)

**Administrator runs this ONCE:**

```bash
# 1. Open MySQL Workbench or CLI
mysql -u root -p

# 2. Execute the provisioning script
# Source: PHASE_5_9_MYSQL_TEST_ACCOUNT_PROVISIONING.sql
# Location: Project root directory

# 3. Verify user was created
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';

# Expected: Database-level privileges only (no *.*):
# GRANT USAGE ON *.* TO `cfrms_test`@`127.0.0.1`
# GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE
#   ON `test_dssc_cfrms_db`.* TO `cfrms_test`@`127.0.0.1`
# GRANT ALTER, CREATE, DROP, INDEX, INSERT, SELECT, UPDATE, DELETE
#   ON `test_dssc_analytics_routing`.* TO `cfrms_test`@`127.0.0.1`
```

**Troubleshooting:**
```bash
# If user already exists and needs password reset:
ALTER USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'new_password';
FLUSH PRIVILEGES;
```

### Step 4: Set Environment Variable

**All developers do this before running tests:**

```bash
# Set the test database password
export CFRMS_TEST_DB_PASSWORD='password_from_administrator'

# Verify it's set
echo $CFRMS_TEST_DB_PASSWORD

# Should output the password (or nothing if export failed)
```

**For Different Shells:**

```bash
# bash / zsh
export CFRMS_TEST_DB_PASSWORD='password'

# PowerShell (Windows)
$env:CFRMS_TEST_DB_PASSWORD = 'password'

# cmd.exe (Windows)
set CFRMS_TEST_DB_PASSWORD=password
```

**Make it Persistent (Optional):**

```bash
# bash: Add to ~/.bashrc
echo "export CFRMS_TEST_DB_PASSWORD='password'" >> ~/.bashrc

# zsh: Add to ~/.zshrc
echo "export CFRMS_TEST_DB_PASSWORD='password'" >> ~/.zshrc

# PowerShell: Add to $PROFILE
# (Requires setup-posh-git or profile editing)
```

**⚠️ SECURITY WARNING:**
- Never commit CFRMS_TEST_DB_PASSWORD to Git
- Never put real password in .env or source code
- Use environment variable only (stays in memory)
- Use unique password for testing (not production)

### Step 5: Verify Test Setup

```bash
# Test the connection
python test.py --help

# Should show Django test help text
# If error "CFRMS_TEST_DB_PASSWORD not set":
# → Go back to Step 4 and set environment variable

# If error "Cannot connect to 127.0.0.1":
# → MySQL is not running (start it)
# → Databases don't exist (ask administrator)
# → User doesn't exist (run provisioning script)
```

---

## Running Tests

### Basic Commands

```bash
# Run ALL tests with database preservation
python test.py --keepdb

# Run tests in specific module
python test.py analytics --keepdb

# Run specific test class
python test.py analytics.tests.test_views --keepdb

# Run specific test method
python test.py analytics.tests.test_views.TestAnalyticsView.test_forecast --keepdb

# Run tests with verbose output
python test.py --keepdb --verbosity=2

# Run tests VERY verbose
python test.py --keepdb --verbosity=3
```

### Test Output Examples

**Successful run:**
```
✓ Test safety check passed: Using local test databases only
✓ Settings module: config.settings_test
✓ Databases: default, analytics

Creating test database for alias 'default'...
Creating test database for alias 'analytics'...
Running tests...
analytics.tests.test_views .............. (20 tests)
analytics.tests.test_cache ............ (12 tests)

Ran 32 tests in 2.345s
OK

Preserving test databases (--keepdb flag used)
```

**Failed run:**
```
✓ Test safety check passed: Using local test databases only
✓ Settings module: config.settings_test
✓ Databases: default, analytics

Creating test database for alias 'default'...
Creating test database for alias 'analytics'...
Running tests...
analytics.tests.test_views ....F..... (19 passed, 1 failed)

FAILED: test_forecast_calculation - AssertionError: Expected 500, got 450

Preserving test databases (--keepdb flag used)
```

### Test Organization

```
Project Structure:
├── analytics/
│   ├── tests.py              # Unit tests
│   ├── test_cache.py         # Caching tests
│   ├── test_views.py         # View tests
│   └── test_performance.py   # Performance tests
├── accounts/
│   ├── tests.py
│   └── test_admin_dashboard_analytics.py
├── facilities/
│   └── tests/
│       └── ...
├── reservations/
│   └── management/commands/tests/
│       └── test_analytics_routing.py
└── config/
    └── tests/
        ├── test_analytics_config.py
        └── test_pagination_integration.py
```

### Running Tests by Category

```bash
# Analytics module only
python test.py analytics --keepdb

# Accounts module
python test.py accounts --keepdb

# Facilities module
python test.py facilities --keepdb

# Reservations module
python test.py reservations --keepdb

# Config tests
python test.py config.tests --keepdb

# Multiple modules
python test.py analytics accounts --keepdb
```

---

## Understanding --keepdb

### What --keepdb Does

```
WITHOUT --keepdb:
├─ Create test databases
├─ Run migrations
├─ Execute tests
├─ DESTROY test databases ❌
└─ Next run must recreate (slower)

WITH --keepdb:
├─ Create test databases (if first run)
├─ Apply migrations
├─ Execute tests
├─ Clear test data (but keep structure)
├─ Preserve databases ✅
└─ Next run is faster (no recreation)
```

### Why Use --keepdb?

```
Performance Comparison:
├─ Without --keepdb: 45 seconds (new databases each time)
├─ With --keepdb:   3-5 seconds (reuse existing databases)
└─ Improvement:     10x faster
```

### When NOT to Use --keepdb

```bash
# If you need a completely fresh database:
# (This will DESTROY the test databases)
python test.py --noinput

# This should be RARE and used only when:
# - Migration history is corrupted
# - Database schema is severely broken
# - Resetting everything is necessary
```

**⚠️ Warning:**
- Without --keepdb, test database is DESTROYED after each run
- If you forget --keepdb, next test run will be slow
- Always use --keepdb for routine development

---

## Production Safety

### Why This Matters

**Threat Model:**
```
Developer runs: python manage.py test

Without safeguards:
├─ Uses config.settings (default)
├─ Loads .env
├─ Finds Aiven credentials
├─ Connects to production database
├─ RUNS TESTS AGAINST PRODUCTION ❌
└─ Could corrupt real data 🚨
```

**Solution:**
```
Developer runs: python test.py

With safeguards:
├─ Forces config.settings_test
├─ Hardcoded 127.0.0.1
├─ Never loads .env
├─ Validates settings before tests
├─ Guaranteed to use local MySQL ✅
└─ Production is completely safe 🔒
```

### Fail-Closed Design

**test.py includes these safety checks:**

```python
# Check 1: Database host must be local
if host not in {'127.0.0.1', 'localhost', '::1'}:
    FAIL - Host is not local
    
# Check 2: Database name must start with 'test_'
if not name.startswith('test_'):
    FAIL - Name doesn't match test pattern
    
# Check 3: Engine must be mysql or sqlite3
if engine not in {'mysql', 'sqlite3'}:
    FAIL - Engine is not supported

# Result:
# ✅ If all checks pass: Tests run
# ❌ If any check fails: Tests blocked with clear error
```

### Never Accidentally Connect to Aiven

```bash
# WRONG - DO NOT DO THIS:
python manage.py test  # Uses production settings!

# RIGHT - ALWAYS USE THIS:
python test.py --keepdb  # Uses local settings!
```

---

## Database Credentials

### Test Credentials

**User:** `cfrms_test@127.0.0.1`
**Databases:**
- `test_dssc_cfrms_db` (primary app database)
- `test_dssc_analytics_routing` (analytics routing tests)

**Privileges (Database-Level Only):**
- ALTER — Modify schema
- CREATE — Create tables
- DROP — Drop tables
- INDEX — Create/drop indexes
- INSERT — Add records
- SELECT — Read records
- UPDATE — Modify records
- DELETE — Remove records

**NOT Granted:**
- Global CREATE — Cannot create databases
- Global DROP — Cannot drop databases
- SUPER — No administrative privileges
- FILE — No file access
- GRANT — Cannot modify privileges

### Password Management

**Setting Password (First Time):**
```bash
export CFRMS_TEST_DB_PASSWORD='password_from_admin'
```

**Storing Password:**
```bash
# Option 1: Shell profile (persistent)
echo "export CFRMS_TEST_DB_PASSWORD='password'" >> ~/.bashrc

# Option 2: Local .env.test (not committed)
echo "CFRMS_TEST_DB_PASSWORD=password" > .env.test
# Then source it before tests
source .env.test

# Option 3: Password manager / 1Password / LastPass
# Store password there, manually set environment variable
```

**Rotating Password:**
```bash
# If password is compromised:
# 1. Notify team lead
# 2. Administrator changes password
# 3. Update your environment variable
# 4. Test connection
```

---

## Troubleshooting

### Error 1: "CFRMS_TEST_DB_PASSWORD environment variable is required"

**Problem:** Environment variable not set

**Solution:**
```bash
# Set the variable
export CFRMS_TEST_DB_PASSWORD='your_test_password'

# Verify it's set
echo $CFRMS_TEST_DB_PASSWORD

# Try again
python test.py --keepdb
```

### Error 2: "Access denied for user 'cfrms_test'@'127.0.0.1'"

**Problem:** Wrong password or user doesn't exist

**Solution:**
```bash
# 1. Verify user exists
mysql -u root -p -e "SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';"

# If not found: Ask administrator to run provisioning script

# 2. Verify password is correct
mysql -u cfrms_test -h 127.0.0.1 -p
# Enter password when prompted

# 3. Check environment variable
echo $CFRMS_TEST_DB_PASSWORD
# Should match the password you just entered

# 4. If still failing:
export CFRMS_TEST_DB_PASSWORD='new_password'
python test.py --keepdb
```

### Error 3: "Cannot connect to MySQL server on '127.0.0.1'"

**Problem:** MySQL is not running

**Solution:**
```bash
# Windows: Start MySQL service
# macOS: brew services start mysql-community-server
# Linux: sudo service mysql start

# Verify MySQL is running
mysql -u root -p -e "SELECT version();"

# Try tests again
python test.py --keepdb
```

### Error 4: "[FAIL-CLOSED] Database host is NOT local"

**Problem:** Test settings are pointing to wrong host

**Solution:**
```bash
# This should NEVER happen if you use test.py
# But if it does:

# 1. Check config/settings_test.py
grep -n "HOST" config/settings_test.py
# Should show: 127.0.0.1

# 2. Check DJANGO_SETTINGS_MODULE
echo $DJANGO_SETTINGS_MODULE
# Should show: config.settings_test

# 3. Verify .env is NOT being loaded
# settings_test.py should NOT have: load_dotenv()

# If corrupted, restore from repository
git checkout config/settings_test.py
```

### Error 5: "No such table: accounts_user"

**Problem:** Migrations haven't been applied to test database

**Solution:**
```bash
# This usually happens on first run

# Option 1: Let Django handle it
python test.py --keepdb
# Django automatically applies migrations

# Option 2: Manually apply migrations
python manage.py migrate --settings=config.settings_test

# Then run tests
python test.py --keepdb
```

### Error 6: "Test database already exists, delete it?"

**Problem:** Test database is hanging or corrupted

**Solution:**
```bash
# Option 1: Force re-creation
python test.py --noinput
# This destroys and recreates database

# Option 2: Manual cleanup
mysql -u root -p -e "DROP DATABASE IF EXISTS test_dssc_cfrms_db;"
mysql -u root -p -e "DROP DATABASE IF EXISTS test_dssc_analytics_routing;"

# Then run tests
python test.py --keepdb
```

### Error 7: Tests still passing but slow

**Problem:** You forgot --keepdb, so database is recreated each time

**Solution:**
```bash
# Always use --keepdb:
python test.py --keepdb

# NOT:
python test.py

# Check if --keepdb is in your command every time
```

---

## Advanced Topics

### Running with Coverage Report

```bash
# Install coverage
pip install coverage

# Run tests with coverage
coverage run --source='.' manage.py test --keepdb --noinput

# View report in terminal
coverage report

# Generate HTML report
coverage html
# Open: htmlcov/index.html in browser
```

### Running Specific Test Cases

```bash
# Single test file
python test.py analytics.tests --keepdb

# Single test class
python test.py analytics.tests.TestAnalyticsView --keepdb

# Single test method
python test.py analytics.tests.TestAnalyticsView.test_kpi_calculation --keepdb

# Multiple test modules
python test.py analytics accounts facilities --keepdb
```

### Parallel Test Execution

```bash
# Run tests in parallel (faster)
# Note: Requires --parallel flag and careful test isolation

python test.py --parallel 4 --keepdb

# This runs 4 test processes simultaneously
# Can be 2-4x faster on multi-core machines
```

### Debugging Failed Tests

```bash
# 1. Run with verbose output
python test.py --keepdb --verbosity=3

# 2. Run single failing test
python test.py analytics.tests.TestAnalyticsView.test_failing --keepdb --verbosity=2

# 3. Use pdb debugger
# Add this line to your test:
import pdb; pdb.set_trace()

# Then run tests (they'll pause at breakpoint)
python test.py --keepdb

# 4. Print debug info
# Add this to test:
print(f"Debug: {variable_name}")
python test.py --keepdb --verbosity=2
# Output appears in terminal
```

### Testing Specific Features

```bash
# Analytics tests
python test.py analytics.tests --keepdb

# Database routing tests
python test.py reservations.management.commands.tests.test_analytics_routing --keepdb

# Configuration tests
python test.py config.tests --keepdb

# Permission tests
python test.py accounts.test_admin_dashboard_analytics --keepdb
```

---

## Checklist: Before Pushing Code

- [ ] All tests pass: `python test.py --keepdb`
- [ ] No new test failures
- [ ] Database credentials not in code
- [ ] No hardcoded secrets
- [ ] `.env` NOT modified
- [ ] `.env` NOT committed
- [ ] Code follows project style
- [ ] Docstrings added
- [ ] Related issue referenced

---

## Common Questions

**Q: Can I run tests without --keepdb?**
A: Technically yes, but it's very slow. Database is destroyed and recreated every time. Always use `--keepdb`.

**Q: What if I need a fresh test database?**
A: Run `python test.py --noinput` (without --keepdb). This destroys and recreates databases. Use only when necessary.

**Q: Can I run tests against production?**
A: No. `python test.py` uses local MySQL only. `python manage.py test` (without test.py) is explicitly blocked if you use production settings.

**Q: How do I test changes to migrations?**
A: Migrations are automatically applied. Just run `python test.py --keepdb`. If migration failed, run: `python manage.py migrate --settings=config.settings_test`

**Q: Where can I find test results?**
A: Tests output to terminal. For detailed reports, use: `coverage html` then open `htmlcov/index.html`

**Q: Can I contribute without running tests?**
A: No. All PRs must have passing tests. Use `python test.py --keepdb` before pushing.

---

## Support

**Issues?** Check the [Troubleshooting](#troubleshooting) section above.

**Still stuck?** Contact: team-lead@example.com

---

**Last Updated:** December 2026  
**Version:** Phase 5.9  
**For:** DSSC-CFRMS v6.6.0
