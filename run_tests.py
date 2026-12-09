#!/usr/bin/env python
"""
Direct test runner for analytics improvements.
Runs tests without requiring venv activation.
"""
import os
import sys
import django
from django.conf import settings
from django.test.utils import get_runner

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    TestRunner = get_runner(settings)
    test_runner = TestRunner(verbosity=2, interactive=False, keepdb=False)
    
    # Run specific test module
    failures = test_runner.run_tests(["analytics.test_improvements"])
    sys.exit(bool(failures))
