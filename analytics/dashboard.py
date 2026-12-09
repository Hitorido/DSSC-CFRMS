"""
Admin dashboard analytics computed from the live default database (Aiven).

Reservation counts are never treated as physical occupancy.
Scheduled-hour utilization = booked hours of APPROVED+COMPLETED
reservations / campus operating hours (Mon-Sat, 07:00-18:00).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from statistics import mean

from django.db import connections
from django.db.models import Count, Q
from django.utils import timezone

from facilities.models import Facility
from reservations.models import Reservation

OPERATING_START = time(7, 0)
OPERATING_END = time(18, 0)
OPERATING_HOURS_PER_DAY = 11.0
CONFIRMED_STATUSES = (Reservation.Status.APPROVED, Reservation.Status.COMPLETED)


def _require_mysql_default() -> str:
    db = connections['default']
    engine = connections.databases['default'].get('ENGINE', '')
    if 'sqlite' in engine.lower() or db.vendor == 'sqlite':
        raise RuntimeError('Analytics refused: default database is SQLite.')
    if db.vendor != 'mysql':
        raise RuntimeError(f'Analytics refused: expected MySQL, got {db.vendor}.')
    return 'default'


def _duration_hours(start_t, end_t) -> float:
    start_dt = datetime.combine(date.today(), start_t)
    end_dt = datetime.combine(date.today(), end_t)
    seconds = (end_dt - start_dt).total_seconds()
    return max(seconds, 0) / 3600.0


def _operating_days(start: date, end: date) -> int:
    days = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() != 6:
            days += 1
        cursor += timedelta(days=1)
    return days


def _month_add(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def build_admin_analytics(today: date | None = None) -> dict:
    alias = _require_mysql_default()
    today = today or timezone.localdate()
    history_start = today - timedelta(days=365)

    qs = Reservation.objects.using(alias).all()
    totals = qs.aggregate(
        total=Count('id'),
        synthetic=Count('id', filter=Q(is_synthetic=True)),
        operational=Count('id', filter=Q(is_synthetic=False)),
        approved=Count('id', filter=Q(status=Reservation.Status.APPROVED)),
        completed=Count('id', filter=Q(status=Reservation.Status.COMPLETED)),
        pending=Count('id', filter=Q(status=Reservation.Status.PENDING)),
        rejected=Count('id', filter=Q(status=Reservation.Status.REJECTED)),
        cancelled=Count('id', filter=Q(status=Reservation.Status.CANCELLED)),
        appeal=Count('id', filter=Q(status=Reservation.Status.APPEAL)),
    )
    reviewed = totals['approved'] + totals['rejected'] + totals['cancelled'] + totals['completed']
    approval_rate = ((totals['approved'] + totals['completed']) / reviewed) if reviewed else 0.0
    rejection_rate = (totals['rejected'] / reviewed) if reviewed else 0.0

    status_distribution = [
        {'status': 'Completed', 'count': totals['completed']},
        {'status': 'Approved', 'count': totals['approved']},
        {'status': 'Cancelled', 'count': totals['cancelled']},
        {'status': 'Rejected', 'count': totals['rejected']},
        {'status': 'Pending', 'count': totals['pending']},
        {'status': 'Appeal', 'count': totals['appeal']},
    ]

    monthly_rows = (
        qs.filter(reservation_date__gte=history_start)
        .values_list('reservation_date', 'status', 'is_synthetic')
    )
    monthly_all = Counter()
    monthly_confirmed = Counter()
    hour_counts = Counter()
    weekday_counts = Counter()
    weekday_confirmed_hours = Counter()

    confirmed_values = list(
        qs.filter(
            reservation_date__gte=history_start,
            status__in=CONFIRMED_STATUSES,
        ).values('facility_id', 'facility__name', 'reservation_date', 'start_time', 'end_time', 'status')
    )
    all_start_times = qs.values_list('start_time', 'reservation_date')

    for start_t, res_date in all_start_times:
        if start_t:
            hour_counts[start_t.hour] += 1
        if res_date:
            weekday_counts[res_date.weekday()] += 1
            monthly_all[res_date.strftime('%Y-%m')] += 1

    booked_hours_by_facility = defaultdict(float)
    for row in confirmed_values:
        hours = _duration_hours(row['start_time'], row['end_time'])
        booked_hours_by_facility[row['facility_id']] += hours
        monthly_confirmed[row['reservation_date'].strftime('%Y-%m')] += 1
        weekday_confirmed_hours[row['reservation_date'].weekday()] += hours

    months = []
    year, month = history_start.year, history_start.month
    end_year, end_month = today.year, today.month
    while (year, month) <= (end_year, end_month):
        key = f'{year:04d}-{month:02d}'
        months.append({
            'month': key,
            'reservation_count': monthly_all.get(key, 0),
            'confirmed_count': monthly_confirmed.get(key, 0),
        })
        year, month = _month_add(year, month, 1)

    confirmed_series = [item['confirmed_count'] for item in months]
    forecast, confidence, slope = _linear_forecast(confirmed_series, periods=3)
    last_year, last_month = end_year, end_month
    forecast_data = []
    for i, value in enumerate(forecast, start=1):
        fy, fm = _month_add(last_year, last_month, i)
        forecast_data.append({
            'month': f'{fy:04d}-{fm:02d}',
            'forecast': round(value, 1),
        })

    peak_hour = max(hour_counts.items(), key=lambda item: item[1])[0] if hour_counts else None
    quiet_hour = min(
        ((hour, hour_counts.get(hour, 0)) for hour in range(7, 19)),
        key=lambda item: item[1],
    )[0]
    peak_weekday = max(weekday_counts.items(), key=lambda item: item[1])[0] if weekday_counts else 0
    quiet_weekday = min(
        ((day, weekday_confirmed_hours.get(day, 0.0)) for day in range(6)),
        key=lambda item: item[1],
    )[0]
    weekday_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

    operating_days = _operating_days(history_start, today)
    available_hours = operating_days * OPERATING_HOURS_PER_DAY
    facilities = list(Facility.objects.using(alias).all())
    facility_rows = []
    for facility in facilities:
        booked = booked_hours_by_facility.get(facility.id, 0.0)
        utilization = (booked / available_hours) if available_hours else 0.0
        facility_rows.append({
            'facility_id': facility.id,
            'facility_name': facility.name,
            'confirmed_hours': round(booked, 1),
            'available_hours': round(available_hours, 1),
            'scheduled_hour_utilization_percent': round(min(utilization * 100, 100.0), 1),
            'confirmed_reservation_count': sum(
                1 for row in confirmed_values if row['facility_id'] == facility.id
            ),
        })
    facility_rows.sort(key=lambda row: row['scheduled_hour_utilization_percent'], reverse=True)
    avg_util = mean(
        [row['scheduled_hour_utilization_percent'] for row in facility_rows]
    ) if facility_rows else 0.0
    peak_facility = facility_rows[0] if facility_rows else None

    volume_by_facility = list(
        qs.values('facility__name')
        .annotate(count=Count('id'))
        .order_by('-count')[:8]
    )

    recommendations = _build_recommendations(
        peak_facility=peak_facility,
        avg_util=avg_util,
        peak_hour=peak_hour,
        quiet_hour=quiet_hour,
        quiet_weekday=quiet_weekday,
        weekday_names=weekday_names,
        forecast_data=forecast_data,
        slope=slope,
        pending=totals['pending'],
        rejection_rate=rejection_rate,
        facility_rows=facility_rows,
    )

    mixed = totals['synthetic'] > 0 and totals['operational'] > 0
    data_source = (
        'mixed_data: Live Aiven calculations. '
        f'{totals["synthetic"]} synthetic reservations and '
        f'{totals["operational"]} operational reservation. '
        'Scheduled-hour utilization is booked hours / operating hours, not headcount occupancy.'
    ) if mixed else (
        'synthetic_test_data: Live Aiven calculations from synthetic reservations only.'
    )

    return {
        'data_source': data_source,
        'is_mixed': mixed,
        'synthetic_count': totals['synthetic'],
        'operational_count': totals['operational'],
        'descriptive': {
            'total_reservations': totals['total'],
            'synthetic_count': totals['synthetic'],
            'operational_count': totals['operational'],
            'approved_count': totals['approved'],
            'completed_count': totals['completed'],
            'pending_count': totals['pending'],
            'rejected_count': totals['rejected'],
            'cancelled_count': totals['cancelled'],
            'approval_rate_percent': round(approval_rate * 100, 1),
            'rejection_rate_percent': round(rejection_rate * 100, 1),
            'avg_scheduled_hour_utilization_percent': round(avg_util, 1),
            'peak_facility': peak_facility['facility_name'] if peak_facility else 'N/A',
            'peak_hour_label': f'{peak_hour:02d}:00' if peak_hour is not None else 'N/A',
            'status_distribution': status_distribution,
            'monthly_volume': months,
            'facility_volume': volume_by_facility,
            'facility_utilization': facility_rows,
        },
        'predictive': {
            'method': 'Ordinary least squares on monthly confirmed (Approved + Completed) reservation counts.',
            'historical_data': [
                {'month': item['month'], 'count': item['confirmed_count']} for item in months
            ],
            'forecast_data': forecast_data,
            'confidence': round(confidence, 2),
            'trend_slope': round(slope, 2),
            'peak_weekday': weekday_names[peak_weekday],
            'quiet_weekday': weekday_names[quiet_weekday],
            'quiet_hour_label': f'{quiet_hour:02d}:00',
        },
        'prescriptive': {
            'recommendations': recommendations,
        },
        'history_start': history_start,
        'generated_at': timezone.now(),
    }


def _linear_forecast(series: list[int], periods: int = 3) -> tuple[list[float], float, float]:
    if len(series) < 2:
        last = series[-1] if series else 0
        return [float(last)] * periods, 0.0, 0.0
    n = len(series)
    xs = list(range(n))
    sum_x = sum(xs)
    sum_y = sum(series)
    sum_xy = sum(x * y for x, y in zip(xs, series))
    sum_x2 = sum(x * x for x in xs)
    denominator = n * sum_x2 - sum_x * sum_x
    if denominator == 0:
        slope = 0.0
        intercept = sum_y / n
    else:
        slope = (n * sum_xy - sum_x * sum_y) / denominator
        intercept = (sum_y - slope * sum_x) / n
    y_mean = sum_y / n
    ss_tot = sum((y - y_mean) ** 2 for y in series)
    ss_res = sum((series[i] - (intercept + slope * i)) ** 2 for i in range(n))
    r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    confidence = max(0.0, min(1.0, r_squared))
    forecast = [max(0.0, intercept + slope * (n + i)) for i in range(periods)]
    return forecast, confidence, slope


def _build_recommendations(
    peak_facility,
    avg_util,
    peak_hour,
    quiet_hour,
    quiet_weekday,
    weekday_names,
    forecast_data,
    slope,
    pending,
    rejection_rate,
    facility_rows,
):
    recs = []
    if peak_facility and peak_facility['scheduled_hour_utilization_percent'] >= 20:
        recs.append({
            'priority': 'high',
            'title': f"Protect capacity at {peak_facility['facility_name']}",
            'description': (
                f"{peak_facility['facility_name']} has {peak_facility['scheduled_hour_utilization_percent']}% "
                f"scheduled-hour utilization over the last 12 months "
                f"({peak_facility['confirmed_hours']} booked hours of {peak_facility['available_hours']} operating hours). "
                'This is calendar occupancy of time slots, not headcount occupancy.'
            ),
            'action': 'Keep this venue as a priority assignment room and divert overflow to lower-utilization facilities.',
            'impact': 'Reduce conflicts on the busiest campus venue.',
        })
    elif peak_facility:
        recs.append({
            'priority': 'medium',
            'title': f"Monitor demand at {peak_facility['facility_name']}",
            'description': (
                f"Highest scheduled-hour utilization is {peak_facility['scheduled_hour_utilization_percent']}% "
                f"at {peak_facility['facility_name']} ({peak_facility['confirmed_hours']} booked hours)."
            ),
            'action': 'Publish remaining open slots so requesters can self-select off-peak times.',
            'impact': 'Spread bookings without adding rooms.',
        })

    recs.append({
        'priority': 'high' if quiet_hour < 9 or quiet_hour >= 17 else 'medium',
        'title': f'Schedule maintenance on {weekday_names[quiet_weekday]} around {quiet_hour:02d}:00',
        'description': (
            f'Confirmed booking hours are lowest on {weekday_names[quiet_weekday]}. '
            f'Request volume is lightest near {quiet_hour:02d}:00 versus peak hour {peak_hour:02d}:00.'
        ),
        'action': 'Place preventive maintenance and equipment checks in this window instead of peak class hours.',
        'impact': 'Cut service interruptions during high-demand periods.',
    })

    next_forecast = forecast_data[0]['forecast'] if forecast_data else 0
    if slope > 0:
        recs.append({
            'priority': 'medium',
            'title': 'Confirmed demand is trending upward',
            'description': (
                f'OLS slope is {slope:.1f} confirmed reservations per month. '
                f'Next-month forecast is {next_forecast:.0f} approved/completed reservations.'
            ),
            'action': 'Pre-approve recurring class blocks for the next term before walk-in requests fill the calendar.',
            'impact': 'Keep instructional use from competing with one-off events.',
        })
    else:
        recs.append({
            'priority': 'low',
            'title': 'Confirmed demand is stable or easing',
            'description': (
                f'OLS slope is {slope:.1f} confirmed reservations per month. '
                f'Next-month forecast is {next_forecast:.0f}.'
            ),
            'action': 'Use spare capacity for maintenance catch-up rather than opening new venues.',
            'impact': 'Avoid idle rooms after expansion.',
        })

    if pending >= 50:
        recs.append({
            'priority': 'high',
            'title': f'Clear the {pending} pending requests',
            'description': 'Pending requests still hold calendar slots and inflate apparent demand.',
            'action': 'Review the pending queue daily and release declined slots immediately.',
            'impact': 'Free blocking time for new instructional requests.',
        })

    if rejection_rate >= 0.15:
        recs.append({
            'priority': 'medium',
            'title': f'Rejection rate is {rejection_rate * 100:.1f}% of reviewed requests',
            'description': 'High declines usually mean requesters pick peak rooms or incomplete lead time.',
            'action': 'Show alternative facilities and off-peak hours on the request form.',
            'impact': 'Lower wasted submissions and reviewer load.',
        })

    underused = [row for row in facility_rows if row['scheduled_hour_utilization_percent'] < 10]
    if underused:
        names = ', '.join(row['facility_name'] for row in underused[:3])
        recs.append({
            'priority': 'low',
            'title': 'Steer overflow into under-scheduled rooms',
            'description': f'{names} have scheduled-hour utilization under 10%.',
            'action': 'List these rooms as suggested alternatives when the peak facility is full.',
            'impact': 'Raise use of existing space before considering expansion.',
        })

    priority_order = {'high': 0, 'medium': 1, 'low': 2}
    recs.sort(key=lambda rec: priority_order[rec['priority']])
    return recs[:6]
