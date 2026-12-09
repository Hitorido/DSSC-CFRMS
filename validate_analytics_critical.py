#!/usr/bin/env python
"""
Critical validation of analytics implementation.
Tests all key functions and identifies actual failures.
"""
import os
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from datetime import date, datetime, timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from reservations.models import Reservation
from facilities.models import Facility, FacilityType, FacilityMaintenance
from analytics import services, forecasting

User = get_user_model()

def test_scenario(name, test_func):
    """Run a single test scenario and report results."""
    try:
        result = test_func()
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status} - {name}")
        return result
    except Exception as e:
        print(f"✗ ERROR - {name}")
        print(f"   Exception: {type(e).__name__}: {str(e)[:100]}")
        import traceback
        traceback.print_exc()
        return False

print("\n" + "="*70)
print("CRITICAL ANALYTICS VALIDATION")
print("="*70 + "\n")

# Test 1: Module imports
print("[1] MODULE IMPORTS")
def test_imports():
    from analytics import services, forecasting
    return True

test_scenario("Import analytics modules", test_imports)

# Test 2: Check all required classes/functions exist
print("\n[2] CLASS/FUNCTION EXISTENCE")

def test_class_exists():
    return all([
        hasattr(services, 'PredictiveAnalytics'),
        hasattr(services, 'PrescriptiveAnalytics'),
        hasattr(services, 'ConditionAnalytics'),
    ])

test_scenario("All analytics classes exist", test_class_exists)

# Test 3: Check PredictiveAnalytics.compute_demand_forecast
print("\n[3] PREDICTIVE ANALYTICS")

def test_forecast_method():
    result = services.PredictiveAnalytics.compute_demand_forecast()
    # Result can be None if no analytics DB, but method should not error
    return True

test_scenario("compute_demand_forecast() callable", test_forecast_method)

# Test 4: Equipment parsing
print("\n[4] EQUIPMENT PARSING")

def test_ac_detection():
    result = services.ConditionAnalytics.parse_equipment_list('Projector, A/C, Whiteboard')
    return result.get('has_ac') == True and result.get('ac_count') == 0

test_scenario("AC detection works", test_ac_detection)

# Test 5: Basic services without data
print("\n[5] SERVICES (NO DATA)")

def test_reservation_kpis():
    result = services.get_reservation_kpis()
    return isinstance(result, dict) and 'approval_rate' in result

test_scenario("get_reservation_kpis() works", test_reservation_kpis)

def test_facility_demand():
    result = services.get_facility_demand()
    return isinstance(result, list)

test_scenario("get_facility_demand() works", test_facility_demand)

def test_monthly_trends():
    result = services.get_monthly_trends()
    return isinstance(result, list)

test_scenario("get_monthly_trends() works", test_monthly_trends)

def test_booking_intensity():
    result = services.get_facility_booking_intensity()
    return isinstance(result, list)

test_scenario("get_facility_booking_intensity() works", test_booking_intensity)

def test_peak_hours():
    result = services.PredictiveAnalytics.compute_peak_hours()
    return isinstance(result, dict) and 'peak_hours' in result

test_scenario("compute_peak_hours() works", test_peak_hours)

def test_peak_days():
    result = services.PredictiveAnalytics.compute_peak_days()
    return isinstance(result, dict) and 'peak_days' in result

test_scenario("compute_peak_days() works", test_peak_days)

# Test 6: Prescriptive analytics
print("\n[6] PRESCRIPTIVE ANALYTICS")

def test_prescriptive():
    # This should handle missing data gracefully
    result = services.PrescriptiveAnalytics.generate_recommendations()
    return isinstance(result, (dict, list, type(None)))

test_scenario("generate_recommendations() handles missing data", test_prescriptive)

# Test 7: Forecasting functions
print("\n[7] FORECASTING FUNCTIONS")

def test_forecasting_exists():
    # Check if main forecasting functions exist
    return hasattr(forecasting, '_get_historical_weekly_demand') and \
           hasattr(forecasting, 'forecast_demand') and \
           hasattr(forecasting, 'backtest_forecast')

test_scenario("Forecasting functions exist", test_forecasting_exists)

# Test 8: Try actual forecast call
print("\n[8] FORECAST EXECUTION")

def test_forecast_call():
    try:
        result = forecasting.forecast_demand()
        return isinstance(result, dict) and 'forecasts' in result
    except (ValueError, RuntimeError) as e:
        # These are OK if there's no data
        return "No data" in str(e) or "analytics" in str(e).lower()

test_scenario("forecast_demand() executes (or handles no data gracefully)", test_forecast_call)

# Test 9: Response structure validation
print("\n[9] RESPONSE STRUCTURES")

def test_forecast_response_keys():
    result = services.PredictiveAnalytics.compute_demand_forecast()
    if result is None:
        return True  # OK if analytics DB not available
    return all(k in result for k in ['historical_data', 'forecast_data', 'confidence'])

test_scenario("Forecast response has correct structure", test_forecast_response_keys)

# Test 10: Data type checking
print("\n[10] DATA TYPES")

def test_response_types():
    kpis = services.get_reservation_kpis()
    # Check all KPI values are correct types
    checks = [
        isinstance(kpis['total_reservations'], int),
        isinstance(kpis['approval_rate'], float),
        kpis['average_days_to_approval'] is None or isinstance(kpis['average_days_to_approval'], (float, int)),
    ]
    return all(checks)

test_scenario("KPI response types are correct", test_response_types)

print("\n" + "="*70)
print("VALIDATION COMPLETE")
print("="*70 + "\n")
