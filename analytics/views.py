"""
Analytics JSON API views - Phase 6.5.2.

Provides read-only JSON endpoints for analytics dashboards and reports.

Access Control:
- ADMIN role: Full access to all endpoints
- STAFF role: Denied (not analytics viewers by design)
- REQUESTER role: Denied (not analytics viewers by design)
- Unauthenticated users: Denied (redirect to login)

Error Handling:
- Invalid parameters: HTTP 400 with detailed error messages
- Database unavailable: HTTP 503 Service Unavailable (safe fail-fast)
- Permission denied: HTTP 403 Forbidden
- All error responses are JSON with consistent structure
"""

import json
from datetime import datetime, date
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from accounts.models import User
from analytics import services, forecasting


# ============================================================================
# AUTHORIZATION DECORATORS & AUTHENTICATION
# ============================================================================

def require_auth_json(view_func):
    """
    Decorator for JSON API endpoints that require authentication.
    
    Returns:
    - HTTP 401 JSON (not redirect) for unauthenticated users
    - Allows view to check roles/permissions
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse(
                {
                    'error': 'Authentication required',
                    'detail': 'You must be authenticated to access this endpoint.',
                },
                status=401,
            )
        return view_func(request, *args, **kwargs)
    return wrapper

def admin_only(view_func):
    """
    Decorator for views that restrict access to ADMIN role only.
    
    Returns:
    - HTTP 403 if user is authenticated but doesn't have ADMIN role
    - HTTP 401 (redirect) if user is not authenticated (handled by @login_required)
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.role != User.Role.ADMIN:
            return JsonResponse(
                {
                    'error': 'Permission denied',
                    'detail': 'Only ADMIN users can access analytics endpoints.',
                    'required_role': User.Role.ADMIN,
                },
                status=403,
            )
        return view_func(request, *args, **kwargs)
    return wrapper


# ============================================================================
# ERROR RESPONSE HELPERS
# ============================================================================

def error_response(message, detail='', status=400, **kwargs):
    """
    Create a consistent JSON error response.
    
    Args:
        message: Error title/category
        detail: Detailed error explanation
        status: HTTP status code
        **kwargs: Additional fields to include in response
    
    Returns:
        JsonResponse with consistent error structure
    """
    response = {
        'error': message,
        'detail': detail,
    }
    response.update(kwargs)
    return JsonResponse(response, status=status)


def database_unavailable_response():
    """Return HTTP 503 when analytics database is unavailable."""
    return error_response(
        'Service unavailable',
        'Analytics database is unavailable. Please try again later.',
        status=503,
    )


# ============================================================================
# PARAMETER VALIDATION HELPERS
# ============================================================================

def parse_date(date_str, param_name='date'):
    """
    Parse ISO format date string (YYYY-MM-DD).
    
    Args:
        date_str: Date string to parse
        param_name: Parameter name for error messages
    
    Returns:
        date object or error tuple (error_response, None)
    """
    if not date_str:
        return date_str, None
    
    try:
        dt = datetime.fromisoformat(date_str)
        return dt.date(), None
    except (ValueError, TypeError) as e:
        err = error_response(
            'Invalid parameter',
            f'{param_name} must be ISO format (YYYY-MM-DD). Got: {date_str}',
            status=400,
        )
        return None, err


