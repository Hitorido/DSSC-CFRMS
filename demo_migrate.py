#!/usr/bin/env python
"""
Run migrations for demo_settings database configuration.
This ensures local SQLite database has all required tables.
"""
import os
import django

os.environ['DJANGO_SETTINGS_MODULE'] = 'demo_settings'
django.setup()

from django.core.management import call_command

print("Running migrations for demo_settings (local SQLite)...")
call_command('migrate', '--run-syncdb', verbosity=2)
print("Migrations complete!")
