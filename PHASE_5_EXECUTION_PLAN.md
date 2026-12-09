# PHASE 5 EXECUTION PLAN
## Ready-to-Execute Configuration (For Approval)

**STATUS**: ✅ PREPARED FOR REVIEW — NOT YET EXECUTED  
**Date**: December 2, 2026  

---

## PART 1: SQL COMMANDS FOR MYSQL ADMIN

**To be executed by MySQL administrator (root user)**

### Command 1: Create Dedicated Test User

```sql
-- Create the test database user
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'cfrms_test_password';
```

**Purpose**: Create a new MySQL user exclusively for test database access

### Command 2: Grant Privileges for Default Test Database

```sql
-- Grant all needed privileges for test_dssc_cfrms_db
GRANT CREATE, DROP, ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX 
  ON test_dssc_cfrms_db.* 
  TO 'cfrms_test'@'127.0.0.1';
```

**Purpose**: Allow test user to create, modify, and use test tables

### Command 3: Grant Privileges for Analytics Test Database

```sql
-- Grant all needed privileges for test_dssc_analytics_routing
GRANT CREATE, DROP, ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX 
  ON test_dssc_analytics_routing.* 
  TO 'cfrms_test'@'127.0.0.1';
```

**Purpose**: Allow test user to test multi-database routing

### Command 4: Grant Global Database Creation Privileges

```sql
-- Grant global CREATE/DROP to allow test database creation
-- (needed once per test run when Django creates the test DB)
GRANT CREATE, DROP ON *.* 
  TO 'cfrms_test'@'127.0.0.1';
```

**Purpose**: Needed for Django to create/drop test databases before migrations

### Command 5: Apply Changes

```sql
-- Flush privileges to apply immediately
FLUSH PRIVILEGES;
```

**Purpose**: Activate all permission changes

### Command 6: Verification (Confirm Success)

```sql
-- Verify user was created
SELECT User, Host FROM mysql.user WHERE User='cfrms_test';

-- Should show: cfrms_test | 127.0.0.1

-- Show all grants
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';

-- Should show three GRANT lines similar to above
```

---

## PART 2: LOCAL CONFIGURATION FILES

### File 1: Create `config/settings_test_local.py`

**Location**: `config/settings_test_local.py`  
**Tracking**: Will be in `.gitignore` (NOT committed to Git)  
**Content** (copy below):

```python
"""
Local Test Settings Override

CRITICAL: This file contains LOCAL database credentials for testing.
It should NOT be committed to Git. It is in .gitignore.

Each developer maintains their own copy with their local MySQL setup.

Do NOT edit config/settings_test.py for local credentials.
Instead, modify this file (config/settings_test_local.py) with your 
local database credentials.
"""

# Test Database Credentials Override
# These override the default (empty password) in config/settings_test.py

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': 'test_dssc_cfrms_db',
        'USER': 'cfrms_test',
        'PASSWORD': 'cfrms_test_password',  # Match what MySQL admin created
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
        'PASSWORD': 'cfrms_test_password',  # Same user and password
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

# If your local MySQL has a different password, update:
# 'PASSWORD': 'your_actual_password',  # on both aliases above
```

**Instructions**:
1. Copy the content above
2. Create file at: `d:\Santos_BSIS\DSSC-CFRMS\config\settings_test_local.py`
3. Paste the content
4. If your MySQL password is different from `cfrms_test_password`, update both occurrences

---

### File 2: Update `.gitignore`

**Location**: `.kiro/specs/list-pagination-filtering/.gitignore` (project root)  
**Action**: ADD one line

**Add this line to .gitignore** (find the section with `.env`):

```gitignore
# Local test configuration (developer-specific, should not be committed)
config/settings_test_local.py
```

**Full example** (what .gitignore should look like after update):

```gitignore
# Existing entries...
.env
.venv/
__pycache__/
*.pyc
db.sqlite3

# Local test configuration (do not commit)
config/settings_test_local.py
```

---

## PART 3: OPTIONAL - AUTO-LOADING CONFIG FILE

