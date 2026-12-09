# Analytics Demonstration Script for PowerShell
# Runs all 5 analytics components with test data

Write-Host ""
Write-Host "====================================================="
Write-Host "     ANALYTICS DEMONSTRATION - Quick Setup"
Write-Host "====================================================="
Write-Host ""

$venv_python = ".\.venv\Scripts\python.exe"

# Step 1: Run migrations
Write-Host "[1/3] Setting up database with migrations..."
& $venv_python run_demo_migrate.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error during migrations. Aborting."
    Read-Host "Press Enter to exit"
    exit 1
}

# Step 2: Create test data  
Write-Host ""
Write-Host "[2/3] Creating 150+ synthetic test reservations..."
& $venv_python run_demo_setup.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error creating test data. Aborting."
    Read-Host "Press Enter to exit"
    exit 1
}

# Step 3: Run all components
Write-Host ""
Write-Host "[3/3] Running all 5 analytics components..."
& $venv_python run_demo_all_components.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error running components."
    Read-Host "Press Enter to exit"
    exit 1
}

Write-Host ""
Write-Host "====================================================="
Write-Host "     DEMONSTRATION COMPLETE"
Write-Host "====================================================="
Write-Host ""
Write-Host "Results shown above demonstrate:"
Write-Host "  1. Descriptive Analytics (KPIs)"
Write-Host "  2. Facility Demand Ranking"
Write-Host "  3. Predictive Forecast (4-week ahead)"
Write-Host "  4. Prescriptive Recommendations"
Write-Host "  5. Calendar Endpoint (month view)"
Write-Host ""
Write-Host "All components working with actual test data!"
Write-Host ""
Read-Host "Press Enter to exit"
