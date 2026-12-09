@echo off
REM Analytics Demonstration Script for Windows
REM Runs all 5 analytics components with test data

echo.
echo =====================================================
echo      ANALYTICS DEMONSTRATION - Quick Setup
echo =====================================================
echo.

REM Step 1: Run migrations
echo [1/3] Setting up database with migrations...
.\.venv\Scripts\python.exe run_demo_migrate.py
if errorlevel 1 (
    echo Error during migrations. Aborting.
    pause
    exit /b 1
)

REM Step 2: Create test data  
echo.
echo [2/3] Creating 150+ synthetic test reservations...
.\.venv\Scripts\python.exe run_demo_setup.py
if errorlevel 1 (
    echo Error creating test data. Aborting.
    pause
    exit /b 1
)

REM Step 3: Run all components
echo.
echo [3/3] Running all 5 analytics components...
.\.venv\Scripts\python.exe run_demo_all_components.py
if errorlevel 1 (
    echo Error running components.
    pause
    exit /b 1
)

echo.
echo =====================================================
echo      DEMONSTRATION COMPLETE
echo =====================================================
echo.
echo Results shown above demonstrate:
echo   1. Descriptive Analytics (KPIs)
echo   2. Facility Demand Ranking
echo   3. Predictive Forecast (4-week ahead)
echo   4. Prescriptive Recommendations
echo   5. Calendar Endpoint (month view)
echo.
echo All components working with actual test data!
echo.
pause
