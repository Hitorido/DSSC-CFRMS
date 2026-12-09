#!/usr/bin/env python
"""
Create test fixtures using bulk_create with pre-generated model instances.
This avoids the model validation for demonstration purposes.
"""
import os
import django
from datetime import date, timedelta, datetime, time
import random

# Respect DJANGO_SETTINGS_MODULE environment variable if set
# This allows running with demo_settings for local SQLite demonstration
if 'DJANGO_SETTINGS_MODULE' not in os.environ:
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
django.setup()

from django.utils import timezone
from accounts.models import User
from facilities.models import Facility, FacilityType, FacilityMaintenance
from reservations.models import Reservation

print("=" * 70)
print("ANALYTICS DEMONSTRATION: Creating Test Fixtures")
print("=" * 70)

# Clean existing synthetic data
print("\n[1] Cleaning existing synthetic data...")
Reservation.objects.filter(is_synthetic=True).delete()
FacilityMaintenance.objects.filter(is_synthetic=True).delete()
Facility.objects.filter(is_synthetic=True).delete()
FacilityType.objects.filter(name__in=['Computer Lab', 'Gymnasium', 'Meeting Room']).delete()

# Create facility types
print("[2] Creating facility types...")
lab_type, _ = FacilityType.objects.get_or_create(name='Computer Lab')
gym_type, _ = FacilityType.objects.get_or_create(name='Gymnasium')
meeting_type, _ = FacilityType.objects.get_or_create(name='Meeting Room')

# Create facilities
print("[3] Creating facilities...")
facilities = [
    Facility.objects.create(
        name='ComLab 101',
        facility_type=lab_type,
        location='Building A, 2nd Floor',
        capacity=30,
        equipment_list='Computers, Projector, A/C',
        is_synthetic=True
    ),
    Facility.objects.create(
        name='Gym South',
        facility_type=gym_type,
        location='South Campus',
        capacity=50,
        equipment_list='Basketball hoops, Bleachers',
        is_synthetic=True
    ),
    Facility.objects.create(
        name='Conference Room A',
        facility_type=meeting_type,
        location='Admin Building, 3rd Floor',
        capacity=20,
        equipment_list='Whiteboard, Projector, A/C',
        is_synthetic=True
    ),
    Facility.objects.create(
        name='ComLab 102',
        facility_type=lab_type,
        location='Building A, 2nd Floor',
        capacity=25,
        equipment_list='Computers, Projector, A/C',
        is_synthetic=True
    ),
]

print(f"   Created {len(facilities)} facilities")

# Create a requester user for reservations
requester, _ = User.objects.get_or_create(
    username='demo_requester',
    defaults={
        'email': 'requester@demo.local',
        'role': User.Role.REQUESTER,
    }
)

# Generate historical reservations using bulk_create (skips validation)
print("[4] Creating historical reservations (20+ weeks PAST)...")
reservation_count = 0
base_date = timezone.localdate() - timedelta(weeks=22)

week_data = {}

purposes = [
    'Class session',
    'Workshop',
    'Team meeting',
    'Lab experiment',
    'Sports practice',
    'Community event',
    'Training session',
    'Project work'
]

# Build list of reservation instances
reservations_to_create = []

