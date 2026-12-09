# Analytics Demonstration - Quick Start Guide

## Overview

This guide demonstrates all 5 working analytics components using actual local test data **without modifying production configuration**.

**What's Included**:
- 153 synthetic test reservations across 22 weeks
- 4 facility types with realistic demand patterns
- Local SQLite database (isolated from production Aiven connection)
- All 5 analytics endpoints working

---

## Setup Instructions

### Prerequisites

- Python 3.x with Django installed
- Virtual environment activated (`.venv`)

### Step 1: Run Migrations for Demo Database

```bash
python run_demo_migrate.py
```

This creates all required tables in a fresh local SQLite database.

**Expected Output**: "Migrations complete!"

---

### Step 2: Create Test Data

```bash
python run_demo_setup.py
```

This generates 150+ synthetic reservations across 22 weeks of history.

**Expected Output**:
```
Reservations: 153 total
  - Distributed across 22 weeks
  - Statuses: APPROVED, PENDING, REJECTED, CANCELLED
  - Date range: 2026-07-08 to 2026-11-25
Maintenance Records: 22
```

---

### Step 3: Run All Analytics Components

```bash
python run_demo_all_components.py
```

This executes all 5 analytics endpoints and displays actual results.

---

## Component Output Reference

### 1. Descriptive Analytics (Reservation KPIs)

**What It Shows**: Current state metrics

```
Total Reservations: 153
Approved: 94 (70.7%)
Rejected: 17 (12.8%)
Cancelled: 22 (14.4%)
Pending: 20 (13.1%)
```

**Key Insight**: 70.7% approval rate on reviewed requests

---

### 2. Facility Demand Ranking

**What It Shows**: Which facilities are most used

```
1. ComLab 102 - 42 total (26 approved, 1.04x capacity)
2. Gym South - 41 total (27 approved, 0.54x capacity)
3. ComLab 101 - 36 total (21 approved, 0.70x capacity)
4. Conference Room A - 34 total (20 approved, 1.00x capacity)
```

**Key Insight**: ComLab 102 is over capacity (1.04), Conference Room A at capacity

---

### 3. Predictive Forecast

**What It Shows**: 4-week demand prediction

```
Method: Exponential Smoothing (using 22 weeks history)

Week 2026-12-14 to 2026-12-20: 3 reservations (bounds: 0-5)
Week 2026-12-21 to 2026-12-27: 3 reservations (bounds: 0-5)
Week 2026-12-28 to 2027-01-03: 3 reservations (bounds: 0-5)
Week 2027-01-04 to 2027-01-10: 3 reservations (bounds: 0-5)
```

**Key Insight**: Forecast method chosen appropriately (exponential smoothing for <52 weeks data)

---

### 4. Prescriptive Recommendations

**What It Shows**: Actionable, evidence-based recommendations

```
1. [HIGH] Equipment maintenance alert for ComLab 102
   Evidence: High usage intensity (1.04x capacity)
   
2. [HIGH] Equipment maintenance alert for Conference Room A
   Evidence: At capacity usage (1.00x capacity)
   
3. [HIGH] Schedule maintenance during low-occupancy periods
   Evidence: Clear off-peak windows identified
   
4. [MEDIUM] Extend operating hours on peak-demand days
   Evidence: Concentrated booking demand on specific days
```

**Key Insight**: 4 recommendations based on actual facility usage patterns

---

### 5. Calendar Endpoint

**What It Shows**: Month view with event counts

```
Month: 2026-12 (December 2026)
Calendar Days: 31 ✓ (Correct)

December 1: 1 reservation, 0 maintenance events
December 31: 0 reservations, 0 maintenance events
```

**Key Insight**: Returns correct calendar structure with event summaries

---

## Direct API Testing (Optional)

If you want to test endpoints directly:

```bash
# Start Django development server
python manage.py runserver

# In another terminal, test endpoints:
curl http://127.0.0.1:8000/api/analytics/reservation-kpis/
curl http://127.0.0.1:8000/api/analytics/facility-demand/
curl http://127.0.0.1:8000/api/analytics/demand-forecast/
curl http://127.0.0.1:8000/api/analytics/recommendations/
curl "http://127.0.0.1:8000/api/analytics/system-calendar/?month=2026-12"
```

---

## Important Notes

### Data Isolation
- Test data exists only in local `db.sqlite3` (created by demo_settings.py)
- Production `.env` file is **unchanged**
- Production settings.py is **unchanged**
- No remote Aiven connections attempted

### Synthetic Records
- All test reservations marked with `is_synthetic=True` flag
- Can be cleaned with: `Reservation.objects.filter(is_synthetic=True).delete()`
- Production data untouched

### Forecast Limitations
- Uses 22 weeks of test data (actual seasonal naive requires 52+ weeks)
- Exponential smoothing is appropriate for this amount of history
- Real production data would improve forecast accuracy

### Database Configuration
- Production uses: `config/settings.py` + `.env` (Aiven MySQL)
- Demo uses: `demo_settings.py` (local SQLite)
- **No production configuration changes made**

---

## Troubleshooting

### "No such table: reservations_reservation"
Run migrations first:
```bash
python run_demo_migrate.py
```

### "Module not found: django"
Activate virtual environment:
```bash
# On Windows:
.\.venv\Scripts\Activate.ps1
```

### "Analytics database alias not configured" (HTTP 503)
This is expected in production (analytics DB not set up). In demo, should not occur.  
If you see this in demo:
```bash
# Delete old database and start over:
rm db.sqlite3
python run_demo_migrate.py
python run_demo_setup.py
python run_demo_all_components.py
```

---

## Clean Up

To remove test data without affecting production:

```python
python manage.py shell
>>> from reservations.models import Reservation
>>> Reservation.objects.filter(is_synthetic=True).delete()
>>> from facilities.models import Facility
>>> Facility.objects.filter(is_synthetic=True).delete()
```

Or delete the entire demo database:
```bash
rm db.sqlite3
# Then run migrations/setup again when needed
```

---

## Full Demonstration Output

See `ANALYTICS_DEMONSTRATION_FINAL.md` for detailed numerical results of all components.
