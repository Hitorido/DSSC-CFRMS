#!/usr/bin/env python
"""
Quick check of what imports are missing or what methods don't exist.
"""
import os
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

print("\n=== CHECKING ANALYTICS MODULE STRUCTURE ===\n")

try:
    from analytics import services
    print("✓ analytics.services imported")
    
    # Check for required classes/functions
    checks = [
        ('get_reservation_kpis', 'function'),
        ('get_facility_demand', 'function'),
        ('get_monthly_trends', 'function'),
        ('get_facility_booking_intensity', 'function'),
        ('PredictiveAnalytics', 'class'),
        ('PrescriptiveAnalytics', 'class'),
        ('ConditionAnalytics', 'class'),
    ]
    
    for name, typ in checks:
        if hasattr(services, name):
            obj = getattr(services, name)
            print(f"✓ {typ:10} {name:35} exists")
            
            # For classes, check key methods
            if typ == 'class':
                if name == 'ConditionAnalytics':
                    if hasattr(obj, 'parse_equipment_list'):
                        print(f"  └─ ✓ parse_equipment_list method exists")
                    else:
                        print(f"  └─ ✗ parse_equipment_list method MISSING")
                    if hasattr(obj, 'get_maintenance_burden'):
                        print(f"  └─ ✓ get_maintenance_burden method exists")
                    else:
                        print(f"  └─ ✗ get_maintenance_burden method MISSING")
        else:
            print(f"✗ {typ:10} {name:35} NOT FOUND")
    
    print("\n=== CHECKING FORECASTING MODULE ===\n")
    from analytics import forecasting
    print("✓ analytics.forecasting imported")
    
    fore_checks = [
        'compute_demand_forecast',
        '_get_historical_weekly_demand',
        '_get_week_start',
    ]
    
    for name in fore_checks:
        if hasattr(forecasting, name):
            print(f"✓ {name:40} exists")
        else:
            print(f"✗ {name:40} NOT FOUND")
    
except Exception as e:
    print(f"\n✗ ERROR: {e}")
    import traceback
    traceback.print_exc()

print("\n=== QUICK FUNCTION TEST ===\n")

try:
    from analytics.services import get_reservation_kpis
    result = get_reservation_kpis()
    print(f"✓ get_reservation_kpis() executed successfully")
    print(f"  Result keys: {list(result.keys())}")
except Exception as e:
    print(f"✗ get_reservation_kpis() failed: {e}")
    import traceback
    traceback.print_exc()

print("\n=== DONE ===\n")