**Purpose**: Automatically load local settings without special imports  
**Status**: OPTIONAL (nice-to-have, not required)  
**Location**: Project root `conftest.py`

### File 3: Create `conftest.py` (Optional)

```python
"""
Pytest Configuration & Django Test Settings Loader

This file (conftest.py) is automatically loaded by pytest and Django's test runner.
It detects and loads local test settings if they exist.

This allows each developer to have different local MySQL credentials without
modifying tracked files.
"""

import os
import sys
from pathlib import Path

# Project root directory
PROJECT_ROOT = Path(__file__).parent

# Config directory
CONFIG_DIR = PROJECT_ROOT / 'config'

# Check if local test settings exist
LOCAL_TEST_SETTINGS = CONFIG_DIR / 'settings_test_local.py'

def pytest_configure(config):
    """Pytest hook: Load local settings before tests run."""
    if LOCAL_TEST_SETTINGS.exists():
        # Add config dir to Python path so we can import local settings
        config_path = str(CONFIG_DIR)
        if config_path not in sys.path:
            sys.path.insert(0, config_path)
        
        # Set Django settings module
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings_test')
        
        # Import Django to apply our settings
        import django
        from django.conf import settings
        
        # Import local overrides
        try:
            import settings_test_local
            
            # Merge local database settings
            if hasattr(settings_test_local, 'DATABASES'):
                # Update database aliases with local overrides
                for alias, config in settings_test_local.DATABASES.items():
                    settings.DATABASES[alias] = config
                    
        except ImportError:
            # Local settings not found (OK - will use defaults)
            pass


# Also support direct Django test command (not just pytest)
def setup_django_test_settings():
    """Setup function for Django manage.py test command."""
    if LOCAL_TEST_SETTINGS.exists():
        config_path = str(CONFIG_DIR)
        if config_path not in sys.path:
            sys.path.insert(0, config_path)
        
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings_test')
        
        try:
            import django
            from django.conf import settings
            import settings_test_local
            
            if hasattr(settings_test_local, 'DATABASES'):
                for alias, config in settings_test_local.DATABASES.items():
                    settings.DATABASES[alias] = config
                    
        except (ImportError, RuntimeError):
            pass


# Auto-setup when this module is imported
setup_django_test_settings()
```

**Instructions**:
1. Copy the content above
2. Create file at: `d:\Santos_BSIS\DSSC-CFRMS\conftest.py`
3. This file will auto-load your local settings when tests run

---

## PART 4: VERIFICATION COMMANDS

**Run these commands after setup to verify everything works**

### Verification 1: MySQL Connection Test

```bash
# From command line, test the new user can connect
mysql -u cfrms_test -p -h 127.0.0.1

# When prompted, enter password: cfrms_test_password

# Once connected, run:
SHOW DATABASES;

# Expected: Should show standard MySQL databases
# Should NOT show: Aiven cloud databases or production databases
```

### Verification 2: Django System Checks

```bash
# Verify Django test configuration is valid
python manage.py check --settings config.settings_test
```

**Expected output**:
```
System check identified no issues (0 silenced).
```

### Verification 3: Run Single Test

```bash
# Run a simple test to verify database connection and setup
python manage.py test config.tests.test_pagination_mixin.TestPaginationMixin.test_get_page_context_returns_dict --settings config.settings_test -v 2
```

**Expected output**:
```
Found 1 test(s).
Creating test database for alias 'default' ('test_dssc_cfrms_db')...
Creating test database for alias 'analytics' ('test_dssc_analytics_routing')...
Operations to perform:
  Synchronize unmigrated apps: ...
  Apply all migrations: ...

test_get_page_context_returns_dict ... ok

Ran 1 test in X.XXXs

OK
```

### Verification 4: Check Test Database Isolation

```bash
# Verify test databases are created locally (not in Aiven)
python manage.py test config.tests.test_pagination_mixin --settings config.settings_test --keepdb -v 2

# After running, verify test databases still exist locally:
mysql -u cfrms_test -p -h 127.0.0.1

# Once connected:
SHOW DATABASES;
SELECT TABLE_COUNT FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = 'test_dssc_cfrms_db';
SELECT TABLE_COUNT FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = 'test_dssc_analytics_routing';
```

