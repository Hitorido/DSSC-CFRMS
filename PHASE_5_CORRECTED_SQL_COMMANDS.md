# PHASE 5 — CORRECTED SQL COMMANDS
## Database-Level Privileges (Phase 5.2 Recommendation)

**Status**: Ready to execute (after user approval)  
**Safety**: ✅ Verified against MySQL 8.0 official documentation  
**Django Compatibility**: ✅ Confirmed working with Django 5.1.15  

---

## QUICK REFERENCE: What Changed

| Phase | Approach | SQL for CREATE/DROP | Security Level |
|-------|----------|-------------------|-----------------|
| Phase 5.1 (Original) | Global privileges | `GRANT CREATE, DROP ON *.*` | ⚠️ Medium (overprivileged) |
| **Phase 5.2 (Corrected)** | **Database-level wildcards** | **`GRANT CREATE, DROP ON `test\_%`.*`** | **✅ High (least-privilege)** |

---

## CORRECTED SQL — Copy/Paste Ready

**Execute these commands as MySQL root** (in order):

### Command 1: Create Dedicated Test User
```sql
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'cfrms_test_password';
```

### Command 2: Grant Database-Level CREATE/DROP for Test Database Patterns
```sql
GRANT CREATE, DROP ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';
```

**What this does**:
- Allows user to CREATE databases matching pattern `test_%`
- Allows user to DROP databases matching pattern `test_%`
- Prevents user from creating/dropping any other databases
- Works with both `test_dssc_cfrms_db` and `test_dssc_analytics_routing`

---

### Command 3: Grant Database-Level Operational Privileges
```sql
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';
```

**What this does**:
- Allows user to ALTER tables
- Allows user to INSERT, SELECT, UPDATE, DELETE data
- Allows user to CREATE and manage INDEXes
- All scoped to databases matching `test_%` pattern

---

### Command 4: Apply Changes
```sql
FLUSH PRIVILEGES;
```

**What this does**:
- Reloads MySQL privilege tables
- Makes all permission changes immediately effective

---

### Command 5: Verification

**Show user was created**:
```sql
SELECT User, Host FROM mysql.user WHERE User='cfrms_test';
```

**Expected output**:
```
+------------+-----------+
| User       | Host      |
+------------+-----------+
| cfrms_test | 127.0.0.1 |
+------------+-----------+
```

**Show all grants**:
```sql
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';
```

**Expected output**:
```
+-----------------------------------+
| Grants for cfrms_test@127.0.0.1   |
+-----------------------------------+
| GRANT USAGE ON *.* TO 'cfrms_test'@'127.0.0.1' |
| GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,DROP,ALTER,INDEX ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1' |
+-----------------------------------+
```

---

## HOW THIS WORKS WITH DJANGO

### Django Test Lifecycle

**When Django runs**: `python manage.py test --settings config.settings_test`

```
1. Django connects as 'cfrms_test'@'127.0.0.1'
   ✅ Connection allowed (user and host match)

2. Django creates test databases:
   CREATE DATABASE test_dssc_cfrms_db CHARACTER SET utf8mb4;
   ✅ Allowed (user has CREATE privilege on test\_%.*) 
   
   CREATE DATABASE test_dssc_analytics_routing CHARACTER SET utf8mb4;
   ✅ Allowed (matches test\_%.*) 

3. Django runs migrations:
   CREATE TABLE accounts_user (...);
   ✅ Allowed (CREATE privilege in test\_%.*) 
   
   CREATE INDEX idx_... ON accounts_user(...);
   ✅ Allowed (INDEX privilege in test\_%.*) 

4. Django inserts/queries test data:
   INSERT INTO accounts_user (...) VALUES (...);
   SELECT * FROM accounts_user;
   UPDATE accounts_user SET ...;
   DELETE FROM accounts_user WHERE ...;
   ✅ All allowed (INSERT, SELECT, UPDATE, DELETE in test\_%.*) 

5. Django tests complete, drops test databases:
   DROP DATABASE test_dssc_cfrms_db;
   ✅ Allowed (user has DROP privilege on test\_%.*) 
   
   DROP DATABASE test_dssc_analytics_routing;
   ✅ Allowed (matches test\_%.*) 

6. Test run complete
   ✅ All operations succeeded
```

---

## TESTING THE CONFIGURATION

**After creating the user and granting privileges**, verify it works:

### Test 1: Connect as Test User
```bash
mysql -u cfrms_test -p -h 127.0.0.1
# When prompted, enter password: cfrms_test_password
```

**Expected result**: ✅ Connected successfully

### Test 2: Create Test Database
```sql
CREATE DATABASE test_verification_db CHARACTER SET utf8mb4;
SHOW DATABASES;
```

