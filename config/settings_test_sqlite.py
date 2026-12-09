"""
Temporary SQLite-based test settings for analytics validation.
Uses in-memory SQLite database for fast test execution.
"""

import os
from pathlib import Path
from config.settings import *

# Override database configuration to use SQLite for testing
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',  # In-memory database for speed
    },
    'analytics': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',  # In-memory database for speed
    },
}

# Disable migration checks for speed
class DisableMigrations:
    def __contains__(self, item):
        return True

    def __getitem__(self, item):
        return None

MIGRATION_MODULES = DisableMigrations()
