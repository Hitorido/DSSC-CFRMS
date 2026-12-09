#!/usr/bin/env python
"""Load synthetic reservation data for forecasting test."""
import os, sys, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from reservations.models import Reservation
from facilities.models import Facility, FacilityType
from django.contrib.auth import get_user_model
from datetime import date, timedelta
from django.utils import timezone
import random

User = get_user_model()

print("\nLoading synthetic data for forecasting test...\n")

# Create facility type
ft, _ = FacilityType.objects.get_or_create(
    name="Test Lab",
    defaults={'is_synthetic': True}
)

# Create facility
fac, _ = Facility.objects.get_or_create(
    name="Test Lab 1",
    defaults={
        'facility_type': ft,
        'location': 'Building A',
        'capacity': 20,
        'is_synthetic': True
    }
)

# Create user
user, _ = User.objects.get_or_create(
    username='forecast_test_user',
    defaults={'is_synthetic': True}
)

# Create 60 reservations across 6 months (10 per month) for linear trend
# This creates historical data for forecasting to analyze
today = timezone.localdate()
start_date = today - timedelta(days=180)  # 6 months ago

created_count = 0
for month_offset in range(6):
    month_start = start_date + timedelta(days=30*month_offset)
    for day_offset in range(10):
        res_date = month_start + timedelta(days=day_offset * 3)  # Spread across month
        
        res, created = Reservation.objects.get_or_create(
            requested_by=user,
            facility=fac,
            reservation_date=res_date,
            start_time='09:00:00',
            defaults={
                'purpose': f'Test reservation {month_offset}-{day_offset}',
                'end_time': '10:00:00',
                'status': Reservation.Status.APPROVED,
                'is_synthetic': True,
                'created_at': timezone.now(),
            }
        )
        if created:
            created_count += 1

print(f"✓ Created {created_count} synthetic reservations")
print(f"  Facility: {fac.name}")
print(f"  Date range: {start_date} to {today}")
print(f"  Monthly distribution: ~10 per month for 6 months")