# ============================================================================
# ENDPOINT: Reservation KPIs
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def reservation_kpis(request):
    """
    GET /api/analytics/reservation-kpis/
    
    Returns Key Performance Indicators for reservations:
    - Total reservation count (all statuses)
    - Approval rate (approved / reviewed)
    - Rejection rate (rejected / reviewed)
    - Cancellation rate (cancelled / total)
    - Average days to approval
    
    Response (200 OK):
    {
        "total_reservations": 5000,
        "approved_count": 2689,
        "rejected_count": 821,
        "cancelled_count": 1090,
        "pending_count": 400,
        "approval_rate": 0.5850,
        "rejection_rate": 0.1780,
        "cancellation_rate": 0.2180,
        "average_days_to_approval": 2.85
    }
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        kpis = services.get_reservation_kpis()
        response_data = {
            **services._get_data_source_indicator(),
            **kpis
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        # Analytics database unavailable (safe fail-fast)
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Reservation Status Distribution
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def status_distribution(request):
    """
    GET /api/analytics/status-distribution/
    
    Returns count of reservations by status.
    
    Response (200 OK):
    {
        "APPROVED": 2689,
        "REJECTED": 821,
        "CANCELLED": 1090,
        "PENDING": 400
    }
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        distribution = services.get_reservation_status_distribution()
        response_data = {
            **services._get_data_source_indicator(),
            'distribution': distribution
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Monthly Reservation Trends
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def monthly_trends(request):
    """
    GET /api/analytics/monthly-trends/?start_date=2024-01-01&end_date=2024-12-31
    
    Returns monthly reservation trends with status breakdown.
    
    Query Parameters:
    - start_date (optional): ISO format date (YYYY-MM-DD). Default: 24 months ago
    - end_date (optional): ISO format date (YYYY-MM-DD). Default: today
    
    Response (200 OK):
    [
        {
            "month": "2024-01",
            "submitted_count": 420,
            "approved_count": 245,
            "rejected_count": 75,
            "cancelled_count": 100,
            "total": 420
        },
        ...
    ]
    
    Error Responses:
    - 400 Bad Request: Invalid date format or parameter
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    # Parse optional date parameters
    start_date_str = request.GET.get('start_date', '')
    end_date_str = request.GET.get('end_date', '')
    
    start_date, err = parse_date(start_date_str, 'start_date') if start_date_str else (None, None)
    if err:
        return err
    
    end_date, err = parse_date(end_date_str, 'end_date') if end_date_str else (None, None)
    if err:
        return err
    
    # Validate date range if both provided
    if start_date and end_date:
        if start_date > end_date:
            return error_response(
                'Invalid parameter',
                f'start_date ({start_date}) must be before or equal to end_date ({end_date})',
                status=400,
            )
    
    try:
        trends = services.get_monthly_trends(start_date=start_date, end_date=end_date)
        response_data = {
            **services._get_data_source_indicator(),
            'trends': trends
        }
        return JsonResponse(response_data, safe=False, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Facility Demand
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def facility_demand(request):
    """
    GET /api/analytics/facility-demand/
    
    Returns facilities ranked by reservation demand (highest to lowest).
    
    Response (200 OK):
    [
        {
            "facility_id": 1,
            "facility_name": "Lab A",
            "facility_type": "Computer Lab",
            "reservation_count": 856,
            "approved_count": 500,
            "capacity": 50
        },
        ...
    ]
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        demand = services.get_facility_demand()
        response_data = {
            **services._get_data_source_indicator(),
            'facilities': demand
        }
        return JsonResponse(response_data, safe=False, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Peak Booking Periods
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def peak_booking_periods(request):
    """
    GET /api/analytics/peak-booking-periods/
    
    Returns peak booking patterns by hour, day of week, and facility.
    
    Response (200 OK):
    {
        "by_hour": {
            "9": 245,
            "10": 312,
            "14": 198,
            ...
        },
        "by_day_of_week": {
            "0": 420,
            "1": 450,
            "2": 435,
            ...
        },
        "by_facility": [
            {
                "facility_name": "Lab A",
                "count": 856
            },
            ...
        ]
    }
    
    Notes:
    - Hour values: 0-23 (24-hour format)
    - Day of week: 0=Monday, 1=Tuesday, ..., 6=Sunday
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        peaks = services.get_peak_booking_periods()
        # Convert integer keys to strings for JSON serialization
        peaks['by_hour'] = {str(k): v for k, v in peaks['by_hour'].items()}
        peaks['by_day_of_week'] = {str(k): v for k, v in peaks['by_day_of_week'].items()}
        response_data = {
            **services._get_data_source_indicator(),
            **peaks
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Facility Booking Intensity
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def facility_booking_intensity(request):
    """
    GET /api/analytics/facility-booking-intensity/
    
    Returns facility booking intensity scores (approved reservations / capacity).
    
    IMPORTANT: This metric measures BOOKING INTENSITY, NOT occupancy utilization.
    It represents scheduled bookings relative to capacity, not simultaneous occupancy.
    
    Response (200 OK):
    {
        "_data_source": "synthetic_test_data: This dashboard displays analysis of synthetic reservation...",
        "data": [
            {
                "facility_id": 1,
                "facility_name": "Lab A",
                "facility_type": "Computer Lab",
                "capacity": 50,
                "approved_reservations": 245,
                "booking_intensity": 4.9000
            },
            ...
        ]
    }
    
    Interpretation:
    - 0.0-0.5: Low intensity (plenty of available capacity)
    - 0.5-1.0: Moderate intensity (reasonable utilization)
    - 1.0+: High intensity (more bookings than capacity can support in single slot)
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        intensity = services.get_facility_booking_intensity()
        response_data = {
            **services._get_data_source_indicator(),
            'data': intensity
        }
        return JsonResponse(response_data, safe=False, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Demand Forecast (Phase 6.5.3)
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def demand_forecast(request):
    """
    GET /api/analytics/demand-forecast/
    
    Returns 4-week demand forecast using historical reservation data.
    
    METHODOLOGY: Seasonal Naive with Exponential Smoothing Fallback
    
    Seasonal Naive (Primary):
    - Uses historical average from same week in previous years
    - Requires ≥52 weeks of history
    - Handles yearly seasonality
    
    Exponential Smoothing (Fallback):
    - Exponentially weighted moving average (α=0.3)
    - Requires ≥10 weeks of history
    - Adapts to recent trends, ignores seasonality
    
    Last Year Average (Extreme Fallback):
    - Uses overall mean of all history
    - Requires ≥10 weeks of history
    - Very low confidence, minimal training data
    
    Query Parameters:
    - reference_date (optional): ISO format date (YYYY-MM-DD). Default: today
      Forecast uses historical data strictly before this date.
    
    Response (200 OK):
    {
        "forecasts": [
            {
                "week_start_date": "2024-10-21",
                "week_end_date": "2024-10-27",
                "predicted_demand": 425,
                "historical_mean": 410.5,
                "historical_std": 35.2,
                "lower_bound": 356,
                "upper_bound": 495,
                "method": "seasonal_naive",
                "confidence_note": "High confidence (based on multi-year seasonal pattern)",
                "observations_in_pattern": 3
            },
            ...
        ],
        "method_used": "seasonal_naive",
        "historical_weeks_used": 156,
        "forecast_reference_date": "2024-10-19",
        "limitations": [
            "Assumes year-over-year seasonality is stable",
            "Cannot detect trend changes",
            "Less accurate during seasonal pattern changes"
        ],
        "evaluation_metrics": null
    }
    
    Field Descriptions:
    - week_start_date/week_end_date: ISO dates for forecast week (Monday-Sunday)
    - predicted_demand: Predicted reservation count (integer)
    - historical_mean: Mean demand from corresponding historical weeks
    - historical_std: Standard deviation of historical demand
    - lower_bound/upper_bound: 95% confidence interval
    - method: Method used for this specific forecast
    - confidence_note: Human-readable confidence assessment
    - observations_in_pattern: (seasonal_naive) Number of historical years averaged
    - smoothing_parameter: (exponential_smoothing) Value of α
    
    Error Responses:
    - 400 Bad Request: Invalid reference_date format
    - 401 Unauthorized: User not authenticated (returned as JSON)
    - 403 Forbidden: User does not have ADMIN role
    - 422 Unprocessable Entity: Insufficient historical data for any forecasting method
    - 503 Service Unavailable: Analytics database not configured
    
    IMPORTANT LIMITATIONS:
    - Requires minimum 10 weeks of historical data
    - Seasonal naive requires 52+ weeks (one year)
    - Assumes historical patterns continue
    - Cannot predict structural breaks or unprecedented events
    - Confidence intervals are symmetric (assumes normal distribution)
    - Does not account for external factors (holidays, events, policy changes)
    
    BACKTESTING:
    - Not included in this endpoint (available separately)
    - MAE typically 15-25% of mean demand for stable seasons
    - Performance degrades during data changes or unusual patterns
    """
    # Parse optional reference_date parameter
    ref_date_str = request.GET.get('reference_date', '')
    
    if ref_date_str:
        try:
            ref_date = datetime.fromisoformat(ref_date_str).date()
        except (ValueError, TypeError):
            return error_response(
                'Invalid parameter',
                f'reference_date must be ISO format (YYYY-MM-DD). Got: {ref_date_str}',
                status=400,
            )
    else:
        ref_date = None
    
    # Generate forecast
    try:
        forecast_result = forecasting.forecast_demand(ref_date, forecast_weeks=4)
        response_data = {
            **services._get_data_source_indicator(),
            'forecast': forecast_result
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        # Analytics database unavailable
        return database_unavailable_response()
    except ValueError as e:
        # Insufficient data
        return error_response(
            'Unprocessable entity',
            f'Cannot generate forecast: {str(e)}',
            status=422,
        )


# ============================================================================
# ENDPOINT: Peak Hours Analysis
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def peak_hours(request):
    """
    GET /api/analytics/peak-hours/
    
    Returns peak booking hours analysis showing which hours have highest reservation volume.
    
    Response (200 OK):
    {
        "peak_hours": [
            {"hour": 14, "count": 120},
            {"hour": 15, "count": 115},
            {"hour": 13, "count": 108}
        ],
        "all_hours": {
            "0": 5, "1": 2, ..., "23": 45
        }
    }
    
    Notes:
    - Hour values: 0-23 (24-hour format)
    - peak_hours list shows top 3 busiest hours, sorted by count descending
    - all_hours provides complete hourly breakdown for charting
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        result = services.PredictiveAnalytics.compute_peak_hours()
        response_data = {
            **services._get_data_source_indicator(),
            **result
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Occupancy by Facility
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def occupancy_by_facility(request):
    """
    GET /api/analytics/occupancy-by-facility/?start_date=2024-01-01&end_date=2024-12-31
    
    Returns occupancy rate for each facility over a date range.
    
    Query Parameters:
    - start_date (optional): ISO format date (YYYY-MM-DD). Default: 30 days ago
    - end_date (optional): ISO format date (YYYY-MM-DD). Default: today
    
    Response (200 OK):
    {
        "facilities": [
            {
                "facility_id": 1,
                "facility_name": "Lab A",
                "occupancy": 0.75,
                "occupancy_percent": 75.0,
                "reservation_count": 45,
                "capacity": 30
            },
            ...
        ]
    }
    
    Notes:
    - Occupancy is calculated as: approved_reservations / (days * operating_hours)
    - Facilities sorted by occupancy descending (highest occupancy first)
    
    Error Responses:
    - 400 Bad Request: Invalid date format or parameter
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    # Parse optional date parameters
    start_date_str = request.GET.get('start_date', '')
    end_date_str = request.GET.get('end_date', '')
    
    start_date, err = parse_date(start_date_str, 'start_date') if start_date_str else (None, None)
    if err:
        return err
    
    end_date, err = parse_date(end_date_str, 'end_date') if end_date_str else (None, None)
    if err:
        return err
    
    # Validate date range if both provided
    if start_date and end_date:
        if start_date > end_date:
            return error_response(
                'Invalid parameter',
                f'start_date ({start_date}) must be before or equal to end_date ({end_date})',
                status=400,
            )
    
    try:
        result = services.PredictiveAnalytics.compute_occupancy_by_facility(
            start_date=start_date,
            end_date=end_date
        )
        response_data = {
            **services._get_data_source_indicator(),
            **result
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Recommendations
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def recommendations(request):
    """
    GET /api/analytics/recommendations/
    
    Returns actionable recommendations based on predictive analytics.
    
    Response (200 OK):
    {
        "_data_source": "synthetic_test_data: This dashboard displays analysis of synthetic reservation...",
        "recommendations": [
            {
                "priority": "high",
                "title": "Schedule maintenance during low-occupancy periods",
                "description": "Identified low-occupancy windows: Friday 5-7pm",
                "action": "Create maintenance records for identified time slots",
                "impact": "Minimize disruption to users"
            },
            ...
        ]
    }
    
    Priorities:
    - high: Critical action items (capacity issues, equipment risk)
    - medium: Important but not urgent (extended hours, scheduling)
    - low: Nice-to-have optimizations
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        result = services.PrescriptiveAnalytics.generate_recommendations()
        response_data = {
            **services._get_data_source_indicator(),
            **result
        }
        return JsonResponse(response_data, status=200)
    except RuntimeError as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Facility Health Overview
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def facility_health_overview(request):
    """
    GET /api/analytics/facility-health-overview/
    
    Lists all facilities with health status summary.
    
    Response (200 OK):
    {
        "facilities": [
            {
                "facility_id": 1,
                "facility_name": "ComLab 1",
                "health_status": "excellent",
                "demand_level": "high",
                "maintenance_burden": "medium",
                "has_ac": true,
                "is_concerning": false
            },
            {
                "facility_id": 2,
                "facility_name": "Gym",
                "health_status": "fair",
                "demand_level": "medium",
                "maintenance_burden": "high",
                "has_ac": false,
                "is_concerning": true
            },
            ...
        ]
    }
    
    Health Status Values:
    - excellent: Low maintenance, good equipment, manageable demand
    - good: Adequate maintenance, standard equipment, normal demand
    - fair: Moderate maintenance, some concerns, elevated demand
    - poor: High maintenance, missing critical equipment, overwhelming demand
    
    Demand Level Values:
    - high: Booking intensity >1.0
    - medium: Booking intensity 0.5-1.0
    - low: Booking intensity <0.5
    
    Maintenance Burden Values:
    - high: Above 1 std dev above average maintenance
    - medium: Near average maintenance
    - low: Below average maintenance
    
    Results are sorted by health_status (poor → good).
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        # Get all facility health metrics
        from facilities.models import Facility
        
        db = services.ConditionAnalytics._get_analytics_db()
        all_facilities = Facility.objects.using(db).filter(is_synthetic=True)
        
        facilities_data = []
        
        for facility in all_facilities:
            # Get health metrics for each facility
            health_metrics = services.ConditionAnalytics.get_facility_health_metrics(facility.id)
            
            # Get equipment info
            equipment_info = services.ConditionAnalytics.parse_equipment_list(facility.equipment_list)
            
            # Get maintenance burden to determine if concerning
            burden = services.ConditionAnalytics.get_maintenance_burden(facility.id)
            
            # Get demand-maintenance correlation to check if concerning
            correlation = services.ConditionAnalytics.correlate_maintenance_with_demand(facility.id)
            
            facilities_data.append({
                'facility_id': facility.id,
                'facility_name': facility.name,
                'health_status': health_metrics['health_status'],
                'demand_level': correlation['demand_level'],
                'maintenance_burden': correlation['maintenance_burden'],
                'has_ac': equipment_info['has_ac'],
                'is_concerning': correlation['is_concerning']
            })
        
        # Sort by health_status (poor → excellent)
        status_order = {'poor': 0, 'fair': 1, 'good': 2, 'excellent': 3}
        facilities_data.sort(key=lambda x: status_order.get(x['health_status'], 4))
        
        response_data = {
            **services._get_data_source_indicator(),
            'facilities': facilities_data
        }
        return JsonResponse(response_data, status=200)
    
    except RuntimeError as e:
        return database_unavailable_response()
    except Exception as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Facility Health Detail
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def facility_health_detail(request, facility_id):
    """
    GET /api/analytics/facility-health/<facility_id>/
    
    Detailed health assessment for a single facility.
    
    URL Parameters:
    - facility_id: Integer ID of the facility
    
    Response (200 OK):
    Full output from ConditionAnalytics.get_facility_health_metrics() with keys:
    - facility_id: int
    - facility_name: str
    - health_status: "excellent"|"good"|"fair"|"poor"
    - metrics: dict with keys:
      * equipment: AC status, equipment list, etc.
      * maintenance: scheduled, completed, cancelled counts, etc.
      * demand: booking intensity, demand level, occupancy, etc.
      * combined_assessment: human-readable condition summary
    - recommendations: list of 1-3 specific action items for this facility
    
    Example Response:
    {
        "facility_id": 1,
        "facility_name": "ComLab 1",
        "health_status": "good",
        "metrics": {
            "equipment": {
                "has_ac": true,
                "ac_count": 2,
                "equipment_types": ["projector", "whiteboard", "ac unit 2"]
            },
            "maintenance": {
                "scheduled_count": 1,
                "completed_count": 3,
                "cancelled_count": 0,
                "has_pending_maintenance": true,
                "avg_maintenance_duration_days": 0.25,
                "maintenance_types": ["electrical", "plumbing"]
            },
            "demand": {
                "booking_intensity": 0.85,
                "demand_level": "high",
                "approved_reservations": 25,
                "capacity": 30,
                "occupancy_percent": 83.3
            },
            "combined_assessment": "ComLab 1 has booking intensity of 85% with 25 approved reservations against capacity of 30. Equipped with 2 AC units for climate control. 1 maintenance events are scheduled. Completed: 3, Cancelled: 0. Overall condition is good with manageable maintenance and demand."
        },
        "recommendations": [
            "Schedule the 1 pending maintenance event(s) during low-occupancy hours to minimize disruption to users.",
            "High demand detected (85%). Consider staggered scheduling or capacity expansion to reduce booking conflicts."
        ]
    }
    
    Error Responses:
    - 404 Not Found: Facility does not exist
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        from facilities.models import Facility
        
        db = services.ConditionAnalytics._get_analytics_db()
        
        # Check if facility exists
        try:
            facility = Facility.objects.using(db).get(id=facility_id)
        except Facility.DoesNotExist:
            return error_response(
                'Not found',
                f'Facility with ID {facility_id} does not exist.',
                status=404,
            )
        
        # Get detailed health metrics
        health_metrics = services.ConditionAnalytics.get_facility_health_metrics(facility_id)
        
        response_data = {
            **services._get_data_source_indicator(),
            **health_metrics
        }
        return JsonResponse(response_data, status=200)
    
    except RuntimeError as e:
        return database_unavailable_response()
    except Exception as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: Facility Health Issues
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def facility_health_issues(request):
    """
    GET /api/analytics/facility-health-issues/
    
    Lists all facilities with identified concerns.
    
    Response (200 OK):
    {
        "issues": [
            {
                "facility_id": 1,
                "facility_name": "ComLab 1",
                "issue_type": "high_demand_pending_maintenance",
                "severity": "high",
                "description": "ComLab 1 is under high demand (booking intensity 85%) with 1 pending maintenance events. Schedule maintenance during low-demand periods to minimize disruption."
            },
            {
                "facility_id": 2,
                "facility_name": "Gym",
                "issue_type": "ac_unavailable_high_demand",
                "severity": "high",
                "description": "Gym has no air conditioning but shows high demand (booking intensity 60%). During hot seasons, users may seek alternative facilities. Consider adding cooling capacity or implementing temperature controls."
            },
            ...
        ]
    }
    
    Issue Types:
    - high_demand_pending_maintenance: Facility busy + maintenance scheduled (high severity)
    - high_maintenance_burden: Excessive maintenance events (medium severity)
    - ac_unavailable_high_demand: No AC but high demand (high or medium severity based on demand)
    - frequent_maintenance: Pattern of repeated maintenance (medium severity)
    
    Results are sorted by severity (high first) then by facility_id.
    
    Error Responses:
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    try:
        # Get all identified issues
        issues = services.ConditionAnalytics.identify_facility_health_issues()
        
        # Format for response (remove supporting_data for simpler API)
        issues_simplified = [
            {
                'facility_id': issue['facility_id'],
                'facility_name': issue['facility_name'],
                'issue_type': issue['issue_type'],
                'severity': issue['severity'],
                'description': issue['description']
            }
            for issue in issues
        ]
        
        response_data = {
            **services._get_data_source_indicator(),
            'issues': issues_simplified
        }
        return JsonResponse(response_data, status=200)
    
    except RuntimeError as e:
        return database_unavailable_response()
    except Exception as e:
        return database_unavailable_response()


# ============================================================================
# ENDPOINT: System Calendar
# ============================================================================

@require_http_methods(['GET'])
@require_auth_json
@admin_only
def system_calendar(request):
    """
    GET /api/analytics/system-calendar/?month=2024-12
    
    Returns system-wide reservation and maintenance calendar data for a given month.
    
    Query Parameters:
    - month (required): ISO month string (YYYY-MM). Example: 2024-12
    
    Response (200 OK):
    {
        "month": "2024-12",
        "calendar": [
            {
                "date": "2024-12-01",
                "reservation_count": 5,
                "maintenance_count": 1,
                "total_events": 6,
                "reservations": [
                    {
                        "facility_name": "Lab A",
                        "time": "09:00-10:00",
                        "requester": "John Doe",
                        "status": "APPROVED"
                    }
                ],
                "maintenance": [
                    {
                        "facility_name": "Lab A",
                        "title": "HVAC Maintenance",
                        "time": "14:00-15:00",
                        "status": "SCHEDULED"
                    }
                ]
            },
            ...
        ]
    }
    
    Notes:
    - Returns all days in the month, including empty days
    - Reservations are filtered by status (APPROVED, PENDING, COMPLETED)
    - Maintenance includes SCHEDULED, COMPLETED, CANCELLED records
    
    Error Responses:
    - 400 Bad Request: Invalid or missing month parameter
    - 503 Service Unavailable: Analytics database not configured
    - 403 Forbidden: User does not have ADMIN role
    - 401 Unauthorized: User is not authenticated
    """
    month_str = request.GET.get('month', '')
    
    if not month_str:
        return error_response(
            'Invalid parameter',
            'month parameter is required (format: YYYY-MM)',
            status=400,
        )
    
    # Parse month string (YYYY-MM)
    try:
        parts = month_str.split('-')
        if len(parts) != 2:
            raise ValueError('Invalid format')
        year = int(parts[0])
        month = int(parts[1])
        if month < 1 or month > 12:
            raise ValueError('Month must be 1-12')
    except (ValueError, IndexError):
        return error_response(
            'Invalid parameter',
            f'month must be ISO format (YYYY-MM). Got: {month_str}',
            status=400,
        )
    
    try:
        # Build calendar for the month
        from datetime import datetime as dt, date as date_cls, timedelta
        from reservations.models import Reservation
        from facilities.models import FacilityMaintenance
        
        db = 'default'
        
        # Calculate date range for the month
        start_date = date_cls(year, month, 1)
        # Last day of month
        if month == 12:
            end_date = date_cls(year + 1, 1, 1) - timedelta(days=1)
        else:
            end_date = date_cls(year, month + 1, 1) - timedelta(days=1)
        
        # Query reservations for the month
        reservations_qs = (
            Reservation.objects
            .using(db)
            .filter(
                is_synthetic=True,
                reservation_date__gte=start_date,
                reservation_date__lte=end_date,
                status__in=['APPROVED', 'PENDING', 'COMPLETED']
            )
            .select_related('facility', 'requested_by')
            .order_by('reservation_date', 'start_time')
        )
        
        # Query maintenance for the month
        maintenance_qs = (
            FacilityMaintenance.objects
            .using(db)
            .filter(
                is_synthetic=True,
                maintenance_date__gte=start_date,
                maintenance_date__lte=end_date,
                status__in=['SCHEDULED', 'COMPLETED', 'CANCELLED']
            )
            .select_related('facility')
            .order_by('maintenance_date')
        )
        
        # Group by date
        calendar_data = []
        current_date = start_date
        
        while current_date <= end_date:
            # Get reservations for this date
            daily_reservations = [
                r for r in reservations_qs if r.reservation_date == current_date
            ]
            
            # Get maintenance for this date
            daily_maintenance = [
                m for m in maintenance_qs 
                if m.maintenance_date == current_date
            ]
            
            # Build day record
            day_record = {
                'date': current_date.isoformat(),
                'reservation_count': len(daily_reservations),
                'maintenance_count': len(daily_maintenance),
                'total_events': len(daily_reservations) + len(daily_maintenance),
                'reservations': [
                    {
                        'facility_name': r.facility.name,
                        'time': f'{r.start_time.strftime("%H:%M")}-{r.end_time.strftime("%H:%M")}',
                        'requester': r.requested_by.get_full_name() or r.requested_by.username,
                        'status': r.status,
                    }
                    for r in daily_reservations
                ],
                'maintenance': [
                    {
                        'facility_name': m.facility.name,
                        'title': m.title,
                        'time': f'{m.start_time.strftime("%H:%M")}-{m.end_time.strftime("%H:%M")}',
                        'status': m.status,
                    }
                    for m in daily_maintenance
                ],
            }
            
            calendar_data.append(day_record)
            current_date += timedelta(days=1)
        
        return JsonResponse({
            'month': month_str,
            'calendar': calendar_data
        }, status=200)
    
    except RuntimeError as e:
        return database_unavailable_response()
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        return error_response(
            'Internal server error',
            f'Error generating calendar: {str(e)[:100]}',
            status=500,
        )
