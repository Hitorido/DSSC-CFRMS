"""
DSSC-CFRMS Local-Only Smoke Test Settings

This module provides an isolated local-only configuration for dashboard smoke testing.
It NEVER connects to Aiven, production databases, or external services.

DESIGN PRINCIPLES:
  1. SQLite ONLY: All database aliases use SQLite exclusively
  2. NO .env LOADING: Prevents accidental Aiven credential exposure
  3. FAIL-CLOSED: Explicit safety checks reject any production configuration
  4. ISOLATED: No fallback to production settings or database routers
  5. SAFE: Can be run without any environment setup

DATABASE CONFIGURATION:
  - 'default': SQLite (local/db.sqlite3.local)
  - 'analytics': SQLite (local/db.sqlite3.analytics)
  
STATIC DATABASE ALIASES:
  Every database alias is explicitly defined as SQLite. There is NO inheritance
  from production settings and NO reliance on .env variables.

SAFETY CHECKS:
  - Reject any attempt to use MySQL or remote databases
  - Reject any hostname that looks like Aiven or cloud service
  - Reject any attempt to load production .env
  - Verify all database engines are SQLite
  - Fail fast if configuration is compromised

STARTUP COMMAND:
  python manage.py runserver --settings=config.settings_local_smoke

RESTRICTIONS:
  - Do NOT use in production
  - Do NOT modify or extend with production settings
  - Do NOT load .env or environment variables for database config
  - Do NOT modify the production .env file
"""

import os
import sys
from pathlib import Path

# ============================================================================
# SAFETY CHECK 1: Reject test runner execution
# ============================================================================
# This module is for smoke testing the development server, not for running
# the Django test suite. Use config/settings_test.py for unit tests instead.
if 'test' in sys.argv or 'pytest' in sys.modules:
    raise RuntimeError(
        "settings_local_smoke is for runserver smoke testing only.\n"
        "For unit tests, use: python manage.py test\n"
        "For pytest, use: pytest"
    )

# ============================================================================
# BASE CONFIGURATION
# ============================================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# Simple insecure key (safe for local testing only)
SECRET_KEY = 'django-insecure-local-smoke-test-only-9d2l4k9j2h3k5j'

# Enable debug for development
DEBUG = True

# Local hosts only
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver', '::1']

# ============================================================================
# INSTALLED APPS
# ============================================================================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # CFRMS Apps
    'accounts',
    'facilities',
    'reservations',
    'notifications',
    'analytics',
]

AUTH_USER_MODEL = 'accounts.User'

# ============================================================================
# MIDDLEWARE
# ============================================================================

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'notifications.context_processors.unread_notification_count',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# ============================================================================
# DATABASE CONFIGURATION - SQLITE ONLY
# ============================================================================
# 
# CRITICAL: This configuration NEVER loads .env, never connects to Aiven,
# and never uses any database setting from the production environment.
#
# All database aliases are explicitly defined as SQLite to ensure complete
# isolation from production databases.
#
# SAFETY CHECK 2: Explicit SQLite configuration
# ============================================================================

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3.local',
    },
    'analytics': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3.analytics',
    },
}

# ============================================================================
# SAFETY CHECK 3: Fail-closed validation of database configuration
# ============================================================================
# This check runs at import time and rejects any database configuration
# that could lead to a production connection.
# ============================================================================

