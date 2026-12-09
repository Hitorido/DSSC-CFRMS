"""
Local demonstration settings override for analytics testing.

This module:
1. Overrides database configuration to use LOCAL SQLite (not remote Aiven)
2. Configures the 'analytics' alias to enable forecasting
3. Keeps production .env unchanged (uses demo-specific environment)

IMPORTANT: This is ONLY for local demonstration/testing.
Production settings.py remains unchanged and unaffected.

Usage:
  DJANGO_SETTINGS_MODULE=demo_settings python demo_analytics_setup.py
  DJANGO_SETTINGS_MODULE=demo_settings python demo_analytics_all_components.py
"""

import os
from pathlib import Path

# Import all settings from production EXCEPT databases
# We override DATABASE configuration to use local SQLite for demo
from config.settings import *  # noqa

# ===========================================================================
# DEMO MODE: Override all database settings to use LOCAL SQLite
# ===========================================================================
# This isolation ensures:
# - No production .env modifications
# - No remote Aiven connections
# - Clean local database for testing
# - Forecasting module can find 'analytics' alias

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': 'db.sqlite3',  # Local SQLite database
    },
    'analytics': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': 'db.sqlite3',  # Same local database (analytics alias)
    }
}
