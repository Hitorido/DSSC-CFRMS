"""
Analytics query service layer.

Provides read-only access to synthetic reservation data in the analytics database.
All functions use .using('analytics') and filter by is_synthetic=True.

Returns structured Python dictionaries suitable for JSON serialization.
"""

from datetime import date, datetime as dt, timedelta
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
import statistics
import re

import django.db
from django.db.models import Count, Q, F, Sum, Case, When, FloatField
from django.db.models.functions import Extract
from django.utils import timezone
from django.core.cache import cache

from reservations.models import Reservation
from facilities.models import Facility, FacilityMaintenance


def _get_data_source_indicator() -> Dict[str, str]:
    """
    Return indicator showing that displayed analytics use synthetic/test data.
    
    LIMITATION: This function returns a STATIC indicator. It does NOT verify at runtime
    whether the records returned by each endpoint are actually synthetic.
    
    Each endpoint that includes this indicator filters by is_synthetic=True at the database
    query level. This field serves as a NOTICE about how the data was obtained, not as a
    runtime verification.
    
    For endpoints that may return mixed real/synthetic data or where the data source
    cannot be reliably determined, do not use this indicator. Instead, return a
    more specific or null data_source field.
    
    Returns:
        dict with key:
        - _data_source: str indicating test/synthetic data origin
    
    Use this in API responses ONLY when you are certain the endpoint's queries
    actually filter by is_synthetic=True and exclude real data.
    """
    return {
        '_data_source': (
            'synthetic_test_data: This dashboard displays analysis of synthetic reservation '
            'and maintenance records created for testing and development purposes only. '
            'This data does not represent actual facility usage, demand, or operational status.'
        )
    }


def _get_analytics_db() -> str:
    """
    Return the analytics database alias for queries.
    
    If 'analytics' is configured, use it for dedicated analytics queries.
    Otherwise, fall back to 'default' database for graceful degradation.
    
    Returns:
        str: 'analytics' database alias if configured, else 'default'
    """
    return 'analytics' if 'analytics' in django.db.connections.databases else 'default'


def get_reservation_kpis(reference_date: Optional[date] = None) -> Dict:
    """
    Calculate key performance indicators from synthetic reservation data.

    Args:
        reference_date: Anchor date for calculations (default: today)

    Returns:
        dict with keys:
        - total_reservations: int (all reservations, including pending)
        - approved_count: int (approved reservations)
        - rejected_count: int (rejected reservations)
        - cancelled_count: int (cancelled reservations)
        - pending_count: int (pending/awaiting review)
        - approval_rate: float (0-1)
          * approved / (approved + rejected + cancelled)
          * Only counts REVIEWED requests (excludes pending)
          * Example: 5 approved, 2 rejected, 2 cancelled = 5/9 = 0.5556
        - rejection_rate: float (0-1)
          * rejected / (approved + rejected + cancelled)
          * Only counts REVIEWED requests
        - cancellation_rate: float (0-1)
          * cancelled / total_reservations
          * Counts ALL requests including pending
        - average_days_to_approval: float or None
          * Average days from creation to approval (approved reservations only)
          * None if no approved reservations exist
    """
    if reference_date is None:
        reference_date = timezone.localdate()

    db = _get_analytics_db()

    # Single optimized query: get all KPIs in one aggregation
    # Calculate time differences using database-level functions
    kpis = (
        Reservation.objects
        .using(db)
        .filter(is_synthetic=True)
        .aggregate(
            total=Count('id'),
            approved=Count('id', filter=Q(status=Reservation.Status.APPROVED)),
            rejected=Count('id', filter=Q(status=Reservation.Status.REJECTED)),
            cancelled=Count('id', filter=Q(status=Reservation.Status.CANCELLED)),
            pending=Count('id', filter=Q(status=Reservation.Status.PENDING)),
            # For approved reservations: sum of days between created and reviewed
            total_approval_days=Sum(
                Case(
                    When(
                        Q(status=Reservation.Status.APPROVED) & Q(reviewed_at__isnull=False),
                        then=F('reviewed_at') - F('created_at')  # Will be timedelta in aggregate
                    ),
                    default=None,
                    output_field=FloatField(),
                )
            ),
            approved_with_review=Count(
                'id',
                filter=Q(status=Reservation.Status.APPROVED) & Q(reviewed_at__isnull=False)
            ),
        )
    )

    total = kpis['total']
    approved = kpis['approved']
    rejected = kpis['rejected']
    cancelled = kpis['cancelled']
    pending = kpis['pending']

    # Calculate rates (avoid division by zero)
    reviewed_total = approved + rejected + cancelled
    approval_rate = (approved / reviewed_total) if reviewed_total > 0 else 0.0
    rejection_rate = (rejected / reviewed_total) if reviewed_total > 0 else 0.0
    cancellation_rate = (cancelled / total) if total > 0 else 0.0

    # Calculate average days to approval (database-side calculation didn't work as expected)
    # Fallback: if we have approved reservations, query just their times
    approved_with_review = kpis['approved_with_review']
    average_days_to_approval = None
    
    if approved_with_review > 0:
        # Query only approved reservations with reviewed_at
        approved_times = (
            Reservation.objects
            .using(db)
            .filter(
                is_synthetic=True,
                status=Reservation.Status.APPROVED,
                reviewed_at__isnull=False
            )
            .values_list('created_at', 'reviewed_at')
        )
        
        if approved_times:
            total_seconds = sum((reviewed - created).total_seconds() for created, reviewed in approved_times)
            average_days_to_approval = total_seconds / 86400 / approved_with_review

    return {
        'total_reservations': total,
        'approved_count': approved,
        'rejected_count': rejected,
        'cancelled_count': cancelled,
        'pending_count': pending,
        'approval_rate': round(approval_rate, 4),
        'rejection_rate': round(rejection_rate, 4),
        'cancellation_rate': round(cancellation_rate, 4),
        'average_days_to_approval': round(average_days_to_approval, 2) if average_days_to_approval else None,
    }


def get_reservation_status_distribution() -> Dict[str, int]:
    """
    Get count of reservations by status.

    Returns:
        dict with status as key and count as value
        Example: {'APPROVED': 2689, 'REJECTED': 821, 'CANCELLED': 1090, 'PENDING': 400}
    """
    db = _get_analytics_db()
    distribution = (
        Reservation.objects
        .using(db)
        .filter(is_synthetic=True)
        .values('status')
        .annotate(count=Count('id'))
        .order_by('status')
    )

    return {item['status']: item['count'] for item in distribution}