for week_offset in range(21):  # 21 weeks of history
    week_start = base_date + timedelta(weeks=week_offset)
    week_key = week_start.strftime('%Y-W%U')
    
    # Create 5-10 reservations per week
    for _ in range(random.randint(5, 10)):
        facility = random.choice(facilities)
        status = random.choices(
            [Reservation.Status.APPROVED, Reservation.Status.PENDING, Reservation.Status.REJECTED, Reservation.Status.CANCELLED],
            weights=[0.6, 0.15, 0.15, 0.1]
        )[0]
        
        res_date = week_start + timedelta(days=random.randint(0, 6))
        hour = random.randint(8, 17)
        start_hour = hour
        end_hour = hour + 1
        
        # Build reviewed_at for approved status
        reviewed_at = None
        if status == Reservation.Status.APPROVED:
            reviewed_at = timezone.make_aware(
                datetime.combine(res_date - timedelta(days=random.randint(0, 1)), time(10, 0, 0))
            )
            if week_key not in week_data:
                week_data[week_key] = {'approved': 0, 'total': 0}
            week_data[week_key]['approved'] += 1
        
        if week_key not in week_data:
            week_data[week_key] = {'approved': 0, 'total': 0}
        week_data[week_key]['total'] += 1
        
        # Create instance (validation will be skipped by bulk_create)
        res = Reservation(
            facility=facility,
            requested_by=requester,
            purpose=random.choice(purposes),
            reservation_date=res_date,
            start_time=time(start_hour, 0, 0),
            end_time=time(end_hour, 0, 0),
            status=status,
            is_synthetic=True,
            reviewed_at=reviewed_at
        )
        reservations_to_create.append(res)
        reservation_count += 1

# Bulk create without validation
try:
    Reservation.objects.bulk_create(reservations_to_create, batch_size=100)
    print(f"   Successfully created {reservation_count} reservations via bulk_create")
except Exception as e:
    print(f"   Warning: bulk_create failed: {e}")
    # Fall back to individual creates (may hit validation errors)
    for res in reservations_to_create[:10]:
        try:
            res.save()
            print(f"   Created 1 reservation individually")
        except Exception as e2:
            pass

print(f"   Total reservations created: {Reservation.objects.filter(is_synthetic=True).count()}")
print(f"   Weeks covered: {len(week_data)}")

# Create maintenance records
print("[5] Creating maintenance records...")
maintenance_count = 0
for week_offset in range(16):
    week_start = base_date + timedelta(weeks=week_offset)
    
    for facility in random.sample(facilities, random.randint(1, 2)):
        m_date = week_start + timedelta(days=random.randint(0, 6))
        hour = random.randint(14, 18)
        
        try:
            maintenance = FacilityMaintenance.objects.create(
                facility=facility,
                title=random.choice(['HVAC Maintenance', 'Cleaning', 'Equipment Inspection', 'Electrical Work']),
                description='Routine maintenance',
                maintenance_date=m_date,
                start_time=time(hour, 0, 0),
                end_time=time(hour + 1, 0, 0),
                status=random.choice(['SCHEDULED', 'COMPLETED']),
                is_synthetic=True,
            )
            maintenance_count += 1
        except Exception as e:
            pass

print(f"   Created {maintenance_count} maintenance records")

# Verify data was created
actual_res_count = Reservation.objects.filter(is_synthetic=True).count()
actual_weeks_data = {}
for res in Reservation.objects.filter(is_synthetic=True):
    week_key = res.reservation_date.strftime('%Y-W%U')
    if week_key not in actual_weeks_data:
        actual_weeks_data[week_key] = {'approved': 0, 'total': 0}
    actual_weeks_data[week_key]['total'] += 1
    if res.status == Reservation.Status.APPROVED:
        actual_weeks_data[week_key]['approved'] += 1

# Print summary
print("\n" + "=" * 70)
print("SUMMARY: Test Fixtures Created")
print("=" * 70)
today = timezone.localdate()
print(f"""
Current System Date: {today}

Facilities: {len(facilities)}
  - ComLab 101 (capacity 30)
  - Gym South (capacity 50)
  - Conference Room A (capacity 20)
  - ComLab 102 (capacity 25)

Reservations: {actual_res_count} total
  - Distributed across {len(actual_weeks_data)} weeks
  - Statuses: APPROVED, PENDING, REJECTED, CANCELLED
  - Date range: {base_date.isoformat()} to {(base_date + timedelta(weeks=20)).isoformat()}

Maintenance Records: {maintenance_count}

Historical Demand by Week (approved reservations):
""")

for week_key in sorted(actual_weeks_data.keys())[-5:]:
    data = actual_weeks_data[week_key]
    print(f"  {week_key}: {data['approved']} approved / {data['total']} total")

print("\nReady for analytics demonstration!")
