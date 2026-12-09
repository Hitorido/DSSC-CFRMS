"""
Django test settings for DSSC-CFRMS.

This module is used ONLY for local testing with dedicated test databases.
It defines both 'default' and 'analytics' database aliases pointing to
local MySQL with different database names, ensuring complete isolation
from production environments.

The analytics alias is always present so that tests can verify routing
behavior without needing to manually manipulate connections._databases.

Both databases use the same local MySQL instance (127.0.0.1:3306) but
different NAME values to guarantee complete isolation:
  - default: test_dssc_cfrms_db
  - analytics: test_dssc_analytics_routing

TEST DATABASE CREDENTIALS:
  - Database user: cfrms_test (not root)
  - Database password: Read from CFRMS_TEST_DB_PASSWORD environment variable
  - Host: 127.0.0.1 (HARDCODED, never Aiven)
  - Port: 3306 (HARDCODED, standard MySQL port)

CRITICAL DESIGN DECISIONS:
  1. Do NOT load .env in test settings (prevents Aiven connection)
  2. Use cfrms_test user with database-level privileges only
  3. Explicit TEST.NAME prevents Django from double-prefixing database names
  4. Database credentials must come from dedicated environment variable
  5. Never fall back to production settings or credentials

IMPORTANT: This is a test-only settings module. It should NEVER be used in
production or development environments.
"""

import os
import sys
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# CRITICAL: Do NOT load .env in test settings
# Test settings must ALWAYS use dedicated test credentials to ensure
# complete isolation from production environments (Aiven cloud).
# If .env is loaded, Django may connect to the cloud database on accident.

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-test-key-for-phase-5-9')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver']

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounts',
    'facilities',
    'notifications',
    'reservations',
    'analytics',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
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
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# ---------------------------------------------------------------------------
# Test Database Configuration
# ---------------------------------------------------------------------------
# CRITICAL: Test databases MUST use LOCAL MySQL ONLY, never Aiven or any
# remote host. This configuration uses dedicated test credentials to ensure
# complete isolation from production databases.
#
# Local MySQL Configuration (for tests only):
#   - Host: 127.0.0.1 (HARDCODED, not from .env)
#   - Port: 3306 (HARDCODED, not from .env)
#   - User: cfrms_test (dedicated test user, database-level privileges only)
#   - Password: Read from CFRMS_TEST_DB_PASSWORD environment variable
#   - Databases: test_dssc_cfrms_db and test_dssc_analytics_routing
#
# ENVIRONMENT VARIABLE REQUIRED:
#   CFRMS_TEST_DB_PASSWORD - Password for cfrms_test@127.0.0.1
#   This must be set before running tests. Never hardcode passwords in source.
#
# If local MySQL is not available on 127.0.0.1:3306, Django will fail
# with a clear error. Do NOT fall back to Aiven or modify these settings.

# Read test database password from environment
_test_db_password = os.getenv('CFRMS_TEST_DB_PASSWORD')

if not _test_db_password:
    raise ImproperlyConfigured(
        "CFRMS_TEST_DB_PASSWORD environment variable is required for test execution.\n"
        "This must be the password for the 'cfrms_test' database user at 127.0.0.1.\n"
        "Set it in your shell before running tests:\n"
        "  export CFRMS_TEST_DB_PASSWORD='your_test_password'\n"
        "  python test.py"
    )

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': 'test_dssc_cfrms_isolated',
        'USER': 'cfrms_test',  # Dedicated test user (database-level privileges only)
        'PASSWORD': _test_db_password,  # From CFRMS_TEST_DB_PASSWORD environment variable
        'HOST': '127.0.0.1',  # HARDCODED: Local MySQL only (never Aiven)
        'PORT': '3306',  # HARDCODED: Local MySQL standard port
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        'TEST': {
            'NAME': 'test_dssc_cfrms_isolated',  # Explicit test DB name to prevent double prefix
        },
    },
    'analytics': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': 'test_dssc_analytics_isolated',
        'USER': 'cfrms_test',  # Dedicated test user (database-level privileges only)
        'PASSWORD': _test_db_password,  # From CFRMS_TEST_DB_PASSWORD environment variable
        'HOST': '127.0.0.1',  # HARDCODED: Local MySQL only (never Aiven)
        'PORT': '3306',  # HARDCODED: Local MySQL standard port
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        'TEST': {
            'NAME': 'test_dssc_analytics_isolated',  # Explicit test DB name to prevent double prefix
        },
    },
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Custom user model
AUTH_USER_MODEL = 'accounts.User'
