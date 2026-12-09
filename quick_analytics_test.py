#!/usr/bin/env python
"""
Quick analytics functionality test - 4-hour sprint.
Tests critical analytics calculations without full Django test suite.
"""

import os
import sys
import django
from pathlib import Path

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.insert(0, str(Path(__file__).parent))
django.setup()

from datetime import date, timedelta
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.test import TestCase

from reservations.models import Reservation
from facilities.models import Facility, FacilityType, FacilityMaintenance
from analytics import services, forecasting

User = get_user_model()

def test_equipment_parsing():
    """Test AC detection regex."""
    print("\n=== TEST: Equipment Parsing ===")
    
    test_cases = [
        ('Projector, A/C, Whiteboard', True, 0),
        ('Projector, AC, Whiteboard', True, 0),
        ('Projector, Air Conditioning, Whiteboard', True, 0),
        ('Projector, AC Unit 2, Whiteboard', True, 2),
        ('Projector, Whiteboard', False, None),
        ('', False, None),
    ]
    
    all_pass = True
    for equipment_text, expected_has_ac, expected_ac_count in test_cases:
        result = services.ConditionAnalytics.parse_equipment_list(equipment_text)
        
        if result['has_ac'] != expected_has_ac or result['ac_count'] != expected_ac_count:
            print(f"  ❌ FAIL: {equipment_text}")
            print(f"     Expected: has_ac={expected_has_ac}, count={expected_ac_count}")
            print(f"     Got: has_ac={result['has_ac']}, count={result['ac_count']}")
            all_pass = False
        else:
            print(f"  ✓ PASS: {equipment_text}")
    
    return all_pass

def test_maintenance_burden():
    """Test maintenance burden calculation."""
    print("\n=== TEST: Maintenance Burden ===")
    
    # Create test data
    facility_type = FacilityType.objects.create(name='Test Lab', is_synthetic=True)
    facility = Facility.objects.create(
        facility_type=facility_type,
        name='Test Lab 1',
        location='Building A',
        capacity=30,
        is_synthetic=True
    )
    
    today = timezone.localdate()
    
    # Create scheduled maintenance today
    FacilityMaintenance.objects.create(
        facility=facility,
        title='HVAC Service',
        maintenance_date=today,
        start_time='08:00:00',
        end_time='12:00:00',
        status=FacilityMaintenance.Status.SCHEDULED,
        is_synthetic=True
    )
    
    # Create completed maintenance 5 days ago
    FacilityMaintenance.objects.create(
        facility=facility,
        title='Electrical Inspection',
        maintenance_date=today - timedelta(days=5),
        start_time='09:00:00',
        end_time='17:00:00',
        status=FacilityMaintenance.Status.COMPLETED,
        is_synthetic=True
    )
    
    # Get maintenance burden
    burden = services.ConditionAnalytics.get_maintenance_burden(facility.id, days=90)
    
    all_pass = True
    if burden['scheduled_count'] != 1:
        print(f"  ❌ FAIL: scheduled_count. Expected 1, got {burden['scheduled_count']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: scheduled_count = {burden['scheduled_count']}")
    
    if burden['completed_count'] != 1:
        print(f"  ❌ FAIL: completed_count. Expected 1, got {burden['completed_count']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: completed_count = {burden['completed_count']}")
    
    if not burden['has_pending_maintenance']:
        print(f"  ❌ FAIL: has_pending_maintenance. Expected True, got {burden['has_pending_maintenance']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: has_pending_maintenance = {burden['has_pending_maintenance']}")
    
    return all_pass

def test_reservation_kpis():
    """Test KPI calculation."""
    print("\n=== TEST: Reservation KPIs ===")
    
    # Create test user
    requester = User.objects.create_user(username='req1', password='pass')
    requester.is_synthetic = True
    requester.save()
    
    # Create test facility
    facility_type = FacilityType.objects.create(name='Test Lab', is_synthetic=True)
    facility = Facility.objects.create(
        facility_type=facility_type,
        name='Test Lab 1',
        location='Building A',
        capacity=30,
        is_synthetic=True
    )
    
    future_date = timezone.localdate() + timedelta(days=30)
    
    # Create test reservations
    Reservation.objects.create(
        requested_by=requester,
        facility=facility,
        reservation_date=future_date,
        start_time='09:00:00',
        end_time='10:00:00',
        status=Reservation.Status.APPROVED,
        is_synthetic=True
    )
    
    Reservation.objects.create(
        requested_by=requester,
        facility=facility,
        reservation_date=future_date + timedelta(days=1),
        start_time='14:00:00',
        end_time='15:00:00',
        status=Reservation.Status.APPROVED,
        is_synthetic=True
    )
    
    Reservation.objects.create(
        requested_by=requester,
        facility=facility,
        reservation_date=future_date + timedelta(days=2),
        start_time='10:00:00',
        end_time='11:00:00',
        status=Reservation.Status.PENDING,
        is_synthetic=True
    )
    
    # Get KPIs
    kpis = services.get_reservation_kpis()
    
    all_pass = True
    if kpis['approved_count'] != 2:
        print(f"  ❌ FAIL: approved_count. Expected 2, got {kpis['approved_count']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: approved_count = {kpis['approved_count']}")
    
    if kpis['pending_count'] != 1:
        print(f"  ❌ FAIL: pending_count. Expected 1, got {kpis['pending_count']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: pending_count = {kpis['pending_count']}")
    
    if kpis['approval_rate'] != 1.0:
        print(f"  ❌ FAIL: approval_rate. Expected 1.0 (all reviewed are approved), got {kpis['approval_rate']}")
        all_pass = False
    else:
        print(f"  ✓ PASS: approval_rate = {kpis['approval_rate']}")
    
    return all_pass

if __name__ == '__main__':
    print("\n🚀 QUICK ANALYTICS TEST SUITE")
    print("=" * 50)
    
    results = []
    
    try:
        results.append(('Equipment Parsing', test_equipment_parsing()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(('Equipment Parsing', False))
    
    try:
        results.append(('Maintenance Burden', test_maintenance_burden()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(('Maintenance Burden', False))
    
    try:
        results.append(('Reservation KPIs', test_reservation_kpis()))
    except Exception as e:
        print(f"  ❌ ERROR: {e}")
        results.append(('Reservation KPIs', False))
    
    print("\n" + "=" * 50)
    print("TEST SUMMARY")
    print("=" * 50)
    
    for test_name, passed in results:
        status = "✓ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    total_pass = sum(1 for _, p in results if p)
    total = len(results)
    print(f"\nTotal: {total_pass}/{total} tests passed")
    
    sys.exit(0 if total_pass == total else 1)