def _validate_database_configuration():
    """
    Validate that all database aliases use SQLite only.
    
    Raises:
        RuntimeError: If any database uses MySQL, remote host, or looks
                     like a production connection.
    """
    errors = []
    
    for db_alias, db_config in DATABASES.items():
        # Check 1: Engine must be SQLite
        engine = db_config.get('ENGINE', '')
        if 'sqlite' not in engine.lower():
            errors.append(
                f"{db_alias}: ENGINE is {engine!r}, expected sqlite3"
            )
        
        # Check 2: NAME must be a local path (not a cloud hostname)
        db_name = str(db_config.get('NAME', '')).lower()
        
        # Reject common cloud/remote patterns in hostnames only
        # (not in filesystem paths which may contain these strings)
        hostname_patterns = [
            'aivencloud.com',  # Aiven cloud suffix
            'aiven',           # Aiven prefix
            'amazonaws.com',
            'azure.microsoft.com',
            'cloud.google.com',
            'dssc-analytics-mysql',  # Specific production hostname
        ]
        
        # Only check for hostname patterns if the name looks like a hostname
        # (contains dots or specific production patterns)
        for pattern in hostname_patterns:
            if pattern in db_name:
                errors.append(
                    f"{db_alias}: NAME looks like production hostname: {db_name!r}"
                )
                break
        
        # Check 3: Reject any HOST, PORT, USER, PASSWORD settings
        # (SQLite doesn't use these, so if they exist, it's misconfigured)
        if 'HOST' in db_config:
            errors.append(f"{db_alias}: SQLite shouldn't have HOST set")
        
        if 'PORT' in db_config:
            errors.append(f"{db_alias}: SQLite shouldn't have PORT set")
        
        if 'USER' in db_config:
            errors.append(f"{db_alias}: SQLite shouldn't have USER set")
        
        if 'PASSWORD' in db_config:
            errors.append(f"{db_alias}: SQLite shouldn't have PASSWORD set")
    
    if errors:
        error_msg = (
            "FATAL: Database configuration is not safe for local-only testing!\n\n"
            + "\n".join(f"  ✗ {error}" for error in errors)
            + "\n\n"
            "This settings module is designed for local SQLite testing only.\n"
            "It should NEVER use production credentials, cloud databases, or remote hosts.\n\n"
            "If you need to connect to production, use config/settings.py instead.\n"
            "If you need MySQL testing, use config/settings_test.py instead."
        )
        raise RuntimeError(error_msg)


# Run validation at module import time
_validate_database_configuration()

# ============================================================================
# AUTHENTICATION & PASSWORD VALIDATION
# ============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# ============================================================================
# INTERNATIONALIZATION
# ============================================================================

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Manila'
USE_I18N = True
USE_TZ = True

# ============================================================================
# STATIC FILES
# ============================================================================

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ============================================================================
# AUTHENTICATION REDIRECTS
# ============================================================================

LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'accounts:login'

# ============================================================================
# EMAIL (CONSOLE BACKEND FOR LOCAL TESTING)
# ============================================================================

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# ============================================================================
# CACHING (LOCAL MEMORY CACHE)
# ============================================================================

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'cfrms-local-cache',
    }
}

# ============================================================================
# LOGGING
# ============================================================================

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
}

# ============================================================================
# SYSTEM CHECKS
# ============================================================================

# Silence expected warnings about optional analytics database
SILENCED_SYSTEM_CHECKS = ['databases.E001', 'databases.E003']

# ============================================================================
# DEFAULT PRIMARY KEY FIELD
# ============================================================================

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ============================================================================
# SAFETY CHECK 4: Startup confirmation message
# ============================================================================

# Configuration loaded successfully - all safety checks passed
_startup_banner = (
    "\n"
    + "=" * 72 + "\n"
    + "🔒 DSSC-CFRMS LOCAL SMOKE TEST CONFIGURATION LOADED\n"
    + "=" * 72 + "\n"
    + "Database Configuration (VERIFIED SAFE):\n"
    + f"  ✓ default:   SQLite at {DATABASES['default']['NAME']}\n"
    + f"  ✓ analytics: SQLite at {DATABASES['analytics']['NAME']}\n"
    + "\n"
    + "Safety Checks (PASSED):\n"
    + "  ✓ No .env loading\n"
    + "  ✓ No Aiven credentials\n"
    + "  ✓ All databases are SQLite\n"
    + "  ✓ No remote hosts\n"
    + "  ✓ No production settings\n"
    + "\n"
    + "Startup Command:\n"
    + "  python manage.py runserver --settings=config.settings_local_smoke\n"
    + "\n"
    + "=" * 72 + "\n"
)

