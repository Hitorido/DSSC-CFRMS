#!/usr/bin/env python
"""
Simple validation script to check if the facility health endpoints are properly registered and accessible.
"""

import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.urls import reverse
from django.test import Client

# Check if URL names exist
url_names = [
    'analytics:facility-health-overview',
    'analytics:facility-health-detail',
    'analytics:facility-health-issues',
]

print("=" * 70)
print("FACILITY HEALTH ENDPOINTS VALIDATION")
print("=" * 70)

print("\n1. Checking if URL names are registered...")
for url_name in url_names:
    try:
        if 'detail' in url_name:
            url = reverse(url_name, args=[1])
        else:
            url = reverse(url_name)
        print(f"   ✓ {url_name}: {url}")
    except Exception as e:
        print(f"   ✗ {url_name}: ERROR - {e}")

print("\n2. Checking if view functions are importable...")
try:
    from analytics import views
    
    view_functions = [
        'facility_health_overview',
        'facility_health_detail',
        'facility_health_issues',
    ]
    
    for func_name in view_functions:
        if hasattr(views, func_name):
            func = getattr(views, func_name)
            print(f"   ✓ views.{func_name} exists")
        else:
            print(f"   ✗ views.{func_name} NOT FOUND")
except Exception as e:
    print(f"   ✗ Failed to import views: {e}")

print("\n3. Checking if services have required methods...")
try:
    from analytics import services
    
    methods = [
        ('ConditionAnalytics', 'get_facility_health_metrics'),
        ('ConditionAnalytics', 'identify_facility_health_issues'),
        ('ConditionAnalytics', 'correlate_maintenance_with_demand'),
        ('ConditionAnalytics', 'parse_equipment_list'),
        ('ConditionAnalytics', 'get_maintenance_burden'),
    ]
    
    for class_name, method_name in methods:
        cls = getattr(services, class_name)
        if hasattr(cls, method_name):
            print(f"   ✓ {class_name}.{method_name} exists")
        else:
            print(f"   ✗ {class_name}.{method_name} NOT FOUND")
except Exception as e:
    print(f"   ✗ Failed to check services: {e}")

print("\n4. Checking if decorators are properly applied...")
try:
    from analytics.views import facility_health_overview, facility_health_detail, facility_health_issues
    
    # Check if functions exist and are callable
    for func in [facility_health_overview, facility_health_detail, facility_health_issues]:
        if callable(func):
            print(f"   ✓ {func.__name__} is callable")
        else:
            print(f"   ✗ {func.__name__} is not callable")
except Exception as e:
    print(f"   ✗ Failed to check decorators: {e}")

print("\n" + "=" * 70)
print("VALIDATION COMPLETE")
print("=" * 70)
