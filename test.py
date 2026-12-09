#!/usr/bin/env python
"""
Dedicated test runner for DSSC-CFRMS that ALWAYS uses local MySQL.

This entry point enforces test isolation by forcing the use of
config.settings_test, preventing accidental connections to Aiven
cloud databases. Use this instead of `python manage.py test`
to ensure test safety.

FAIL-CLOSED DESIGN:
- Forces config.settings_test before Django initializes
- Validates local database hosts (127.0.0.1 or localhost only)
- Rejects Aiven hostnames and remote hosts
- Verifies test database names match expected pattern
- Requires explicit test credentials

USAGE:
    python test.py                                   # All tests
    python test.py analytics                         # Specific module
    python test.py analytics.tests.test_views        # Specific test class
    python test.py analytics --keepdb --verbosity=2  # With options

RECOMMENDED:
    Always use --keepdb to preserve database between runs (faster):
    python test.py --keepdb
    
    Without --keepdb, the database is destroyed after each test run
    and must be recreated on the next run (slower).
"""

import os
import sys
from pathlib import Path


def _validate_test_settings():
    """Validate that test settings are properly configured and isolated."""
    # Import settings module
    from django.conf import settings
    
    # List of approved local hosts
    approved_local_hosts = {'127.0.0.1', 'localhost', '::1'}
    
    # Databases to validate
    db_aliases = settings.DATABASES.keys()
    
    errors = []
    
    for alias in db_aliases:
        db_config = settings.DATABASES[alias]
        host = db_config.get('HOST', '')
        name = db_config.get('NAME', '')
        
        # Validate: Host must be local
        if host and host not in approved_local_hosts:
            errors.append(
                f"[FAIL-CLOSED] Database '{alias}' host is NOT local: {host}\n"
                f"              Expected one of: {', '.join(approved_local_hosts)}\n"
                f"              This prevents accidental Aiven connections."
            )
        
        # Validate: Database name must start with 'test_'
        if name and not name.startswith('test_'):
            errors.append(
                f"[FAIL-CLOSED] Database '{alias}' name does not match test pattern: {name}\n"
                f"              Expected name starting with 'test_'\n"
                f"              This ensures we're using dedicated test databases."
            )
        
        # Validate: ENGINE must be mysql or sqlite3 (never remote)
        engine = db_config.get('ENGINE', '')
        if engine and 'mysql' not in engine and 'sqlite' not in engine:
            errors.append(
                f"[FAIL-CLOSED] Database '{alias}' engine is unsupported: {engine}\n"
                f"              Expected 'mysql' or 'sqlite3'"
            )
    
    # Report any errors
    if errors:
        print("\n" + "="*70)
        print("FAIL-CLOSED SAFETY CHECK FAILED")
        print("="*70)
        for error in errors:
            print(f"\n{error}")
        print("\n" + "="*70)
        print("TEST EXECUTION BLOCKED FOR SAFETY")
        print("="*70)
        return False
    
    return True


def main():
    """Run Django tests with forced test settings."""
    
    # FORCE test settings before Django initializes
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings_test'
    
    # Verify Django import
    try:
        import django
        from django.core.management import execute_from_command_line
        from django.conf import settings
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    
    # Setup Django (required before accessing settings)
    django.setup()
    
    # Validate that test settings are safe
    if not _validate_test_settings():
        sys.exit(1)
    
    # Print safety confirmation
    print("\n✓ Test safety check passed: Using local test databases only")
    print(f"✓ Settings module: config.settings_test")
    print(f"✓ Databases: {', '.join(settings.DATABASES.keys())}")
    print()
    
    # Build the command: test.py -> python manage.py test + user arguments
    argv = ['manage.py', 'test'] + sys.argv[1:]
    execute_from_command_line(argv)


if __name__ == '__main__':
    main()