---

## PART 5: ROLLBACK INSTRUCTIONS

**If something goes wrong, here's how to undo**

### To Remove Test User

```sql
-- Drop the test user (MySQL admin runs this)
DROP USER 'cfrms_test'@'127.0.0.1';
FLUSH PRIVILEGES;
```

### To Remove Local Configuration Files

```bash
# Delete local settings file (Windows)
del config\settings_test_local.py

# Or on Linux/macOS
rm config/settings_test_local.py

# Delete conftest.py if created
del conftest.py
```

### To Revert .gitignore

**Edit `.gitignore` and remove the line**:
```
config/settings_test_local.py
```

---

## PART 6: SUMMARY OF CHANGES

| Item | Type | Action | Tracked |
|------|------|--------|---------|
| `config/settings_test_local.py` | FILE | CREATE | ❌ NO (.gitignore) |
| `.gitignore` | FILE | MODIFY | ✅ YES |
| `conftest.py` | FILE | CREATE (optional) | ✅ YES |
| `.env` | FILE | NO CHANGE | ✅ YES |
| `config/settings.py` | FILE | NO CHANGE | ✅ YES |
| `config/settings_test.py` | FILE | NO CHANGE | ✅ YES |
| MySQL `cfrms_test` user | DATABASE | CREATE | N/A (MySQL only) |

---

## PART 7: EXECUTION ORDER

**When user approves, execute in this order:**

### Step 1: MySQL Setup (MySQL admin does this)
```
1. Run SQL Command 1 (CREATE USER)
2. Run SQL Command 2 (GRANT privileges for default DB)
3. Run SQL Command 3 (GRANT privileges for analytics DB)
4. Run SQL Command 4 (GRANT global privileges)
5. Run SQL Command 5 (FLUSH PRIVILEGES)
6. Run SQL Command 6 (Verify - confirm success)
```

### Step 2: Create Local Configuration Files (Developer does this)
```
1. Create config/settings_test_local.py with provided content
2. Update .gitignore to add config/settings_test_local.py
3. (Optional) Create conftest.py with provided content
```

### Step 3: Verify Setup (Developer runs this)
```
1. Run Verification 1 (MySQL connection test)
2. Run Verification 2 (Django system checks)
3. Run Verification 3 (Single test)
4. Run Verification 4 (Test database isolation)
```

### Step 4: Full Test Execution
```
1. Run full test suite: python manage.py test --settings config.settings_test --keepdb --noinput
```

---

## PART 8: ASSUMPTIONS & APPROVALS NEEDED

**Before proceeding, user must confirm:**

- [ ] ✅ Review of configuration approach (PHASE_5_PREPARATION.md)
- [ ] ✅ MySQL admin access available or willingness to run SQL commands
- [ ] ✅ Authorization to create local settings file (config/settings_test_local.py)
- [ ] ✅ Authorization to modify .gitignore
- [ ] ✅ Authorization to create conftest.py (optional)
- [ ] ✅ No other blocking issues with local MySQL setup

---

## CURRENT STATE

| Item | Status |
|------|--------|
| Configuration Plan | ✅ Complete |
| SQL Commands | ✅ Prepared |
| File Templates | ✅ Ready |
| Verification Steps | ✅ Documented |
| Rollback Plan | ✅ Available |
| Implementation Ready | ✅ YES |

---

## NEXT ACTION

**STOP — AWAITING EXPLICIT APPROVAL FROM USER**

User must review and approve before executing any commands or creating files.

To proceed, user should:
1. Read PHASE_5_PREPARATION.md (detailed analysis)
2. Review this file (execution plan)
3. Approve the approach
4. Confirm MySQL admin availability
5. Authorize me to execute the plan

**I will NOT:**
- ❌ Run any MySQL commands
- ❌ Create any files
- ❌ Modify .gitignore
- ❌ Run any tests

**Until explicit approval is given.**