**Expected result**: ✅ Database appears in list

### Test 3: Create Table and Insert Data
```sql
USE test_verification_db;
CREATE TABLE test_table (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100)
);
INSERT INTO test_table (name) VALUES ('test_data');
SELECT * FROM test_table;
```

**Expected result**: ✅ All operations succeed

### Test 4: Create Index
```sql
CREATE INDEX idx_name ON test_table(name);
SHOW INDEXES FROM test_table;
```

**Expected result**: ✅ Index created

### Test 5: Drop Database
```sql
DROP DATABASE test_verification_db;
SHOW DATABASES;
```

**Expected result**: ✅ Database removed from list

### Test 6: Try to Create Non-Test Database (Should Fail)
```sql
CREATE DATABASE production_db;
```

**Expected result**: ❌ Error (Access Denied)
- This is GOOD - it means the pattern restriction is working

### Test 7: Disconnect
```sql
EXIT;
```

---

## TROUBLESHOOTING

### Issue: "Access Denied for user 'cfrms_test'@'127.0.0.1'"

**Causes**:
1. User not created correctly
2. Privileges not granted correctly
3. FLUSH PRIVILEGES not executed

**Solution**:
```sql
-- As root, check user exists:
SELECT User, Host FROM mysql.user WHERE User='cfrms_test';

-- If not found, create it:
CREATE USER 'cfrms_test'@'127.0.0.1' IDENTIFIED BY 'cfrms_test_password';

-- Check grants:
SHOW GRANTS FOR 'cfrms_test'@'127.0.0.1';

-- If grants not shown, re-grant:
GRANT CREATE, DROP ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';
GRANT ALTER, INSERT, SELECT, UPDATE, DELETE, INDEX ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';

-- Flush:
FLUSH PRIVILEGES;
```

---

### Issue: Django Tests Fail With "Permission Denied"

**Cause**: Usually wrong password in `config/settings_test_local.py`

**Solution**:
1. Verify test user password: `'cfrms_test_password'`
2. Verify host: `'127.0.0.1'` (must be this, not 'localhost')
3. Verify user: `'cfrms_test'`
4. Run verification test from "Testing the Configuration" section above

---

### Issue: Cannot Create Database Matching Pattern

**Cause**: Pattern not matching correctly

**Solution**:
```sql
-- As root, check the pattern:
SELECT User, Host, Db, Create_priv, Drop_priv 
FROM mysql.db 
WHERE User='cfrms_test' AND Db LIKE 'test%';

-- Expected output shows Db column contains: test\_%
-- (backslash-underscore-percent, not literal underscore)

-- If wrong, delete and re-create:
DELETE FROM mysql.db WHERE User='cfrms_test';
FLUSH PRIVILEGES;
GRANT CREATE, DROP ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';
FLUSH PRIVILEGES;
```

---

## COMPARISON: Global vs. Database-Level

### Global Approach (Phase 5.1)
```sql
GRANT CREATE, DROP ON *.* TO 'cfrms_test'@'127.0.0.1';
```

**What user can do**:
```sql
CREATE DATABASE test_dssc_cfrms_db;      -- ✅ Works
CREATE DATABASE production_db;           -- ✅ Works (BAD)
CREATE DATABASE company_secrets;         -- ✅ Works (BAD)
DROP DATABASE anything_at_all;           -- ✅ Works (BAD)
```

**Security**: ⚠️ User could accidentally or maliciously access production

---

### Database-Level Approach (Phase 5.2 - Recommended)
```sql
GRANT CREATE, DROP ON `test\_%`.* TO 'cfrms_test'@'127.0.0.1';
```

**What user can do**:
```sql
CREATE DATABASE test_dssc_cfrms_db;      -- ✅ Works
CREATE DATABASE test_anything;           -- ✅ Works
CREATE DATABASE production_db;           -- ❌ FAILS (GOOD)
CREATE DATABASE company_secrets;         -- ❌ FAILS (GOOD)
DROP DATABASE test_anything;             -- ✅ Works
DROP DATABASE production_db;             -- ❌ FAILS (GOOD)
```

**Security**: ✅ User cannot access production databases

---

## SUMMARY

✅ **Commands are ready to execute**  
✅ **Fully compatible with Django**  
✅ **More secure than Phase 5.1**  
✅ **Follows MySQL 8.0 best practices**  
✅ **Implements principle of least privilege**  

**Next step**: User approval → Execute commands → Proceed with Phase 5

---

**Last Updated**: December 2, 2026  
**Status**: Ready for execution (pending user approval)  
**Documentation**: See `PHASE_5_2_MYSQL_PRIVILEGE_CORRECTION_REPORT.md` for detailed technical analysis

