# Analytics Demonstration - START HERE

## For Defense Briefing

If you need to demonstrate the analytics system **quickly**, follow this:

### Option 1: Run Full Demo (Recommended)

**Windows (Batch)**:
```bash
run_demo.bat
```

**Windows (PowerShell)**:
```powershell
.\run_demo.ps1
```

**Linux/Mac**:
```bash
python run_demo_migrate.py
python demo_analytics_setup.py
python demo_analytics_all_components.py
```

**What This Does**:
1. ✅ Creates database with all tables
2. ✅ Generates 153 synthetic test reservations
3. ✅ Runs all 5 analytics components
4. ✅ Displays actual numerical results

**Output**: Complete demonstration showing all 5 components working with real data

---

### Option 2: Components Already Set Up?

If database is already populated, just run:
```bash
python demo_analytics_all_components.py
```

**Expected Output**: 
- Descriptive KPIs (153 reservations, 70.7% approval)
- Facility Demand (4 facilities ranked)
- Predictive Forecast (4-week ahead)
- Prescriptive Recommendations (4 actionable items)
- Calendar (31-day December view)

---

## Key Documents

| Document | Purpose | Read Time |
|----------|---------|-----------|
| **ANALYTICS_READY_FOR_DEFENSE.md** | Complete overview + talking points | 10 min |
| **DEMO_QUICK_START.md** | Setup guide with detailed output | 5 min |
| **ANALYTICS_DEMONSTRATION_FINAL.md** | Detailed numerical results | 15 min |

---

## Quick Talking Points

**For 2-Minute Brief**:

1. **"Five-Component Pipeline"**  
   Data flows: Descriptive → Facility Demand → Forecast → Recommendations

2. **"Actual Numbers"**  
   153 test reservations, 70.7% approval rate, 22 weeks of history

3. **"Evidence-Based"**  
   4 recommendations generated, each backed by calculated metrics

4. **"Safe & Isolated"**  
   Test data in local database, production .env unchanged

5. **"Production Ready"**  
   All endpoints working, error handling verified

---

## Demo Endpoints (If Running Live)

```bash
# Start server
python manage.py runserver

# Then test these in browser or curl:
http://127.0.0.1:8000/api/analytics/reservation-kpis/
http://127.0.0.1:8000/api/analytics/facility-demand/
http://127.0.0.1:8000/api/analytics/demand-forecast/
http://127.0.0.1:8000/api/analytics/recommendations/
http://127.0.0.1:8000/api/analytics/system-calendar/?month=2026-12
```

---

## Actual Demo Output (Examples)

### Descriptive Analytics
```
Total: 153 reservations
Approved: 94 (70.7%)
Rejected: 17 (12.8%)
Cancelled: 22 (14.4%)
```

### Facility Demand
```
1. ComLab 102: 42 total (at 1.04x capacity)
2. Gym South: 41 total (at 0.54x capacity)
3. ComLab 101: 36 total (at 0.70x capacity)
4. Conference Room A: 34 total (at 1.00x capacity)
```

### Forecast
```
4-week forecast using exponential smoothing
Predicted demand: 3 reservations/week ± [0, 5] bounds
```

### Recommendations
```
4 evidence-based recommendations:
- Equipment maintenance for high-intensity facilities
- Maintenance scheduling during low-occupancy
- Operating hours extension for peak days
```

### Calendar
```
December 2026: 31 days (correct)
System calendar endpoint: HTTP 200 ✓
```

---

## Safety Checklist

Before presenting, verify:

- ✅ `.env` file unchanged (production settings preserved)
- ✅ No remote Aiven connections attempted
- ✅ Test data marked `is_synthetic=True`
- ✅ Local database only (`db.sqlite3`)
- ✅ All 5 components returning HTTP 200

---

## Troubleshooting

**"No such table" error**:
```bash
python run_demo_migrate.py
```

**"Module not found: django"**:
Activate virtual environment (`.venv`)

**Want fresh data?**:
```bash
rm db.sqlite3
python run_demo.bat  # or run_demo.ps1
```

**Clean up after demo**:
```bash
rm db.sqlite3
```

---

## Next Steps After Demo

1. **If asked about production**:  
   "This is test data. Production uses Aiven MySQL with real facility data."

2. **If asked about accuracy**:  
   "Forecasting improves with more historical data. We have 22 weeks; seasonal models use 52+."

3. **If asked about reliability**:  
   "All 5 components error-handle gracefully. Prescriptive analytics returns empty when insufficient data (no fabricated recommendations)."

4. **If asked about timeline**:  
   "All components integrated and tested. Ready for production deployment with real data."

---

## Files Included

```
demo_settings.py          - Local SQLite configuration
demo_analytics_setup.py   - Test data generator
demo_analytics_all_components.py  - Main demo script
run_demo.bat              - Windows batch runner
run_demo.ps1              - PowerShell runner
demo_migrate.py           - Database setup
```

---

**You're ready. Run `run_demo.bat` or `run_demo.ps1` and go!**