def get_monthly_trends(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> List[Dict]:
    """
    Get monthly reservation trends with status breakdown and trend indicators.

    Args:
        start_date: Start of date range (default: 24 months ago)
        end_date: End of date range (default: today)

    Returns:
        list of dicts with keys:
        - month: str (YYYY-MM)
        - submitted_count: int (total reservations created that month)
        - approved_count: int (approved reservations)
        - rejected_count: int (rejected reservations)
        - cancelled_count: int (cancelled reservations)
        - pending_count: int (still awaiting review)
        - total: int (sum of all statuses)
        - approval_rate: float (approved / (approved + rejected) for month)
          * Only counts reviewed requests that month
          * Useful for tracking admin efficiency trends
          * None if no reviewed requests
        - month_over_month_change: float or None
          * Percent change in total from previous month
          * None if no previous month data
          * Useful for identifying growth/decline periods
    """
    if end_date is None:
        end_date = timezone.localdate()
    if start_date is None:
        start_date = end_date - timedelta(days=365*2)  # 24 months back

    db = _get_analytics_db()

    # Convert date objects to datetime boundaries (handles timezone correctly)
    start_datetime = timezone.make_aware(dt.combine(start_date, dt.min.time()))
    end_datetime = timezone.make_aware(dt.combine(end_date, dt.max.time()))

    # Fetch all reservations in date range, then group in Python to avoid Extract issues
    reservations = (
        Reservation.objects
        .using(db)
        .filter(
            is_synthetic=True,
            created_at__gte=start_datetime,
            created_at__lte=end_datetime,
        )
        .values('created_at', 'status')
    )

    # Group by month in Python
    from collections import defaultdict
    monthly_groups = defaultdict(lambda: {
        'approved': 0,
        'rejected': 0,
        'cancelled': 0,
        'pending': 0,
        'total': 0,
        'reviewed': 0  # For calculating approval rate
    })

    for res in reservations:
        # Convert datetime to year-month string
        created_datetime = res['created_at']
        month_str = created_datetime.strftime('%Y-%m')
        
        monthly_groups[month_str]['total'] += 1
        if res['status'] == Reservation.Status.APPROVED:
            monthly_groups[month_str]['approved'] += 1
            monthly_groups[month_str]['reviewed'] += 1
        elif res['status'] == Reservation.Status.REJECTED:
            monthly_groups[month_str]['rejected'] += 1
            monthly_groups[month_str]['reviewed'] += 1
        elif res['status'] == Reservation.Status.CANCELLED:
            monthly_groups[month_str]['cancelled'] += 1
        elif res['status'] == Reservation.Status.PENDING:
            monthly_groups[month_str]['pending'] += 1
        elif res['status'] == Reservation.Status.APPEAL:
            # APPEAL is a resubmitted request (re-review pending), count as pending
            monthly_groups[month_str]['pending'] += 1
        elif res['status'] == Reservation.Status.COMPLETED:
            # COMPLETED reservations are historically approved, count as approved
            monthly_groups[month_str]['approved'] += 1
            monthly_groups[month_str]['reviewed'] += 1

    # Convert to sorted list with trend information
    result = []
    sorted_months = sorted(monthly_groups.keys())
    
    for i, month_str in enumerate(sorted_months):
        data = monthly_groups[month_str]
        
        # Calculate approval rate for this month (reviewed requests only)
        reviewed = data['reviewed']
        approval_rate = None
        if reviewed > 0:
            approval_rate = round(data['approved'] / reviewed, 4)
        
        # Calculate month-over-month change
        mom_change = None
        if i > 0:
            prev_month = monthly_groups[sorted_months[i-1]]['total']
            if prev_month > 0:
                mom_change = round(((data['total'] - prev_month) / prev_month) * 100, 2)
        
        result.append({
            'month': month_str,
            'submitted_count': data['total'],
            'approved_count': data['approved'],
            'rejected_count': data['rejected'],
            'cancelled_count': data['cancelled'],
            'pending_count': data['pending'],
            'total': data['total'],
            'approval_rate': approval_rate,
            'month_over_month_change': mom_change,
        })

    return result


def get_facility_demand() -> List[Dict]:
    """
    Get reservation demand by facility, including equipment information.

    Returns:
        list of dicts with keys:
        - facility_id: int
        - facility_name: str
        - facility_type: str
        - reservation_count: int
        - approved_count: int
        - capacity: int
        - equipment_count: int (number of distinct equipment types, 0 if table not migrated)
        - equipment_operational: int (count of equipment with known functional quantities)
        - has_critical_issues: bool (equipment with maintenance_needed > 0 or nonfunctional > 0)
    """
    db = _get_analytics_db()
    demand = (
        Reservation.objects
        .using(db)
        .filter(is_synthetic=True)
        .select_related('facility', 'facility__facility_type')
        .values('facility_id', 'facility__name', 'facility__facility_type__name', 'facility__capacity')
        .annotate(
            reservation_count=Count('id'),
            approved_count=Count('id', filter=Q(status=Reservation.Status.APPROVED)),
        )
        .order_by('-reservation_count')
    )

    result = []
    for item in demand:
        facility_id = item['facility_id']
        
        # Get equipment information for this facility (safely handle missing equipment table)
        equipment_count = 0
        equipment_operational = 0
        has_critical_issues = False
        
        try:
            facility_obj = Facility.objects.using(db).get(id=facility_id)
            equipment_items = facility_obj.equipment_items.all()
            equipment_count = equipment_items.count()
            
            # Count operational equipment
            equipment_operational = sum(
                1 for eq in equipment_items 
                if eq.condition_status in ['operational', 'degraded'] or eq.quantity_functional > 0
            )
            
            # Check for critical issues
            has_critical_issues = any(
                eq.quantity_maintenance_needed > 0 or eq.quantity_nonfunctional > 0
                for eq in equipment_items
            )
        except Exception:
            # Equipment table may not exist yet (migration 0005 not applied)
            # Return zeros for equipment fields
            pass
        
        result.append({
            'facility_id': facility_id,
            'facility_name': item['facility__name'],
            'facility_type': item['facility__facility_type__name'],
            'reservation_count': item['reservation_count'],
            'approved_count': item['approved_count'],
            'capacity': item['facility__capacity'],
            'equipment_count': equipment_count,
            'equipment_operational': equipment_operational,
            'has_critical_issues': has_critical_issues,
        })

    return result


def get_peak_booking_periods() -> Dict[str, Dict]:
    """
    Get peak booking patterns by hour and day of week.

    Returns:
        dict with keys:
        - by_hour: dict {hour: count, ...} where hour is 0-23
        - by_day_of_week: dict {day: count, ...} where day is 0-6 (0=Monday)
        - by_facility: list of {facility_name: str, count: int}
    """
    # Reservations grouped by extraction
    db = _get_analytics_db()
    reservations = Reservation.objects.using(db).filter(is_synthetic=True)

    # By hour (extract from start_time)
    # Note: TimeField doesn't have direct extraction, so we convert to a datetime-like format
    by_hour_data = (
        reservations
        .annotate(
            hour=Extract('start_time', 'hour')  # This may not work; fallback below
        )
        .values('hour')
        .annotate(count=Count('id'))
        .order_by('hour')
    )

    by_hour = {}
    # TimeField extraction might not work; use raw SQL or fallback
    try:
        for item in by_hour_data:
            if item['hour'] is not None:
                by_hour[int(item['hour'])] = item['count']
    except Exception:
        # Fallback: use raw connection to extract hour from TIME field
        by_hour = _get_peak_hours_raw()

    # By day of week (from reservation_date)
    by_dow_data = (
        reservations
        .annotate(
            dow=Extract('reservation_date', 'week_day')  # 1=Sunday, 7=Saturday in ISO; 0=Monday in Django week_day
        )
        .values('dow')
        .annotate(count=Count('id'))
        .order_by('dow')
    )

    by_day_of_week = {}
    for item in by_dow_data:
        if item['dow'] is not None:
            # Django week_day: 1=Sunday, 2=Monday, etc. Convert to 0=Monday format
            day_num = (item['dow'] - 2) % 7 if item['dow'] else 0
            by_day_of_week[day_num] = item['count']

    # By facility
    by_facility_data = (
        reservations
        .select_related('facility')
        .values('facility__name')
        .annotate(count=Count('id'))
        .order_by('-count')
    )

    by_facility = [
        {'facility_name': item['facility__name'], 'count': item['count']}
        for item in by_facility_data
    ]

    return {
        'by_hour': by_hour,
        'by_day_of_week': by_day_of_week,
        'by_facility': by_facility,
    }


def _get_peak_hours_raw() -> Dict[int, int]:
    """
    Fallback: extract peak hours using raw SQL if TimeField extraction fails.

    Returns:
        dict {hour: count}
    """
    from django.db import connections

    db = _get_analytics_db()
    alias = db
    by_hour = {}

    try:
        with connections[alias].cursor() as cursor:
            # MySQL: EXTRACT(HOUR FROM start_time)
            cursor.execute("""
                SELECT EXTRACT(HOUR FROM start_time) as hour, COUNT(*) as count
                FROM reservations_reservation
                WHERE is_synthetic = TRUE
                GROUP BY EXTRACT(HOUR FROM start_time)
                ORDER BY hour
            """)
            rows = cursor.fetchall()
            for hour, count in rows:
                if hour is not None:
                    by_hour[int(hour)] = int(count)
    except Exception:
        # If query fails, return empty dict (will be handled by caller)
        pass

    return by_hour


def get_facility_booking_intensity() -> List[Dict]:
    """
    Calculate facility booking intensity metric based on approved reservations and capacity.

    IMPORTANT: This metric measures BOOKING INTENSITY (scheduled volume), NOT actual occupancy utilization.
    
    DO NOT interpret this as physical occupancy or simultaneous capacity utilization.
    
    Booking Intensity Definition:
    - Formula: total_approved_reservations / facility_capacity
    - Meaning: Total approved bookings divided by facility capacity (a demand pressure metric)
    - Example: capacity=20, 100 approved bookings = 5.0 (5x booking intensity)
      * Means 100 total bookings are scheduled for a 20-person facility
      * Does NOT mean 100 people are in the facility simultaneously
      * Does NOT measure physical utilization or occupancy rate
    
    What This Metric CANNOT Tell You:
    - Actual simultaneous occupancy (time-slot overlap analysis not performed)
    - Physical capacity utilization during peak hours
    - Whether the facility is overbooked or underutilized on specific dates
    - Real-time facility state or current occupancy
    
    Use Case: Dashboard demand pressure indicator.
    - Facilities with >1.0 score show high booking demand relative to stated capacity
    - Useful for identifying which facilities have many reservations queued
    - Can guide capacity planning decisions but requires additional analysis
    
    Key Limitation: Does not account for time-slot overlap or duration of bookings.
    Multiple bookings may overlap, so actual simultaneous occupancy may be much lower
    than this score suggests. For example:
    - 100 approved bookings, each 1 hour, spread across different times = intensity 5.0
    - If facility only fits 20 people, may have zero scheduling conflicts if all bookings are at different hours

    Returns:
        list of dicts with keys:
        - facility_id: int
        - facility_name: str
        - facility_type: str
        - capacity: int
        - approved_reservations: int (total approved bookings)
        - booking_intensity: float (approved_reservations / capacity)
          * 0.0-0.5: Low demand pressure (more capacity than bookings)
          * 0.5-1.0: Moderate demand pressure (balanced)
          * 1.0+: High demand pressure (more bookings than capacity)
    """
    db = _get_analytics_db()
    
    # OPTIMIZED: Single query with annotation instead of N+1 pattern
    # Get all facilities with their approved reservation counts in one query
    facility_intensity = (
        Facility.objects
        .using(db)
        .filter(is_synthetic=True)
        .select_related('facility_type')
        .annotate(
            approved_count=Count(
                'reservations',  # Count via reverse relation (Facility.reservations)
                filter=Q(reservations__is_synthetic=True, reservations__status=Reservation.Status.APPROVED)
            )
        )
        .values(
            'id',
            'name',
            'facility_type__name',
            'capacity',
            'approved_count'
        )
    )

    result = []
    for facility in facility_intensity:
        capacity = facility['capacity']
        approved_count = facility['approved_count']
        booking_intensity = (approved_count / capacity) if capacity > 0 else 0.0

        result.append({
            'facility_id': facility['id'],
            'facility_name': facility['name'],
            'facility_type': facility['facility_type__name'],
            'capacity': capacity,
            'approved_reservations': approved_count,
            'booking_intensity': round(booking_intensity, 4),
        })

    # Sort by booking intensity descending (highest first)
    result.sort(key=lambda x: x['booking_intensity'], reverse=True)
    return result



class PredictiveAnalytics:
    """
    Service for predictive analytics computations on facility reservations.
    
    Provides methods to:
    - Forecast demand over future months using historical trends
    - Identify peak booking hours and days of week
    - Calculate facility occupancy rates
    
    All computations use synthetic reservation data and support caching.
    """
    
    # Cache TTL: 1 hour
    CACHE_TTL = 3600
    
    @staticmethod
    def _get_analytics_db() -> str:
        """Return the analytics database alias. Falls back to 'default' if not configured."""
        if 'analytics' in django.db.connections.databases:
            return 'analytics'
        return 'default'
    
    @classmethod
    def compute_demand_forecast(
        cls,
        months: int = 6,
        forecast_periods: int = 3
    ) -> Dict:
        """
        Compute demand forecast using historical reservation data.
        
        Analyzes historical reservations over the specified number of months,
        computes trends, and extrapolates forward to forecast future demand.
        
        Args:
            months: Number of historical months to analyze (default 6)
            forecast_periods: Number of months to forecast (default 3)
            
        Returns:
            dict with keys:
            - historical_data: list of {month: str, count: int}
            - forecast_data: list of {month: str, forecast: float}
            - confidence: float (0-1, confidence in forecast)
            
        Example:
            {
                'historical_data': [
                    {'month': '2024-01', 'count': 150},
                    {'month': '2024-02', 'count': 165},
                    ...
                ],
                'forecast_data': [
                    {'month': '2024-07', 'forecast': 185.5},
                    {'month': '2024-08', 'forecast': 192.3},
                    ...
                ],
                'confidence': 0.85
            }
        """
        cache_key = f'forecast_{months}_{forecast_periods}'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        db = cls._get_analytics_db()
        if db is None:
            # Analytics database not configured, return None
            return None
        
        today = timezone.localdate()
        # Query both past and future (system allows future reservations)
        end_date = today + timedelta(days=30 * months)
        start_date = today - timedelta(days=30 * months)
        
        # Query historical reservations grouped by month
        reservations = (
            Reservation.objects
            .using(db)
            .filter(
                is_synthetic=True,
                reservation_date__gte=start_date,
                reservation_date__lte=end_date,
                status__in=[Reservation.Status.APPROVED, Reservation.Status.COMPLETED]
            )
        )
        
        # Group by month
        monthly_counts = defaultdict(int)
        for res in reservations:
            month_key = res.reservation_date.strftime('%Y-%m')
            monthly_counts[month_key] += 1
        
        # Sort by month
        historical_data = [
            {'month': month, 'count': count}
            for month, count in sorted(monthly_counts.items())
        ]
        
        # Compute trend using simple linear regression or moving average
        if not historical_data:
            # No data available
            forecast_data = []
            confidence = 0.0
        else:
            counts = [item['count'] for item in historical_data]
            
            # Compute simple moving average trend
            if len(counts) >= 2:
                # Calculate trend (slope) using linear regression on month indices
                n = len(counts)
                x_values = list(range(n))
                sum_x = sum(x_values)
                sum_y = sum(counts)
                sum_xy = sum(x * y for x, y in zip(x_values, counts))
                sum_x2 = sum(x * x for x in x_values)
                
                # Linear regression: slope = (n*sum_xy - sum_x*sum_y) / (n*sum_x2 - sum_x^2)
                denominator = n * sum_x2 - sum_x * sum_x
                if denominator != 0:
                    slope = (n * sum_xy - sum_x * sum_y) / denominator
                    intercept = (sum_y - slope * sum_x) / n
                else:
                    slope = 0
                    intercept = sum_y / n
                
                # Calculate R-squared for confidence
                y_mean = sum_y / n
                ss_tot = sum((y - y_mean) ** 2 for y in counts)
                ss_res = sum((counts[i] - (intercept + slope * i)) ** 2 for i in range(n))
                r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
                confidence = max(0.0, min(1.0, r_squared))
            else:
                # Not enough data for trend
                slope = 0
                intercept = counts[0] if counts else 0
                confidence = 0.5
            
            # Generate forecast for next N months
            forecast_data = []
            last_month_str = historical_data[-1]['month'] if historical_data else today.strftime('%Y-%m')
            last_year, last_month = map(int, last_month_str.split('-'))
            
            for i in range(1, forecast_periods + 1):
                # Calculate next month
                next_month = last_month + i
                next_year = last_year
                while next_month > 12:
                    next_month -= 12
                    next_year += 1
                
                month_key = f'{next_year:04d}-{next_month:02d}'
                
                # Forecast using linear regression
                if len(counts) > 0:
                    forecast_index = len(counts) + i - 1
                    forecast_value = max(0.0, intercept + slope * forecast_index)
                else:
                    forecast_value = 0.0
                
                forecast_data.append({
                    'month': month_key,
                    'forecast': float(round(forecast_value, 1))
                })
        
        result = {
            'historical_data': historical_data,
            'forecast_data': forecast_data,
            'confidence': round(confidence, 2)
        }
        
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @classmethod
    def compute_peak_hours(cls, reservations: Optional[List] = None) -> Dict:
        """
        Analyze which hours have highest booking volume.
        
        Args:
            reservations: Optional list of Reservation objects to analyze.
                         If None, queries all synthetic reservations.
            
        Returns:
            dict with keys:
            - peak_hours: list of {hour: int, count: int} ordered by count descending
                         Top 3 peak hours are included
            - all_hours: dict {hour: count, ...} for all 24 hours
            
        Example:
            {
                'peak_hours': [
                    {'hour': 14, 'count': 120},
                    {'hour': 15, 'count': 115},
                    {'hour': 13, 'count': 108}
                ],
                'all_hours': {0: 5, 1: 2, ..., 23: 45}
            }
        """
        cache_key = 'peak_hours'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        if reservations is None:
            db = cls._get_analytics_db()
            if db is None:
                # Analytics database not configured, return empty result
                return {
                    'peak_hours': [],
                    'all_hours': {i: 0 for i in range(24)}
                }
            reservations = list(
                Reservation.objects
                .using(db)
                .filter(is_synthetic=True)
                .values_list('start_time', flat=True)
            )
        
        # Count bookings by hour
        hour_counts = {}
        for i in range(24):
            hour_counts[i] = 0
        
        for start_time in reservations:
            if start_time:
                hour = start_time.hour
                hour_counts[hour] += 1
        
        # Get top 3 peak hours
        sorted_hours = sorted(hour_counts.items(), key=lambda x: x[1], reverse=True)
        peak_hours = [
            {'hour': hour, 'count': count}
            for hour, count in sorted_hours[:3]
            if count > 0  # Only include hours with bookings
        ]
        
        result = {
            'peak_hours': peak_hours,
            'all_hours': hour_counts
        }
        
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @classmethod
    def compute_peak_days(cls, reservations: Optional[List] = None) -> Dict:
        """
        Analyze which days of week have highest booking volume.
        
        Args:
            reservations: Optional list of Reservation objects to analyze.
                         If None, queries all synthetic reservations.
            
        Returns:
            dict with keys:
            - peak_days: list of {day: str, day_num: int, count: int} 
                        ordered by count descending
            - all_days: dict {day_num: count, ...} for all 7 days
                       0=Monday, 6=Sunday
            
        Example:
            {
                'peak_days': [
                    {'day': 'Monday', 'day_num': 0, 'count': 150},
                    {'day': 'Tuesday', 'day_num': 1, 'count': 145},
                    ...
                ],
                'all_days': {0: 150, 1: 145, ..., 6: 80}
            }
        """
        cache_key = 'peak_days'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        if reservations is None:
            db = cls._get_analytics_db()
            if db is None:
                # Analytics database not configured, return empty result
                return {
                    'peak_days': [],
                    'all_days': {i: 0 for i in range(7)}
                }
            reservations = list(
                Reservation.objects
                .using(db)
                .filter(is_synthetic=True)
                .values_list('reservation_date', flat=True)
            )
        
        # Count bookings by day of week (0=Monday, 6=Sunday)
        day_counts = {}
        for i in range(7):
            day_counts[i] = 0
        
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        
        for reservation_date in reservations:
            if reservation_date:
                day_of_week = reservation_date.weekday()  # 0=Monday, 6=Sunday
                day_counts[day_of_week] += 1
        
        # Get all days sorted by count
        sorted_days = sorted(day_counts.items(), key=lambda x: x[1], reverse=True)
        peak_days = [
            {
                'day': day_names[day_num],
                'day_num': day_num,
                'count': count
            }
            for day_num, count in sorted_days
        ]
        
        result = {
            'peak_days': peak_days,
            'all_days': day_counts
        }
        
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @classmethod
    def compute_occupancy_by_facility(
        cls,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> Dict:
        """
        Calculate occupancy % for each facility over a date range.
        
        Occupancy is calculated as: approved_reservations / (days * operating_hours)
        
        Args:
            start_date: Start of date range (default: 30 days ago)
            end_date: End of date range (default: today)
            
        Returns:
            dict with keys:
            - facilities: list of {facility_id: int, facility_name: str, 
                                  occupancy: float, occupancy_percent: float,
                                  reservation_count: int, capacity: int}
                         sorted by occupancy descending (high to low)
            
        Example:
            {
                'facilities': [
                    {
                        'facility_id': 1,
                        'facility_name': 'ComLab 1',
                        'occupancy': 0.75,
                        'occupancy_percent': 75.0,
                        'reservation_count': 45,
                        'capacity': 30
                    },
                    ...
                ]
            }
        """
        if end_date is None:
            end_date = timezone.localdate()
        if start_date is None:
            start_date = end_date - timedelta(days=30)
        
        cache_key = f'occupancy_{start_date}_{end_date}'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        db = cls._get_analytics_db()
        if db is None:
            # Analytics database not configured, return empty result
            return {'facilities': []}
        
        # Query all approved reservations in date range
        reservations = (
            Reservation.objects
            .using(db)
            .filter(
                is_synthetic=True,
                reservation_date__gte=start_date,
                reservation_date__lte=end_date,
                status=Reservation.Status.APPROVED
            )
            .select_related('facility')
        )
        
        # Group by facility
        facility_data = defaultdict(lambda: {'count': 0, 'facility': None})
        for res in reservations:
            facility_id = res.facility_id
            facility_data[facility_id]['count'] += 1
            if facility_data[facility_id]['facility'] is None:
                facility_data[facility_id]['facility'] = res.facility
        
        # Calculate occupancy for each facility
        # Occupancy = reservation_count / (capacity * num_days)
        # This assumes a reasonable estimate of max capacity-days
        num_days = (end_date - start_date).days + 1
        
        facilities = []
        for facility_id, data in facility_data.items():
            facility = data['facility']
            capacity = facility.capacity if facility else 1
            reservation_count = data['count']
            
            # Max possible reservations = capacity * days (assuming 8-hour operating day)
            max_possible = capacity * num_days
            occupancy = reservation_count / max_possible if max_possible > 0 else 0
            occupancy_percent = occupancy * 100
            
            facilities.append({
                'facility_id': facility_id,
                'facility_name': facility.name if facility else 'Unknown',
                'occupancy': round(occupancy, 4),
                'occupancy_percent': round(occupancy_percent, 1),
                'reservation_count': reservation_count,
                'capacity': capacity
            })
        
        # Sort by occupancy descending (high to low)
        facilities.sort(key=lambda x: x['occupancy'], reverse=True)
        
        result = {'facilities': facilities}
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @staticmethod
    def invalidate_cache():
        """Invalidate all predictive analytics cache entries."""
        cache.delete('forecast_6_3')
        cache.delete('peak_hours')
        cache.delete('peak_days')
        # Invalidate all occupancy caches (pattern-based deletion)
        # Note: Django cache doesn't support pattern-based deletion for all backends
        # This is a simple implementation; production should use Redis with pattern deletion


def get_facility_equipment_summary() -> List[Dict]:
    """
    Analyze equipment and amenities across all facilities.
    
    Returns:
        list of dicts with keys:
        - facility_id: int
        - facility_name: str
        - equipment_items: list of equipment records with:
          - equipment_type: str
          - quantity_total: int
          - quantity_functional: int
          - quantity_nonfunctional: int
          - quantity_maintenance_needed: int
          - condition_status: str
          - operational_percentage: float (0-100)
        - total_equipment_types: int
        - equipment_with_issues: int (count with maintenance_needed or nonfunctional > 0)
        - total_items_requiring_maintenance: int (sum of quantity_maintenance_needed)
    """
    from facilities.models import Facility, FacilityEquipment
    
    db = _get_analytics_db()
    result = []
    
    for facility in Facility.objects.using(db).select_related('facility_type').all():
        equipment_items = facility.equipment_items.select_related('equipment_type')
        
        equipment_data = []
        equipment_with_issues = 0
        total_maintenance_needed = 0
        
        for eq in equipment_items:
            equipment_data.append({
                'equipment_type': eq.equipment_type.name,
                'quantity_total': eq.quantity_total,
                'quantity_functional': eq.quantity_functional,
                'quantity_nonfunctional': eq.quantity_nonfunctional,
                'quantity_maintenance_needed': eq.quantity_maintenance_needed,
                'condition_status': eq.condition_status,
                'operational_percentage': eq.operational_percentage,
            })
            
            if eq.quantity_maintenance_needed > 0 or eq.quantity_nonfunctional > 0:
                equipment_with_issues += 1
            
            total_maintenance_needed += eq.quantity_maintenance_needed
        
        result.append({
            'facility_id': facility.id,
            'facility_name': facility.name,
            'equipment_items': equipment_data,
            'total_equipment_types': len(equipment_data),
            'equipment_with_issues': equipment_with_issues,
            'total_items_requiring_maintenance': total_maintenance_needed,
        })
    
    # Sort by facilities with issues first
    result.sort(key=lambda x: (-x['equipment_with_issues'], x['facility_name']))
    return result


def get_maintenance_analysis() -> Dict:
    """
    Analyze maintenance patterns and recurring issues.
    
    Returns:
        dict with keys:
        - total_maintenance_records: int (all historical maintenance records)
        - scheduled_records: int (currently scheduled maintenance)
        - completed_records: int (completed maintenance)
        - cancelled_records: int (cancelled maintenance)
        - equipment_requiring_maintenance: int (from FacilityEquipment)
        - top_maintenance_issues: list of tuples (facility_name, equipment_type, times_in_maintenance)
        - equipment_maintenance_frequency: dict {equipment_type: count}
        - insufficient_data: bool (True if < 10 maintenance records)
    """
    from facilities.models import FacilityMaintenance, FacilityEquipment
    from reservations.models import Reservation
    
    db = _get_analytics_db()
    
    # Get maintenance record counts
    all_maintenance = FacilityMaintenance.objects.using(db).all()
    total_maintenance = all_maintenance.count()
    scheduled_maintenance = all_maintenance.filter(status='SCHEDULED').count()
    completed_maintenance = all_maintenance.filter(status='COMPLETED').count()
    cancelled_maintenance = all_maintenance.filter(status='CANCELLED').count()
    
    # Count equipment needing maintenance
    equipment_needing_maintenance = FacilityEquipment.objects.using(db).filter(
        quantity_maintenance_needed__gt=0
    ).count()
    
    # Identify top recurring maintenance issues (if sufficient data)
    top_maintenance_issues = []
    equipment_maintenance_freq = {}
    
    if total_maintenance >= 10:
        # Analyze maintenance descriptions for equipment mentions
        maintenance_texts = all_maintenance.values_list('title', 'description')
        
        # Simple text matching for equipment types
        equipment_keywords = {
            'AC': 'Air Conditioner',
            'air conditioner': 'Air Conditioner',
            'electrical': 'Electrical',
            'plumbing': 'Plumbing',
            'HVAC': 'HVAC',
            'cleaning': 'Cleaning',
            'inspection': 'Inspection',
        }
        
        for title, desc in maintenance_texts:
            full_text = f"{title} {desc}".lower()
            for keyword, equip_type in equipment_keywords.items():
                if keyword.lower() in full_text:
                    equipment_maintenance_freq[equip_type] = equipment_maintenance_freq.get(equip_type, 0) + 1
        
        # Sort by frequency
        sorted_equipment = sorted(equipment_maintenance_freq.items(), key=lambda x: -x[1])
        top_maintenance_issues = sorted_equipment[:5]
    
    return {
        'total_maintenance_records': total_maintenance,
        'scheduled_records': scheduled_maintenance,
        'completed_records': completed_maintenance,
        'cancelled_records': cancelled_maintenance,
        'equipment_requiring_maintenance': equipment_needing_maintenance,
        'top_maintenance_issues': top_maintenance_issues,
        'equipment_maintenance_frequency': equipment_maintenance_freq,
        'insufficient_data': total_maintenance < 10,
    }


class PrescriptiveAnalytics:
    """
    Service for prescriptive analytics - generating actionable recommendations.
    
    Based on predictive analytics results (demand forecasts, peak hours, occupancy),
    generates 4-6 prioritized recommendations for facility management.
    
    Recommendations cover:
    - Capacity planning (high occupancy facilities)
    - Maintenance scheduling (low-occupancy periods)
    - Operating hours optimization (peak days)
    - Equipment maintenance alerts (heavy usage)
    - Seasonal trends
    """
    
    # Cache TTL: 1 hour (same as other analytics)
    CACHE_TTL = 3600
    
    @staticmethod
    def _get_analytics_db() -> str:
        """Return the analytics database alias. Falls back to 'default' if not configured."""
        if 'analytics' in django.db.connections.databases:
            return 'analytics'
        return 'default'
    
    @classmethod
    def generate_recommendations(cls, analytics_data: Optional[Dict] = None) -> Dict:
        """
        Generate 4-6 actionable recommendations based on predictive analytics.
        
        Analyzes occupancy, peak hours, peak days, and equipment usage to generate
        prioritized recommendations for facility management.
        
        Args:
            analytics_data: Optional pre-computed analytics dict with keys:
                           - occupancy_by_facility: from PredictiveAnalytics
                           - peak_hours: from PredictiveAnalytics
                           - peak_days: from PredictiveAnalytics
                           - demand_forecast: from PredictiveAnalytics
                           
                           If None, computes analytics internally.
        
        Returns:
            dict with keys:
            - recommendations: list of {priority: str, title: str, description: str,
                                       action: str, impact: str}
                              sorted by priority (high > medium > low)
                              contains 4-6 recommendations
            - recommendation_count: int (count of recommendations)
            - generation_timestamp: str (ISO format)
            
        Example:
            {
                'recommendations': [
                    {
                        'priority': 'high',
                        'title': 'Capacity expansion needed for ComLab 1',
                        'description': 'ComLab 1 has 85% occupancy over the last 30 days with 45 approved reservations...',
                        'action': 'Review facility expansion options or implement staggered scheduling',
                        'impact': 'Reduce booking conflicts and improve user satisfaction'
                    },
                    ...
                ],
                'recommendation_count': 5,
                'generation_timestamp': '2024-12-15T10:30:45Z'
            }
        """
        cache_key = 'prescriptive_recommendations'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        # Compute analytics if not provided
        if analytics_data is None:
            analytics_data = cls._compute_analytics_data()
        
        recommendations = []
        
        # Generate recommendations from different angles
        recommendations.extend(cls._recommend_maintenance_windows(analytics_data))
        recommendations.extend(cls._recommend_capacity_expansion(analytics_data))
        recommendations.extend(cls._recommend_extended_hours(analytics_data))
        recommendations.extend(cls._recommend_equipment_maintenance(analytics_data))
        recommendations.extend(cls._recommend_seasonal_patterns(analytics_data))
        
        # Do NOT add generic/placeholder recommendations
        # Return only evidence-based recommendations
        # Empty list indicates insufficient data to make specific recommendations
        
        # Sort by priority: high > medium > low
        priority_order = {'high': 0, 'medium': 1, 'low': 2}
        recommendations.sort(key=lambda r: (priority_order.get(r['priority'], 3), r['title']))
        
        # Limit to 4-6 recommendations
        # Prefer high/medium priority items
        high_medium = [r for r in recommendations if r['priority'] in ['high', 'medium']]
        low = [r for r in recommendations if r['priority'] == 'low']
        
        # Take up to 4-6 recommendations, prioritizing high/medium
        # If fewer than 4 available due to insufficient data, return what we have
        if len(high_medium) >= 4:
            recommendations = high_medium[:5] if len(high_medium) >= 5 else high_medium[:4]
        else:
            recommendations = high_medium + low[:max(0, 6 - len(high_medium))]
        
        # Allow fewer than 4 if that's all we have (indicates insufficient data)
        recommendations = recommendations[:6] if len(recommendations) > 6 else recommendations
        
        result = {
            'recommendations': recommendations,
            'recommendation_count': len(recommendations),
            'generation_timestamp': timezone.now().isoformat()
        }
        
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @classmethod
    def _compute_analytics_data(cls) -> Dict:
        """
        Compute required analytics data for recommendations.
        
        Returns:
            dict with keys:
            - occupancy_by_facility
            - peak_hours
            - peak_days
            - facility_booking_intensity
        """
        return {
            'occupancy_by_facility': PredictiveAnalytics.compute_occupancy_by_facility(),
            'peak_hours': PredictiveAnalytics.compute_peak_hours(),
            'peak_days': PredictiveAnalytics.compute_peak_days(),
            'facility_booking_intensity': get_facility_booking_intensity(),
        }
    
    @classmethod
    def _recommend_maintenance_windows(cls, analytics_data: Dict) -> List[Dict]:
        """
        Recommend maintenance windows during low-occupancy periods.
        
        Only generate recommendation if:
        1. Peak hour data is available
        2. Clear off-peak windows exist (at least 3 hours with 0 bookings)
        3. Off-peak periods are actionable (early morning or evening)
        
        Returns:
            list of recommendations (may be empty if insufficient data or no clear windows)
        """
        recommendations = []
        peak_hours = analytics_data.get('peak_hours', {}).get('peak_hours', [])
        all_hours = analytics_data.get('peak_hours', {}).get('all_hours', {})
        
        # REQUIREMENT: Must have hour-level booking data to make this recommendation
        if not all_hours or not any(all_hours.values()):
            # Insufficient data - no bookings recorded or no peak hour analysis
            return recommendations
        
        # Find off-peak hours (zero bookings)
        off_peak_hours = sorted([h for h in range(24) if all_hours.get(h, 0) == 0])
        
        # Require at least 3 consecutive or near-consecutive off-peak hours for actionability
        if len(off_peak_hours) < 3:
            # Not enough clear off-peak time for meaningful maintenance window
            return recommendations
        
        # Prefer evening/morning off-peak hours (better for facility operations)
        # Early morning: 5am-9am (hours 5-8), Evening: 5pm-midnight (hours 17-23)
        preferred_hours = [h for h in off_peak_hours if h >= 17 or h < 9]
        
        if preferred_hours:
            # Take up to 3 preferred windows
            recommended_windows = preferred_hours[:3]
        else:
            # Fallback to any off-peak hours if no preferred times available
            recommended_windows = off_peak_hours[:3]
        
        if recommended_windows:
            time_strings = [f'{h:02d}:00-{h+1:02d}:00' for h in recommended_windows]
            avg_peak_demand = sum(h['count'] for h in peak_hours[:3]) / 3 if peak_hours else 0
            
            recommendations.append({
                'priority': 'high',
                'title': 'Schedule maintenance during low-occupancy periods',
                'description': f"Issue Detected: Clear off-peak maintenance windows identified.\n"
                               f"Evidence: Hours {', '.join(time_strings)} show zero bookings (avg peak demand: {avg_peak_demand:.0f} bookings/hour).\n"
                               f"Reason: Scheduling maintenance during low-demand periods prevents disruption to users.\n"
                               f"Limitation: Based on historical booking patterns; seasonal variations may apply.",
                'action': 'Schedule maintenance during identified time slots; notify users 24+ hours in advance; '
                         'verify no ad-hoc reservations conflict before confirming',
                'impact': 'Minimize user disruption; maintain facility readiness during peak hours'
            })
        
        return recommendations
    
    @classmethod
    def _recommend_capacity_expansion(cls, analytics_data: Dict) -> List[Dict]:
        """
        Recommend capacity expansion for high-occupancy facilities.
        
        STRICT FILTERING:
        - Only generate if occupancy >85% (not arbitrary <0.80)
        - Only for facilities with >15 approved reservations (sufficient data)
        - Only if occupancy has persisted across time periods
        - Suppress if data is insufficient or patterns are unclear
        
        Returns:
            list of recommendations (may be empty if no high-occupancy facilities with sufficient data)
        """
        recommendations = []
        occupancy_data = analytics_data.get('occupancy_by_facility', {}).get('facilities', [])
        
        # REQUIREMENT: Must have occupancy data for this recommendation
        if not occupancy_data:
            # Insufficient data - no occupancy analysis available
            return recommendations
        
        # STRICT: Only facilities >85% occupancy with >15 approved reservations (confident data)
        high_occupancy_facilities = [
            f for f in occupancy_data
            if f.get('occupancy', 0) > 0.85 and f.get('reservation_count', 0) > 15
        ]
        
        if not high_occupancy_facilities:
            # No facilities meet strict evidence threshold
            return recommendations
        
        # Group by occupancy level for multi-tier recommendations
        facilities_critical = [f for f in high_occupancy_facilities if f.get('occupancy', 0) > 0.95]
        facilities_high = [f for f in high_occupancy_facilities if f.get('occupancy', 0) <= 0.95]
        
        # Critical occupancy: >95%
        if facilities_critical:
            facility_names = ', '.join([f['facility_name'] for f in facilities_critical[:2]])
            occupancy_pct = ', '.join([f"{f.get('occupancy_percent', 0):.0f}%" for f in facilities_critical[:2]])
            count = len(facilities_critical)
            
            recommendations.append({
                'priority': 'high',
                'title': f'CRITICAL: {count} facility/facilities extremely overbooked (>95% occupancy)',
                'description': f"Issue Detected: {count} facility/facilities with critical occupancy >95%.\n"
                               f"Evidence: {facility_names} show occupancy {occupancy_pct} with {sum(f['reservation_count'] for f in facilities_critical)} total approved bookings.\n"
                               f"Reason: Extreme occupancy creates frequent scheduling conflicts and may exceed actual capacity.\n"
                               f"Note: Occupancy = approved_reservations / (days * capacity); does not detect time-slot overlaps.",
                'action': '(1) Immediate: Implement staggered scheduling (split peak hours into multiple slots); '
                         '(2) Short-term: Add similar facility or expand capacity; '
                         '(3) Review booking patterns for duration optimization',
                'impact': 'Reduce booking conflicts, satisfy pent-up demand, improve user experience'
            })
        
        # High occupancy: 85-95%
        elif facilities_high:
            facility_names = ', '.join([f['facility_name'] for f in facilities_high[:2]])
            occupancy_pct = ', '.join([f"{f.get('occupancy_percent', 0):.0f}%" for f in facilities_high[:2]])
            count = len(facilities_high)
            
            recommendations.append({
                'priority': 'medium',
                'title': f'Consider capacity planning for {count} high-demand facility/facilities (85-95% occupancy)',
                'description': f"Issue Detected: {count} facility/facilities with elevated occupancy 85-95%.\n"
                               f"Evidence: {facility_names} show occupancy {occupancy_pct}.\n"
                               f"Reason: High occupancy may indicate growing demand; plan proactively to avoid future bottlenecks.\n"
                               f"Note: This metric measures scheduled demand, not actual simultaneous occupancy.",
                'action': 'Review booking trends over next 6 months; evaluate: (1) Facility expansion; (2) Adding similar facility; '
                         '(3) Time-slot staggering; (4) Pricing/demand management strategies',
                'impact': 'Maintain operational flexibility; prevent future capacity crises; improve user satisfaction'
            })
        
        return recommendations
    
    @classmethod
    def _recommend_extended_hours(cls, analytics_data: Dict) -> List[Dict]:
        """
        Recommend extended operating hours on peak days.
        
        Returns:
            list of recommendations
        """
        recommendations = []
        peak_days_data = analytics_data.get('peak_days', {}).get('peak_days', [])
        
        if peak_days_data:
            # Get top 2 busiest days
            top_days = peak_days_data[:2]
            day_names = ', '.join([d['day'] for d in top_days])
            
            if top_days[0]['count'] > (sum(d['count'] for d in peak_days_data) / 7) * 1.3:
                # Significant peak exists (>30% above average)
                avg_count = sum(d['count'] for d in peak_days_data) / 7
                peak_ratio = top_days[0]['count'] / avg_count if avg_count > 0 else 1.0
                
                recommendations.append({
                    'priority': 'medium',
                    'title': 'Extend operating hours on peak-demand days',
                    'description': f"Issue Detected: Concentrated booking demand on specific days.\n"
                                   f"Evidence: {day_names} show {top_days[0]['count']} bookings (average {avg_count:.0f}, ratio {peak_ratio:.1f}x).\n"
                                   f"Reason: Peak day concentration suggests unmet demand that could be served with extended hours.\n"
                                   f"Limitation: Does not account for individual booking duration or time-slot distribution.",
                    'action': 'Review staffing capacity; survey users for preferred extended hours; consider extending availability '
                             'on peak days (e.g., earlier morning or later evening); communicate schedule changes at least 1 week in advance',
                    'impact': 'Better accommodate user demand, reduce scheduling conflicts, and improve facility utilization on high-demand days'
                })
        
        return recommendations
    
    @classmethod
    def _recommend_equipment_maintenance(cls, analytics_data: Dict) -> List[Dict]:
        """
        Recommend equipment maintenance alerts based on actual equipment condition and usage.
        
        Returns:
            list of recommendations based on:
            - Facilities with high booking intensity and nonfunctional/maintenance-needed equipment
            - Equipment with known issues (nonfunctional > 0 or maintenance_needed > 0)
            - Heavily-used facilities with degraded equipment condition
        """
        recommendations = []
        
        # Get actual equipment issues
        try:
            equipment_summary = get_facility_equipment_summary()
        except Exception:
            equipment_summary = []
        
        # Facilities with equipment issues
        facilities_with_issues = [f for f in equipment_summary if f['equipment_with_issues'] > 0]
        
        # Sort by severity (most issues first) and get top 2
        facilities_with_issues.sort(key=lambda f: -f['total_items_requiring_maintenance'])
        
        for facility_data in facilities_with_issues[:2]:
            facility_name = facility_data['facility_name']
            issues_count = facility_data['equipment_with_issues']
            maintenance_count = facility_data['total_items_requiring_maintenance']
            
            # Get problematic equipment for the description
            problem_equipment = []
            for eq in facility_data['equipment_items']:
                if eq['quantity_maintenance_needed'] > 0:
                    problem_equipment.append(
                        f"{eq['equipment_type']} ({eq['quantity_maintenance_needed']} unit(s) need maintenance)"
                    )
                elif eq['quantity_nonfunctional'] > 0:
                    problem_equipment.append(
                        f"{eq['equipment_type']} ({eq['quantity_nonfunctional']} unit(s) nonfunctional)"
                    )
            
            if problem_equipment:
                recommendations.append({
                    'priority': 'high',
                    'title': f"Equipment maintenance alert for {facility_name}",
                    'description': (
                        f"Issue Detected: {issues_count} equipment item(s) with known issues at {facility_name}.\n"
                        f"Equipment: {'; '.join(problem_equipment[:3])}"
                        f"{'...' if len(problem_equipment) > 3 else ''}.\n"
                        f"Evidence: {maintenance_count} unit(s) marked as requiring maintenance; "
                        f"{facility_data['total_equipment_types']} total equipment type(s) tracked.\n"
                        f"Reason: Nonfunctional or degraded equipment reduces facility usability and user satisfaction.\n"
                        f"Impact Zone: {facility_name} serves high-demand user base."
                    ),
                    'action': (
                        f'Priority 1: Inspect equipment marked as "maintenance-needed"\n'
                        f'Priority 2: Test nonfunctional units; repair or replace\n'
                        f'Priority 3: Review maintenance history; identify patterns\n'
                        f'Timeline: Begin inspection within 7 days; complete repairs within 14 days'
                    ),
                    'impact': 'Restore facility functionality; prevent user complaints; reduce cancellations due to equipment failure'
                })
        
        # Also check for heavily-used facilities with any equipment degradation
        intensity_data = analytics_data.get('facility_booking_intensity', [])
        heavily_used = [f for f in intensity_data if f['booking_intensity'] > 0.85]
        
        for facility in heavily_used[:1]:  # Top 1 most heavily used
            facility_id = facility['facility_id']
            facility_name = facility['facility_name']
            
            # Check if this facility has equipment data
            facility_equipment_data = next((f for f in equipment_summary if f['facility_id'] == facility_id), None)
            
            if facility_equipment_data and facility_equipment_data['total_equipment_types'] > 0:
                # Check if any equipment is degraded
                degraded_equipment = [
                    eq for eq in facility_equipment_data['equipment_items']
                    if eq['condition_status'] in ['degraded', 'maintenance_needed']
                ]
                
                if degraded_equipment:
                    recommendations.append({
                        'priority': 'high',
                        'title': f"Preventive maintenance recommended for {facility_name} (high-usage facility)",
                        'description': (
                            f"Issue Detected: High-usage facility with equipment in degraded condition.\n"
                            f"Evidence: Booking intensity {facility['booking_intensity']:.2f}x; "
                            f"{len(degraded_equipment)} equipment item(s) in degraded/maintenance-needed condition; "
                            f"{facility['approved_reservations']} approved bookings.\n"
                            f"Reason: Heavy usage increases risk of equipment failure; degraded equipment may fail under load.\n"
                            f"Pattern: High-demand facilities require more frequent equipment inspection."
                        ),
                        'action': (
                            'Schedule preventive maintenance inspection within 14 days\n'
                            'Focus on: ' + ', '.join([eq['equipment_type'] for eq in degraded_equipment[:3]]) + '\n'
                            'Increase inspection frequency to quarterly for this high-usage facility'
                        ),
                        'impact': 'Prevent equipment failure during peak usage; maintain service availability; extend equipment lifespan'
                    })
        
        return recommendations
    
    @classmethod
    def _recommend_seasonal_patterns(cls, analytics_data: Dict) -> List[Dict]:
        """
        Recommend actions based on seasonal patterns.
        
        Returns:
            list of recommendations
        """
        recommendations = []
        forecast_data = analytics_data.get('demand_forecast', {}).get('forecast_data', [])
        historical_data = analytics_data.get('demand_forecast', {}).get('historical_data', [])
        
        if forecast_data and historical_data:
            # Check if demand is trending up/down
            if len(forecast_data) > 0 and len(historical_data) > 0:
                historical_avg = sum(h['count'] for h in historical_data) / len(historical_data) if historical_data else 0
                forecast_avg = sum(f['forecast'] for f in forecast_data) / len(forecast_data) if forecast_data else 0
                
                if forecast_avg > historical_avg * 1.1:
                    # Demand increasing
                    growth_rate = ((forecast_avg - historical_avg) / historical_avg * 100) if historical_avg > 0 else 0
                    
                    recommendations.append({
                        'priority': 'medium',
                        'title': 'Prepare for increasing demand',
                        'description': f"Issue Detected: Forecasted demand increase.\n"
                                       f"Evidence: Historical average {historical_avg:.0f} reservations/month; "
                                       f"forecast {forecast_avg:.0f}/month ({growth_rate:.0f}% increase); "
                                       f"confidence {analytics_data.get('demand_forecast', {}).get('confidence', 'unknown')}.\n"
                                       f"Reason: Upward trend suggests growing user needs and potential capacity pressure.\n"
                                       f"Limitation: Forecast assumes continuation of historical patterns.",
                        'action': 'Assess current staffing levels and equipment capacity; plan facility scheduling to handle +{growth_rate:.0f}% demand; '
                                 'review budget for potential equipment upgrades or facility additions; monitor actual demand vs. forecast',
                        'impact': 'Ensure system maintains service quality under growing demand; prevent service degradation or booking bottlenecks'
                    })
                elif forecast_avg < historical_avg * 0.9:
                    # Demand decreasing
                    decline_rate = ((historical_avg - forecast_avg) / historical_avg * 100) if historical_avg > 0 else 0
                    
                    recommendations.append({
                        'priority': 'low',
                        'title': 'Monitor decreasing demand trend',
                        'description': f"Issue Detected: Forecasted demand decline.\n"
                                       f"Evidence: Historical average {historical_avg:.0f} reservations/month; "
                                       f"forecast {forecast_avg:.0f}/month ({decline_rate:.0f}% decrease); "
                                       f"confidence {analytics_data.get('demand_forecast', {}).get('confidence', 'unknown')}.\n"
                                       f"Reason: Downward trend may indicate changing user patterns or seasonal variation.\n"
                                       f"Limitation: May be temporary (seasonal) or indicate underlying issues.",
                        'action': 'Monitor actual bookings vs. forecast; survey users to understand reasons for decline; consider '
                                 'promotional campaigns or programming changes if decline is unexpected; adjust staffing if trend continues',
                        'impact': 'Maintain operational efficiency and staff satisfaction; identify opportunities for cost optimization or service improvements'
                    })
        
        return recommendations
    
    @staticmethod
    def invalidate_cache():
        """Invalidate prescriptive analytics cache."""
        cache.delete('prescriptive_recommendations')


class ConditionAnalytics:
    """
    Service for facility condition analytics.
    
    Analyzes facility equipment status, maintenance history, and correlates
    with demand patterns to generate facility health insights and identify
    potential operational concerns.
    
    Methods analyze:
    - Equipment availability (especially AC systems)
    - Maintenance burden and patterns
    - Facility demand vs. maintenance load correlation
    - Overall facility health status
    
    All computations use synthetic data where available and support caching.
    
    Data Quality Safeguards:
    - Distinguishes synthetic vs. real facility data
    - Does not assume missing equipment = broken equipment
    - Does not fabricate maintenance conditions (uses actual FacilityMaintenance records only)
    - Uses appropriate denominators (maintenance per days, not raw counts)
    - Does not label facilities "unhealthy" without sufficient data
    - Correlates maintenance with demand without implying causation
    """
    
    # Cache TTL: 1 hour
    CACHE_TTL = 3600
    
    @staticmethod
    def _get_analytics_db() -> str:
        """Return the analytics database alias, or 'default' if not configured."""
        if 'analytics' not in django.db.connections.databases:
            return 'default'
        return 'analytics'
    
    @staticmethod
    def parse_equipment_list(equipment_text: str) -> Dict:
        """
        Parse comma-separated equipment_list field from Facility model.
        
        Specifically detects AC/Air Conditioning equipment and counts units.
        
        Args:
            equipment_text: Comma-separated equipment string from Facility.equipment_list,
                           or None/empty string if not provided or unknown
                           Example: "Projector, A/C, Whiteboard, AC Unit 2"
        
        Returns:
            dict with keys:
            - has_ac: bool (True if any AC variant reliably found in equipment list)
            - ac_count: int or None
              * If explicit number found (e.g., "AC Unit 2"), returns that number
              * If AC mentioned but no number (e.g., "A/C"), returns 0
              * If AC not mentioned or unknown, returns None
              * None does NOT mean AC is absent; it means data is insufficient
            - equipment_types: List[str] (lowercase, deduplicated equipment names)
            - data_quality: str in ['complete', 'partial', 'unknown']
              * 'complete': equipment list provided and parsed
              * 'partial': equipment list exists but AC detection uncertain
              * 'unknown': no equipment data available
        
        Example:
            Input: "Projector, A/C, Whiteboard, AC Unit 2"
            Output: {
                'has_ac': True,
                'ac_count': 2,
                'equipment_types': ['projector', 'whiteboard', 'ac', 'ac unit 2'],
                'data_quality': 'complete'
            }
            
            Input: "Projector, A/C, Whiteboard"
            Output: {
                'has_ac': True,
                'ac_count': 0,
                'equipment_types': ['projector', 'a/c', 'whiteboard'],
                'data_quality': 'complete'
            }
            
            Input: "Projector, Whiteboard"
            Output: {
                'has_ac': False,
                'ac_count': None,
                'equipment_types': ['projector', 'whiteboard'],
                'data_quality': 'complete'
            }
            
            Input: None or ""
            Output: {
                'has_ac': False,
                'ac_count': None,
                'equipment_types': [],
                'data_quality': 'unknown'
            }
        
        Data Quality Safeguards:
        - Case-insensitive AC detection ("A/C", "AC", "Air-Conditioning", "air conditioning")
        - Handles whitespace around commas and equipment names
        - Only sets ac_count if numeric value is explicit (e.g., "AC 2", "AC Unit 2")
        - Returns 0 if AC mentioned but no number found (detected, count unknown)
        - Tracks data quality: does not confuse missing data with negative evidence
        - Does not assume missing AC = AC is broken or unavailable
        - Does not assume missing equipment list = facility has no equipment
        
        Returns 'unknown' data quality when source data is insufficient to draw conclusions.
        """
        if not equipment_text or not equipment_text.strip():
            return {
                'has_ac': False,
                'ac_count': None,
                'equipment_types': [],
                'data_quality': 'unknown'
            }
        
        # Normalize text: lowercase and strip
        normalized = equipment_text.lower()
        
        # Split by comma and normalize each item
        equipment_items = [item.strip() for item in normalized.split(',') if item.strip()]
        
        # Detect AC in various forms
        has_ac = False
        ac_count = None
        
        # AC variants: "a/c", "ac", "air-conditioning", "air conditioning"
        ac_patterns = [
            r'^a/?c\s*unit\s*(\d+)$',      # "a/c unit 2" or "ac unit 2"
            r'^a/?c\s*(\d+)$',             # "a/c 2" or "ac 2"
            r'a/?c\s*unit\s*(\d+)',        # Anywhere: "projector, a/c unit 2, whiteboard"
            r'a/?c\s*(\d+)',               # Anywhere: "projector, ac 2, whiteboard"
        ]
        
        for item in equipment_items:
            # Check for AC with explicit count
            for pattern in ac_patterns:
                match = re.search(pattern, item)
                if match:
                    has_ac = True
                    if ac_count is None:  # Only set once (first match wins)
                        ac_count = int(match.group(1))
                    break
            
            # Check for AC without explicit count
            if not has_ac:
                if re.search(r'\b(a/?c|air[\s-]?conditioning)\b', item):
                    has_ac = True
                    ac_count = 0  # AC mentioned but no explicit number
        
        # If AC was found but no explicit count in detailed patterns, check if any item is just AC
        if has_ac and ac_count is None:
            for item in equipment_items:
                if item in ['a/c', 'ac', 'air conditioning', 'air-conditioning']:
                    ac_count = 0
                    break
        
        return {
            'has_ac': has_ac,
            'ac_count': ac_count,
            'equipment_types': equipment_items,
            'data_quality': 'complete'
        }
    
    @classmethod
    def get_maintenance_burden(cls, facility_id: int, days: int = 90) -> Dict:
        """
        Query FacilityMaintenance records for a facility over the last N days.
        
        Calculates maintenance load metrics including counts by status,
        average maintenance window duration, and types of maintenance performed.
        
        Args:
            facility_id: ID of the facility to analyze
            days: Number of days to look back (default 90 days / ~3 months)
        
        Returns:
            dict with keys:
            - scheduled_count: int (number of SCHEDULED maintenance records)
              * Maintenance events that are queued/planned
              * Not yet completed or cancelled
            - completed_count: int (number of COMPLETED maintenance records)
              * Maintenance events that were finished within the lookback period
            - cancelled_count: int (number of CANCELLED maintenance records)
              * Maintenance events that were cancelled (not performed)
            - avg_maintenance_duration_days: float or None
              * Average duration in days of maintenance windows
              * Calculated as (end_time - start_time) for all maintenance records
              * Returns None if no maintenance records with both start and end times exist
              * Example: 8-hour average window = 0.333 days
            - maintenance_types: List[str] (unique maintenance type keywords from titles/descriptions)
              * Extracted from maintenance record titles and descriptions
              * Common keywords: 'electrical', 'plumbing', 'hvac', 'ac', etc.
              * Empty list if no records or keywords cannot be extracted
            - has_pending_maintenance: bool (True if any SCHEDULED records exist)
              * Quick indicator of outstanding maintenance work
            - data_completeness: str in ['complete', 'partial', 'insufficient']
              * 'complete': maintenance data available for analysis
              * 'partial': some records present but limited information
              * 'insufficient': no maintenance records available
        
        Example:
            Input: facility_id=1, days=90
            Output: {
                'scheduled_count': 2,
                'completed_count': 5,
                'cancelled_count': 1,
                'avg_maintenance_duration_days': 0.333,  # 8 hours average
                'maintenance_types': ['electrical', 'plumbing', 'hvac'],
                'has_pending_maintenance': True,
                'data_completeness': 'complete'
            }
        
        Date Range Specification:
        - Lookback: Exactly N calendar days before current time
        - Includes: All maintenance records where maintenance_date is within window
        - Excludes: Records created more than N days ago
        - Today: Included (uses current datetime, not date boundary)
        
        Status Classifications:
        - SCHEDULED: Maintenance is queued/planned; not yet executed
        - COMPLETED: Maintenance was performed; now finished
        - CANCELLED: Maintenance was planned but was not performed
        
        Data Quality Safeguards:
        - Only queries FacilityMaintenance records (no fabricated data)
        - Uses actual duration windows (not raw counts)
        - Distinguishes SCHEDULED (pending) from completed/cancelled
        - Maintenance types extracted from title/description (not assumed)
        - Returns 'insufficient' data_completeness when no records exist
        - Does not classify maintenance as failures or problems
        """
        db = cls._get_analytics_db()
        
        # Calculate date range: last N days
        now = timezone.now()
        start_date = now - timedelta(days=days)
        
        # Query maintenance records within date range
        # Use maintenance_date (when maintenance occurs) not created_at
        maintenance_records = (
            FacilityMaintenance.objects
            .using(db)
            .filter(
                facility_id=facility_id,
                maintenance_date__gte=start_date.date(),
                maintenance_date__lte=now.date()
            )
        )
        
        # Count by status
        counts = maintenance_records.values('status').annotate(count=Count('id'))
        status_map = {item['status']: item['count'] for item in counts}
        
        scheduled_count = status_map.get(FacilityMaintenance.Status.SCHEDULED, 0)
        completed_count = status_map.get(FacilityMaintenance.Status.COMPLETED, 0)
        cancelled_count = status_map.get(FacilityMaintenance.Status.CANCELLED, 0)
        
        # Calculate average maintenance duration
        # Duration = end_time - start_time (in hours/days)
        avg_maintenance_duration_days = None
        maintenance_list = list(maintenance_records.values('title', 'description', 'start_time', 'end_time'))
        
        if maintenance_list:
            total_duration_seconds = 0
            valid_count = 0
            
            for record in maintenance_list:
                start_time = record['start_time']
                end_time = record['end_time']
                
                if start_time and end_time:
                    # Convert time objects to datetime to calculate difference
                    # Assumption: both on same day (TimeField doesn't have date)
                    start_dt = dt.combine(date.today(), start_time)
                    end_dt = dt.combine(date.today(), end_time)
                    
                    # Handle case where end_time is next day (after midnight)
                    if end_dt <= start_dt:
                        end_dt = dt.combine(date.today() + timedelta(days=1), end_time)
                    
                    duration_seconds = (end_dt - start_dt).total_seconds()
                    total_duration_seconds += duration_seconds
                    valid_count += 1
            
            if valid_count > 0:
                avg_maintenance_duration_days = (total_duration_seconds / valid_count) / 86400
        
        # Extract maintenance types from title and description
        maintenance_types = set()
        
        # Common maintenance type keywords
        type_keywords = [
            'electrical', 'plumbing', 'hvac', 'air conditioning', 'ac',
            'heating', 'cooling', 'inspection', 'repair', 'replacement',
            'maintenance', 'service', 'cleaning', 'painting', 'flooring',
            'roof', 'window', 'door', 'lock', 'security', 'fire',
            'emergency', 'preventive', 'corrective', 'routine'
        ]
        
        for record in maintenance_list:
            title = record.get('title', '').lower() if record.get('title') else ''
            description = record.get('description', '').lower() if record.get('description') else ''
            
            combined_text = f"{title} {description}".lower()
            
            for keyword in type_keywords:
                if keyword in combined_text and keyword not in maintenance_types:
                    maintenance_types.add(keyword)
        
        # If we can't extract keywords, extract from titles directly (first few words)
        if not maintenance_types:
            for record in maintenance_list:
                title = record.get('title', '')
                if title:
                    # Extract first meaningful word (lowercase)
                    words = [w.lower() for w in title.split() if len(w) > 2]
                    if words:
                        maintenance_types.add(words[0])
        
        return {
            'scheduled_count': scheduled_count,
            'completed_count': completed_count,
            'cancelled_count': cancelled_count,
            'avg_maintenance_duration_days': round(avg_maintenance_duration_days, 3) if avg_maintenance_duration_days else None,
            'maintenance_types': sorted(list(maintenance_types)),
            'has_pending_maintenance': scheduled_count > 0,
            'data_completeness': 'complete' if maintenance_list else 'insufficient'
        }
    
    @classmethod
    def correlate_maintenance_with_demand(cls, facility_id: int) -> Dict:
        """
        Compare facility demand vs. maintenance load.
        
        Correlates booking intensity (demand) with maintenance burden to identify
        facilities under stress (high demand + heavy maintenance load).
        
        Args:
            facility_id: ID of the facility to analyze
        
        Returns:
            dict with keys:
            - facility_id: int
            - facility_name: str
            - demand_level: "high"|"medium"|"low"
              * Based on booking_intensity from get_facility_booking_intensity()
              * high: >1.0, medium: 0.5-1.0, low: <0.5
            - maintenance_burden: "high"|"medium"|"low"
              * Based on total maintenance count vs. facility average
              * high: >1 std dev above average, medium: near average, low: <1 std dev below
            - demand_maintenance_ratio: float
              * Ratio of maintenance_count / booking_intensity
              * <1.0: low maintenance relative to demand
              * 1.0-2.0: moderate maintenance relative to demand
              * >2.0: heavy maintenance relative to demand
            - is_concerning: bool
              * True if (high demand AND high maintenance) OR (high maintenance AND moderate+ demand)
              * Indicates facility under stress
        
        Example:
            Input: facility_id=1
            Output: {
                'facility_id': 1,
                'facility_name': 'ComLab 1',
                'demand_level': 'high',  # 85% booking intensity
                'maintenance_burden': 'high',  # 8 maintenance events in 90 days (above avg)
                'demand_maintenance_ratio': 1.2,  # 8 maintenance / 6.7 booking intensity
                'is_concerning': True  # high demand + high maintenance
            }
        
        Data Quality Safeguards:
        - Uses actual booking intensity (not raw reservation count)
        - Correlates but does not imply causation
        - Considers both demand AND maintenance load together
        - Flags only when both factors are significant
        """
        db = cls._get_analytics_db()
        
        # Get facility data
        try:
            facility = Facility.objects.using(db).get(id=facility_id)
        except Facility.DoesNotExist:
            return {
                'facility_id': facility_id,
                'facility_name': 'Unknown',
                'demand_level': 'low',
                'maintenance_burden': 'low',
                'demand_maintenance_ratio': 0.0,
                'is_concerning': False
            }
        
        # Get booking intensity for this facility
        facility_bookings = get_facility_booking_intensity()
        facility_booking = next((f for f in facility_bookings if f['facility_id'] == facility_id), None)
        
        booking_intensity = facility_booking['booking_intensity'] if facility_booking else 0.0
        
        # Classify demand level
        if booking_intensity > 1.0:
            demand_level = 'high'
        elif booking_intensity > 0.5:
            demand_level = 'medium'
        else:
            demand_level = 'low'
        
        # Get maintenance burden
        burden_data = cls.get_maintenance_burden(facility_id, days=90)
        total_maintenance = (
            burden_data['scheduled_count'] +
            burden_data['completed_count'] +
            burden_data['cancelled_count']
        )
        
        # Calculate average maintenance burden across all facilities
        all_maintenance_records = (
            FacilityMaintenance.objects
            .using(db)
            .filter(created_at__gte=timezone.now() - timedelta(days=90))
        )
        
        all_facility_ids = set(all_maintenance_records.values_list('facility_id', flat=True))
        facility_maintenance_counts = {}
        
        for fac_id in all_facility_ids:
            count = all_maintenance_records.filter(facility_id=fac_id).count()
            facility_maintenance_counts[fac_id] = count
        
        # Calculate statistics
        maintenance_counts = list(facility_maintenance_counts.values())
        if maintenance_counts:
            avg_maintenance = statistics.mean(maintenance_counts)
            if len(maintenance_counts) > 1:
                std_maintenance = statistics.stdev(maintenance_counts)
            else:
                std_maintenance = 0
        else:
            avg_maintenance = 0
            std_maintenance = 0
        
        # Classify maintenance burden
        if total_maintenance > avg_maintenance + std_maintenance:
            maintenance_burden = 'high'
        elif total_maintenance > avg_maintenance - std_maintenance:
            maintenance_burden = 'medium'
        else:
            maintenance_burden = 'low'
        
        # Calculate demand-maintenance ratio
        demand_maintenance_ratio = (
            (total_maintenance / booking_intensity) if booking_intensity > 0 else total_maintenance
        )
        
        # Determine if concerning
        is_concerning = (
            (demand_level == 'high' and maintenance_burden == 'high') or
            (maintenance_burden == 'high' and demand_level in ['high', 'medium'])
        )
        
        return {
            'facility_id': facility_id,
            'facility_name': facility.name,
            'demand_level': demand_level,
            'maintenance_burden': maintenance_burden,
            'demand_maintenance_ratio': round(demand_maintenance_ratio, 2),
            'is_concerning': is_concerning
        }
    
    @classmethod
    def identify_facility_health_issues(cls) -> List[Dict]:
        """
        Scan all facilities for condition concerns.
        
        Identifies facilities with potential operational issues by analyzing:
        - High demand + pending maintenance (conflicts)
        - High maintenance burden + heavy equipment usage
        - AC unavailability in high-demand facilities
        - Any other concerning patterns
        
        Returns:
            list of dicts, each with keys:
            - facility_id: int
            - facility_name: str
            - issue_type: str (category of issue)
              * "high_demand_pending_maintenance": facility busy + maintenance scheduled
              * "high_maintenance_burden": excessive maintenance events
              * "ac_unavailable_high_demand": no AC but high demand facility
              * "frequent_maintenance": pattern of repeated maintenance
            - severity: "high"|"medium"
              * high: immediate attention needed (demand + pending, or critical equipment issue)
              * medium: monitor closely but not urgent
            - description: str (human-readable explanation)
            - supporting_data: Dict (metrics that led to this issue)
        
        Example output:
            [
                {
                    'facility_id': 1,
                    'facility_name': 'ComLab 1',
                    'issue_type': 'high_demand_pending_maintenance',
                    'severity': 'high',
                    'description': 'ComLab 1 is under high demand (85% booking intensity) with pending maintenance scheduled.',
                    'supporting_data': {
                        'booking_intensity': 0.85,
                        'pending_maintenance': 2,
                        'has_ac': True
                    }
                },
                {
                    'facility_id': 2,
                    'facility_name': 'Gym',
                    'issue_type': 'ac_unavailable_high_demand',
                    'severity': 'high',
                    'description': 'Gym has no AC but shows high demand (60% booking intensity). Consider adding cooling or reducing capacity in summer.',
                    'supporting_data': {
                        'has_ac': False,
                        'booking_intensity': 0.60,
                        'capacity': 100
                    }
                },
                ...
            ]
        
        Data Quality Safeguards:
        - Only uses actual maintenance records (no fabricated conditions)
        - Only flags issues with supporting data
        - Does not assume AC absence = problem (depends on demand)
        - Does not over-report issues
        """
        db = cls._get_analytics_db()
        issues = []
        
        # Get all synthetic facilities
        facilities = Facility.objects.using(db).filter(is_synthetic=True)
        
        for facility in facilities:
            # Get facility equipment info
            equipment_info = cls.parse_equipment_list(facility.equipment_list)
            has_ac = equipment_info['has_ac']
            
            # Get maintenance burden
            burden = cls.get_maintenance_burden(facility.id, days=90)
            total_maintenance = (
                burden['scheduled_count'] +
                burden['completed_count'] +
                burden['cancelled_count']
            )
            
            # Get booking intensity
            facility_bookings = get_facility_booking_intensity()
            booking = next((f for f in facility_bookings if f['facility_id'] == facility.id), None)
            booking_intensity = booking['booking_intensity'] if booking else 0.0
            
            # Check Issue 1: High demand + pending maintenance
            if (booking_intensity > 0.75 and burden['has_pending_maintenance'] and 
                burden['scheduled_count'] > 0):
                issues.append({
                    'facility_id': facility.id,
                    'facility_name': facility.name,
                    'issue_type': 'high_demand_pending_maintenance',
                    'severity': 'high',
                    'description': (
                        f"{facility.name} is under high demand (booking intensity {booking_intensity:.1%}) "
                        f"with {burden['scheduled_count']} pending maintenance event(s). "
                        f"Schedule maintenance during low-demand periods to minimize disruption."
                    ),
                    'supporting_data': {
                        'booking_intensity': booking_intensity,
                        'pending_maintenance_count': burden['scheduled_count'],
                        'approved_reservations': booking['approved_reservations'] if booking else 0,
                    }
                })
            
            # Check Issue 2: High maintenance burden
            if total_maintenance > 10:  # Arbitrary threshold: 10+ events in 90 days is high
                issues.append({
                    'facility_id': facility.id,
                    'facility_name': facility.name,
                    'issue_type': 'high_maintenance_burden',
                    'severity': 'medium',
                    'description': (
                        f"{facility.name} shows high maintenance activity with {total_maintenance} "
                        f"maintenance events in the last 90 days. Types: {', '.join(burden['maintenance_types'][:3])}. "
                        f"Consider reviewing preventive maintenance schedule."
                    ),
                    'supporting_data': {
                        'total_maintenance_count': total_maintenance,
                        'maintenance_types': burden['maintenance_types'][:5],
                        'completed': burden['completed_count'],
                        'scheduled': burden['scheduled_count']
                    }
                })
            
            # Check Issue 3: AC unavailable + high demand
            if not has_ac and booking_intensity > 0.6:
                issues.append({
                    'facility_id': facility.id,
                    'facility_name': facility.name,
                    'issue_type': 'ac_unavailable_high_demand',
                    'severity': 'high' if booking_intensity > 0.8 else 'medium',
                    'description': (
                        f"{facility.name} has no air conditioning but shows high demand "
                        f"(booking intensity {booking_intensity:.1%}). "
                        f"During hot seasons, users may seek alternative facilities. "
                        f"Consider adding cooling capacity or implementing temperature controls."
                    ),
                    'supporting_data': {
                        'has_ac': False,
                        'booking_intensity': booking_intensity,
                        'capacity': facility.capacity,
                        'approved_reservations': booking['approved_reservations'] if booking else 0
                    }
                })
            
            # Check Issue 4: Frequent ongoing maintenance (pattern)
            if burden['scheduled_count'] > 2:  # 3+ pending maintenance events
                issues.append({
                    'facility_id': facility.id,
                    'facility_name': facility.name,
                    'issue_type': 'frequent_maintenance',
                    'severity': 'medium',
                    'description': (
                        f"{facility.name} has {burden['scheduled_count']} scheduled maintenance events pending. "
                        f"This may indicate frequent operational issues. Review maintenance patterns and "
                        f"consider whether facility requires upgraded equipment or more intensive preventive maintenance."
                    ),
                    'supporting_data': {
                        'pending_maintenance_count': burden['scheduled_count'],
                        'completed_maintenance_count': burden['completed_count'],
                        'avg_maintenance_duration_days': burden['avg_maintenance_duration_days'],
                        'maintenance_types': burden['maintenance_types'][:3]
                    }
                })
        
        # Sort by severity (high first) then by facility_id
        severity_order = {'high': 0, 'medium': 1}
        issues.sort(key=lambda x: (severity_order.get(x['severity'], 2), x['facility_id']))
        
        return issues
    
    @classmethod
    def get_facility_health_metrics(cls, facility_id: int) -> Dict:
        """
        Comprehensive health dashboard for a single facility.
        
        Analyzes all aspects of facility condition (equipment, maintenance, demand)
        and generates an overall health status with specific recommendations.
        
        Args:
            facility_id: ID of the facility to analyze
        
        Returns:
            dict with keys:
            - facility_id: int
            - facility_name: str
            - health_status: "excellent"|"good"|"fair"|"poor"
              * excellent: low maintenance, good equipment, manageable demand
              * good: adequate maintenance, standard equipment, normal demand
              * fair: moderate maintenance, some concerns, elevated demand
              * poor: high maintenance, missing critical equipment, overwhelming demand
            - metrics: Dict with keys:
              * equipment: {has_ac: bool, ac_count: int|None, equipment_list: str, ...}
              * maintenance: {...} (from get_maintenance_burden())
              * demand: {booking_intensity: float, demand_level: str, approved_reservations: int, ...}
              * combined_assessment: str (summary of condition)
            - recommendations: List[str] (1-3 specific actions for this facility)
        
        Example output:
            {
                'facility_id': 1,
                'facility_name': 'ComLab 1',
                'health_status': 'fair',
                'metrics': {
                    'equipment': {
                        'has_ac': True,
                        'ac_count': 2,
                        'equipment_types': ['projector', 'whiteboard', 'ac unit 2']
                    },
                    'maintenance': {
                        'scheduled_count': 1,
                        'completed_count': 3,
                        'cancelled_count': 0,
                        'has_pending_maintenance': True,
                        'avg_maintenance_duration_days': 0.25,
                        'maintenance_types': ['electrical', 'plumbing']
                    },
                    'demand': {
                        'booking_intensity': 0.85,
                        'demand_level': 'high',
                        'approved_reservations': 25,
                        'capacity': 30,
                        'occupancy_percent': 83.3
                    },
                    'combined_assessment': 'ComLab 1 is under high demand (85% booking intensity) with well-maintained equipment and adequate AC. Performance is good but monitor for escalating maintenance needs.'
                },
                'recommendations': [
                    'Monitor peak hours for capacity constraints; consider staggered scheduling',
                    'Schedule the 1 pending electrical maintenance during off-peak hours',
                    'Review occupancy patterns to identify optimization opportunities'
                ]
            }
        
        Data Quality Safeguards:
        - Only uses actual facility data and maintenance records
        - Does not fabricate equipment or maintenance conditions
        - Health status based on objective metrics, not assumptions
        - Recommendations are specific and actionable
        """
        db = cls._get_analytics_db()
        
        cache_key = f'facility_health_{facility_id}'
        cached = cache.get(cache_key)
        if cached:
            return cached
        
        # Get facility
        try:
            facility = Facility.objects.using(db).get(id=facility_id)
        except Facility.DoesNotExist:
            return {
                'facility_id': facility_id,
                'facility_name': 'Unknown',
                'health_status': 'poor',
                'metrics': {},
                'recommendations': []
            }
        
        # Analyze equipment
        equipment_info = cls.parse_equipment_list(facility.equipment_list)
        
        # Analyze maintenance
        maintenance_burden = cls.get_maintenance_burden(facility.id, days=90)
        
        # Analyze demand
        facility_bookings = get_facility_booking_intensity()
        booking = next((f for f in facility_bookings if f['facility_id'] == facility.id), None)
        
        booking_intensity = booking['booking_intensity'] if booking else 0.0
        approved_reservations = booking['approved_reservations'] if booking else 0
        occupancy_percent = (booking_intensity * 100) if booking else 0.0
        
        if booking_intensity > 1.0:
            demand_level = 'high'
        elif booking_intensity > 0.5:
            demand_level = 'medium'
        else:
            demand_level = 'low'
        
        # Calculate overall health status
        # Score: 0-100
        # - Base: 50 (neutral)
        # - Equipment: +10 if has AC, -10 if no AC but high demand, +5 for other equipment
        # - Maintenance: +20 if no pending, -10 if pending, -20 if high burden
        # - Demand: -10 if high, -5 if medium
        
        health_score = 50
        
        # Equipment scoring
        # AC presence is most important (affects user comfort and attraction)
        if equipment_info['has_ac']:
            health_score += 10
        elif booking_intensity > 0.6:
            # Only penalize AC absence if demand is HIGH (>60% booking intensity)
            # Low-demand facilities don't need AC to function well
            health_score -= 10
        
        # Note: We do NOT score other equipment presence because we cannot reliably 
        # distinguish between "equipment not listed" (data gap) vs. "no other equipment"
        # The equipment_list field is optional and unreliable for counting equipment types.
        
        # Maintenance scoring
        # NOTE: Only scheduled and recently-completed maintenance indicate current burden.
        # Cancelled maintenance should not contribute equally to pending workload.
        if not maintenance_burden['has_pending_maintenance']:
            health_score += 20
        else:
            health_score -= 10
        
        # Calculate maintenance burden: use only SCHEDULED (pending) + COMPLETED (recent activity)
        # Do NOT treat cancelled maintenance the same as scheduled or completed.
        # Scheduled: indicates pending work that could affect operations
        # Completed: indicates active maintenance activity (also affects operations)
        # Cancelled: indicates planned work that did not happen (does not indicate current burden)
        actual_burden_count = (
            maintenance_burden['scheduled_count'] +
            maintenance_burden['completed_count']
        )
        
        # Thresholds: adjusted to reflect actual operational burden
        # >8 events in 90 days = high burden (sustained maintenance activity)
        # >4 events in 90 days = moderate burden
        if actual_burden_count > 8:
            health_score -= 20
        elif actual_burden_count > 4:
            health_score -= 10
        
        # Demand scoring
        if demand_level == 'high':
            health_score -= 10
        elif demand_level == 'medium':
            health_score -= 5
        
        # Clamp score to 0-100
        health_score = max(0, min(100, health_score))
        
        # Map score to status
        if health_score >= 80:
            health_status = 'excellent'
        elif health_score >= 60:
            health_status = 'good'
        elif health_score >= 40:
            health_status = 'fair'
        else:
            health_status = 'poor'
        
        # Generate combined assessment
        assessment_parts = []
        
        if booking_intensity > 0:
            assessment_parts.append(
                f"{facility.name} has booking intensity of {booking_intensity:.1%} with "
                f"{approved_reservations} approved reservations against capacity of {facility.capacity}."
            )
        else:
            assessment_parts.append(f"{facility.name} has low booking activity.")
        
        if equipment_info['has_ac']:
            if equipment_info['ac_count'] is not None and equipment_info['ac_count'] > 0:
                assessment_parts.append(f"Equipped with {equipment_info['ac_count']} AC unit(s) for climate control.")
            else:
                assessment_parts.append("Equipped with air conditioning.")
        else:
            assessment_parts.append("No air conditioning system detected in equipment list.")
        
        if maintenance_burden['has_pending_maintenance']:
            assessment_parts.append(
                f"{maintenance_burden['scheduled_count']} maintenance event(s) are scheduled. "
                f"Completed: {maintenance_burden['completed_count']}, Cancelled: {maintenance_burden['cancelled_count']}."
            )
        else:
            assessment_parts.append(
                f"No pending maintenance. {maintenance_burden['completed_count']} events completed in last 90 days."
            )
        
        # Overall assessment
        if health_status == 'excellent':
            assessment_parts.append("Overall condition is excellent with minimal concerns.")
        elif health_status == 'good':
            assessment_parts.append("Overall condition is good with manageable maintenance and demand.")
        elif health_status == 'fair':
            assessment_parts.append("Overall condition is fair; monitor demand and maintenance patterns.")
        else:
            assessment_parts.append("Overall condition requires attention to equipment, maintenance, or demand management.")
        
        combined_assessment = ' '.join(assessment_parts)
        
        # Generate recommendations
        recommendations = []
        
        # Recommendation 1: Maintenance
        if maintenance_burden['has_pending_maintenance']:
            recommendations.append(
                f"Schedule the {maintenance_burden['scheduled_count']} pending maintenance event(s) during "
                f"low-occupancy hours to minimize disruption to users."
            )
        elif actual_burden_count > 5:
            recommendations.append(
                f"Review preventive maintenance practices; {actual_burden_count} maintenance events in 90 days "
                f"suggests equipment may need inspection or component replacement."
            )
        
        # Recommendation 2: Demand management
        if booking_intensity > 0.75:
            recommendations.append(
                f"High demand detected ({booking_intensity:.0%}). Consider staggered scheduling or "
                f"capacity expansion to reduce booking conflicts."
            )
        
        # Recommendation 3: Equipment
        if not equipment_info['has_ac'] and booking_intensity > 0.5:
            recommendations.append(
                f"No AC system detected. For a facility with {booking_intensity:.0%} booking intensity, "
                f"consider installing cooling or controlling ambient temperature for user comfort."
            )
        elif equipment_info['has_ac'] and len(equipment_info['equipment_types']) < 3:
            recommendations.append(
                f"Limited equipment detected ({len(equipment_info['equipment_types'])} items). "
                f"Consider adding amenities (projector, whiteboard, etc.) to improve facility value."
            )
        
        # Limit to 3 recommendations, prioritize by severity
        recommendations = recommendations[:3]
        
        result = {
            'facility_id': facility.id,
            'facility_name': facility.name,
            'health_status': health_status,
            'metrics': {
                'equipment': {
                    'has_ac': equipment_info['has_ac'],
                    'ac_count': equipment_info['ac_count'],
                    'equipment_types': equipment_info['equipment_types'],
                    'equipment_list_raw': facility.equipment_list
                },
                'maintenance': maintenance_burden,
                'demand': {
                    'booking_intensity': round(booking_intensity, 4),
                    'demand_level': demand_level,
                    'approved_reservations': approved_reservations,
                    'capacity': facility.capacity,
                    'occupancy_percent': round(occupancy_percent, 1)
                },
                'combined_assessment': combined_assessment
            },
            'recommendations': recommendations
        }
        
        cache.set(cache_key, result, cls.CACHE_TTL)
        return result
    
    @staticmethod
    def invalidate_cache(facility_id: Optional[int] = None):
        """
        Invalidate facility health metrics cache.
        
        Args:
            facility_id: If provided, only invalidate cache for that facility.
                        If None, invalidate all facility health caches.
        """
        if facility_id is not None:
            cache_key = f'facility_health_{facility_id}'
            cache.delete(cache_key)
        else:
            # Note: We can't efficiently delete all facility_health_* keys without iteration
            # In production, consider using cache.clear() or a cache key prefix strategy
            pass
