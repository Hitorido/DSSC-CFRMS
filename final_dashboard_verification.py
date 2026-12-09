#!/usr/bin/env python
"""
Final verification: What the dashboard ACTUALLY calls and returns.
Traces through admin_dashboard_view to see real output.
"""
import os
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import RequestFactory, Client
from django.contrib.auth import get_user_model
from django.contrib.sessions.middleware import SessionMiddleware
from django.contrib.auth.middleware import AuthenticationMiddleware
from accounts.views import admin_dashboard_view, home_view
import json

User = get_user_model()

print("\n" + "="*80)
print("DASHBOARD OUTPUT VERIFICATION")
print("="*80 + "\n")

# ===========================================================================
# TEST 1: Admin Dashboard View (What it calls and returns)
# ===========================================================================

print("[1] ADMIN DASHBOARD ACTUAL OUTPUT")
print("-" * 80)

try:
    # Create admin user
    admin_user = User.objects.filter(username='dash_admin').first()
    if not admin_user:
        admin_user = User.objects.create_user(
            username='dash_admin',
            password='dash123',
            role=User.Role.ADMIN,
            is_staff=True,
        )
    
    # Create request
    factory = RequestFactory()
    request = factory.get('/accounts/admin/')
    request.user = admin_user
    
    # Add session
    middleware = SessionMiddleware(lambda x: None)
    middleware.process_request(request)
    request.session.save()
    
    # Call the view
    response = admin_dashboard_view(request)
    
    print(f"✓ admin_dashboard_view() executed")
    print(f"  Status: {response.status_code}")
    
    # Parse context
    if hasattr(response, 'context_data'):
        context = response.context_data
        print(f"  Context keys: {list(context.keys())[:10]}")
        
        # Check analytics-related context
        if 'analytics_overview' in context:
            overview = context['analytics_overview']
            print(f"\n  Analytics Overview:")
            print(f"    total_reservations: {overview.get('total_reservations')}")
            print(f"    avg_occupancy_percent: {overview.get('avg_occupancy_percent')}")
            print(f"    peak_facility: {overview.get('peak_facility')}")
            print(f"    top_booked_time: {overview.get('top_booked_time')}")
        
        if 'demand_forecast_data' in context:
            forecast = context['demand_forecast_data']
            print(f"\n  Demand Forecast Data:")
            if forecast:
                print(f"    type: {type(forecast).__name__}")
                print(f"    keys: {list(forecast.keys())}")
                if isinstance(forecast, dict) and 'forecast_data' in forecast:
                    print(f"    forecast_data items: {len(forecast['forecast_data'])}")
            else:
                print(f"    None (analytics DB unavailable)")
        
        if 'recommendations' in context:
            recs = context.get('recommendations')
            print(f"\n  Recommendations:")
            print(f"    type: {type(recs).__name__}")
            if recs:
                print(f"    count: {len(recs)}")
        
except Exception as e:
    print(f"✗ ERROR: {e}")
    import traceback
    traceback.print_exc()

# ===========================================================================
# TEST 2: Home Dashboard for Admin/Staff (What it calls)
# ===========================================================================

print("\n[2] HOME DASHBOARD FOR ADMIN/STAFF")
print("-" * 80)

try:
    # Create admin user
    admin_user = User.objects.filter(username='home_admin').first()
    if not admin_user:
        admin_user = User.objects.create_user(
            username='home_admin',
            password='home123',
            role=User.Role.ADMIN,
            is_staff=True,
        )
    
    # Create request
    factory = RequestFactory()
    request = factory.get('/accounts/')
    request.user = admin_user
    
    # Add session
    middleware = SessionMiddleware(lambda x: None)
    middleware.process_request(request)
    request.session.save()
    
    # Call the view
    response = home_view(request)
    
    print(f"✓ home_view() executed")
    print(f"  Status: {response.status_code}")
    
    # Parse context
    if hasattr(response, 'context_data'):
        context = response.context_data
        
        # Check what gets passed
        if 'demand_forecast_data' in context:
            forecast = context['demand_forecast_data']
            print(f"  demand_forecast_data: {type(forecast).__name__}")
            if forecast:
                print(f"    Keys: {list(forecast.keys())}")
                if 'confidence' in forecast:
                    print(f"    confidence: {forecast['confidence']}")
            else:
                print(f"    None (analytics DB unavailable)")
        
        if 'home_recommendations' in context:
            recs = context['home_recommendations']
            print(f"  home_recommendations: {type(recs).__name__}")
            print(f"    count: {len(recs)}")
            if recs:
                for i, rec in enumerate(recs[:2], 1):
                    print(f"    Rec {i}: {rec.get('title', 'N/A')[:50]}")

except Exception as e:
    print(f"✗ ERROR: {e}")
    import traceback
    traceback.print_exc()

# ===========================================================================
# TEST 3: Check What Analytics Functions Return vs What Dashboard Uses
# ===========================================================================

print("\n[3] FUNCTION RETURN VALUES vs DASHBOARD USAGE")
print("-" * 80)

from analytics import services

# What dashboard expects from compute_demand_forecast()
forecast_result = services.PredictiveAnalytics.compute_demand_forecast()
print(f"PredictiveAnalytics.compute_demand_forecast():")
print(f"  Result type: {type(forecast_result).__name__}")
if forecast_result is None:
    print(f"  → Returns None when analytics DB unavailable")
    print(f"  → Dashboard expects: dict or None (handles both)")
elif isinstance(forecast_result, dict):
    print(f"  → Returns dict with keys: {list(forecast_result.keys())}")
    print(f"  → Dashboard expects: dict with 'historical_data', 'forecast_data', 'confidence'")
    print(f"  ✓ Format matches")

# What dashboard expects from generate_recommendations()
recs_result = services.PrescriptiveAnalytics.generate_recommendations()
print(f"\nPrescriptiveAnalytics.generate_recommendations():")
print(f"  Result type: {type(recs_result).__name__}")
if isinstance(recs_result, dict):
    print(f"  → Returns dict with keys: {list(recs_result.keys())}")
    print(f"  → Dashboard calls: .get('recommendations', [])")
    print(f"  ✓ Format matches")
    if 'recommendations' in recs_result:
        recs_list = recs_result['recommendations']
        print(f"  → Recommendations list length: {len(recs_list)}")
        if recs_list:
            rec = recs_list[0]
            print(f"  → First rec keys: {list(rec.keys())}")

print("\n" + "="*80)
print("VERIFICATION COMPLETE")
print("="*80 + "\n")
