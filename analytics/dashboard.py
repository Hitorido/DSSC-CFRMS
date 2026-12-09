"""
Admin dashboard analytics computed from the live default database (Aiven).

Reservation counts are never treated as physical occupancy.
Scheduled-hour utilization = booked hours of APPROVED+COMPLETED
reservations / campus operating hours (Mon-Sat, 07:00-18:00).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from math import sqrt
from statistics import mean, pstdev

from django.db import connections
from django.db.models import Count, Q
from django.utils import timezone

from facilities.models import Facility, FacilityMaintenance
from reservations.models import Reservation

OPERATING_START = time(7, 0)
OPERATING_END = time(18, 0)
OPERATING_HOURS_PER_DAY = 11.0
CONFIRMED_STATUSES = (Reservation.Status.APPROVED, Reservation.Status.COMPLETED)


def _analytics_alias() -> str:
    """Use the live default connection. Do not switch databases."""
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
    alias = _analytics_alias()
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
    weekly_counts, weekly_labels = _weekly_confirmed_series(confirmed_values, history_start, today)
    evaluation = evaluate_demand_forecast(weekly_counts, weekly_labels, today)

    last_year, last_month = end_year, end_month
    forecast_data = []
    monthly_eval = evaluate_demand_forecast(confirmed_series, [m['month'] for m in months], today)
    for i, point in enumerate(monthly_eval['horizon_points'][:3], start=1):
        fy, fm = _month_add(last_year, last_month, i)
        forecast_data.append({
            'month': f'{fy:04d}-{fm:02d}',
            'forecast': point['forecast'],
            'lower': point['lower'],
            'upper': point['upper'],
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

    maintenance_counts = FacilityMaintenance.objects.using(alias).aggregate(
        scheduled=Count('id', filter=Q(status=FacilityMaintenance.Status.SCHEDULED)),
        completed=Count('id', filter=Q(status=FacilityMaintenance.Status.COMPLETED)),
        cancelled=Count('id', filter=Q(status=FacilityMaintenance.Status.CANCELLED)),
        total=Count('id'),
    )
    facilities_under_maintenance = list(
        Facility.objects.using(alias)
        .filter(status=Facility.Status.MAINTENANCE)
        .values_list('name', flat=True)
    )

    hour_rank = sorted(hour_counts.items(), key=lambda item: item[1], reverse=True)
    weekday_rank = sorted(weekday_counts.items(), key=lambda item: item[1], reverse=True)

    recommendations = _build_recommendations(
        peak_facility=peak_facility,
        avg_util=avg_util,
        peak_hour=peak_hour,
        quiet_hour=quiet_hour,
        quiet_weekday=quiet_weekday,
        weekday_names=weekday_names,
        forecast_data=forecast_data,
        evaluation=evaluation,
        pending=totals['pending'],
        rejection_rate=rejection_rate,
        cancellation_rate=(totals['cancelled'] / totals['total']) if totals['total'] else 0.0,
        facility_rows=facility_rows,
        maintenance_counts=maintenance_counts,
        facilities_under_maintenance=facilities_under_maintenance,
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
            'peak_weekday': weekday_names[peak_weekday],
            'peak_hours': [
                {'hour': f'{hour:02d}:00', 'count': count} for hour, count in hour_rank[:5]
            ],
            'peak_weekdays': [
                {'day': weekday_names[day], 'count': count} for day, count in weekday_rank
            ],
            'status_distribution': status_distribution,
            'monthly_volume': months,
            'facility_volume': volume_by_facility,
            'facility_utilization': facility_rows,
            'maintenance': {
                'scheduled': maintenance_counts['scheduled'],
                'completed': maintenance_counts['completed'],
                'cancelled': maintenance_counts['cancelled'],
                'total': maintenance_counts['total'],
                'facilities_under_maintenance': facilities_under_maintenance,
            },
            'utilization_note': (
                'Scheduled-hour utilization = confirmed (Approved + Completed) booked hours '
                'divided by campus operating hours (Monday–Saturday, 07:00–18:00). '
                'This is not headcount occupancy.'
            ),
        },
        'predictive': {
            'method': evaluation['method'],
            'selected_model': evaluation['selected_model'],
            'historical_data': [
                {'month': item['month'], 'count': item['confirmed_count']} for item in months
            ],
            'forecast_data': forecast_data,
            'forecast_30_day': evaluation['forecast_30_day'],
            'forecast_90_day': evaluation['forecast_90_day'],
            'direction': evaluation['direction'],
            'reliability': evaluation['reliability'],
            'reliability_reason': evaluation['reliability_reason'],
            'mae': evaluation['mae'],
            'wape': evaluation['wape'],
            'baseline_mae': evaluation['baseline_mae'],
            'r_squared_in_sample': evaluation['r_squared_in_sample'],
            'holdout_weeks': evaluation['holdout_n'],
            'confidence': None,
            'trend_slope': evaluation['slope'],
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


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _weekly_confirmed_series(confirmed_values, history_start: date, today: date):
    buckets = Counter()
    for row in confirmed_values:
        buckets[_week_start(row['reservation_date'])] += 1
    start = _week_start(history_start)
    end = _week_start(today)
    labels = []
    counts = []
    cursor = start
    while cursor <= end:
        labels.append(cursor.isoformat())
        counts.append(buckets.get(cursor, 0))
        cursor += timedelta(days=7)
    return counts, labels


def _ols_fit(series: list[float]) -> tuple[float, float, float]:
    n = len(series)
    if n < 2:
        intercept = series[0] if series else 0.0
        return 0.0, intercept, 0.0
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
    return slope, intercept, r_squared


def _mae(actual: list[float], predicted: list[float]) -> float | None:
    if not actual or len(actual) != len(predicted):
        return None
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def _wape(actual: list[float], predicted: list[float]) -> float | None:
    denom = sum(abs(a) for a in actual)
    if denom <= 0 or not actual or len(actual) != len(predicted):
        return None
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / denom


def evaluate_demand_forecast(series: list[int], labels: list[str], today: date) -> dict:
    """
    Chronological holdout evaluation of weekly/monthly confirmed demand.

    R² is reported only as in-sample OLS fit. It is never treated as confidence.
    """
    values = [float(v) for v in series]
    n = len(values)
    empty = {
        'method': 'Insufficient history for a holdout evaluation. Forecast is the historical mean when available.',
        'selected_model': 'insufficient_data',
        'reliability': 'Low',
        'reliability_reason': 'Fewer than 8 chronological observations are available for backtesting.',
        'mae': None,
        'wape': None,
        'baseline_mae': None,
        'r_squared_in_sample': None,
        'holdout_n': 0,
        'slope': 0.0,
        'direction': 'Insufficient data',
        'forecast_30_day': None,
        'forecast_90_day': None,
        'horizon_points': [],
        'interval_sigma': None,
    }
    if n < 8:
        avg = mean(values) if values else 0.0
        empty['forecast_30_day'] = round(avg * (4 if n > 20 else 1), 1) if values else None
        empty['forecast_90_day'] = round(avg * (13 if n > 20 else 3), 1) if values else None
        return empty

    holdout_n = 4 if n >= 16 else 3 if n >= 12 else 2
    train = values[:-holdout_n]
    test = values[-holdout_n:]
    train_mean = mean(train) if train else 0.0
    baseline_pred = [train_mean] * holdout_n
    slope, intercept, r_squared = _ols_fit(train)
    ols_pred = [max(0.0, intercept + slope * (len(train) + i)) for i in range(holdout_n)]
    seasonal_pred = None
    if len(train) >= 8:
        seasonal_pred = []
        for i in range(holdout_n):
            idx = len(train) - 4 + i
            if 0 <= idx < len(train):
                seasonal_pred.append(train[idx])
            else:
                seasonal_pred.append(train[-1])

    candidates = {
        'historical_mean': {'pred': baseline_pred, 'mae': _mae(test, baseline_pred)},
        'linear_trend': {'pred': ols_pred, 'mae': _mae(test, ols_pred)},
    }
    if seasonal_pred is not None:
        candidates['seasonal_naive_lag4'] = {'pred': seasonal_pred, 'mae': _mae(test, seasonal_pred)}

    scored = [(name, data) for name, data in candidates.items() if data['mae'] is not None]
    scored.sort(key=lambda item: item[1]['mae'])
    selected_name, selected = scored[0]
    baseline_mae = candidates['historical_mean']['mae']
    beats_baseline = selected_name != 'historical_mean' and selected['mae'] < (baseline_mae or 0) - 1e-9
    if not beats_baseline:
        selected_name = 'historical_mean'
        selected = candidates['historical_mean']

    selected_wape = _wape(test, selected['pred'])
    residuals = [t - p for t, p in zip(test, selected['pred'])]
    sigma = pstdev(residuals) if len(residuals) >= 2 else (abs(residuals[0]) if residuals else 0.0)

    full_slope, full_intercept, full_r2 = _ols_fit(values)
    if selected_name == 'linear_trend':
        future = [max(0.0, full_intercept + full_slope * (n + i)) for i in range(13)]
        method = (
            'Linear trend selected by chronological holdout MAE on weekly confirmed demand '
            '(Approved + Completed). R² is in-sample fit only and is not forecast confidence.'
        )
        slope_out = full_slope
    elif selected_name == 'seasonal_naive_lag4':
        future = [values[n - 4 + (i % 4)] for i in range(13)]
        method = (
            'Seasonal-naive (lag-4 weeks) selected by chronological holdout MAE. '
            'R² is not used as confidence.'
        )
        slope_out = full_slope
    else:
        avg = mean(values)
        future = [avg] * 13
        method = (
            'Historical-mean baseline selected because the linear trend did not beat it '
            'on chronological holdout MAE. The forecast is shown with low reliability.'
        )
        slope_out = full_slope

    wape = selected_wape
    mae = selected['mae']
    if n < 8:
        reliability, reason = 'Low', 'Insufficient holdout history.'
    elif not beats_baseline:
        reliability = 'Low'
        reason = (
            f'Neither linear trend nor seasonal-naive beat the historical-mean baseline '
            f'(holdout MAE {mae:.1f} vs baseline {baseline_mae:.1f}'
            f'{f", WAPE {wape:.0%}" if wape is not None else ""}).'
        )
    elif wape is not None and wape <= 0.20 and holdout_n >= 4:
        reliability = 'High'
        reason = (
            f'{selected_name} beat the mean baseline on a {holdout_n}-week holdout '
            f'(MAE {mae:.1f}, WAPE {wape:.0%}).'
        )
    elif wape is not None and wape <= 0.40:
        reliability = 'Moderate'
        reason = (
            f'{selected_name} beat the mean baseline (MAE {mae:.1f}, WAPE {wape:.0%}), '
            'but error is still large relative to demand.'
        )
    else:
        reliability = 'Low'
        reason = (
            f'{selected_name} won holdout MAE {mae:.1f}'
            f'{f" with WAPE {wape:.0%}" if wape is not None else " but WAPE is undefined"}, '
            'which is too high for operational planning.'
        )

    interval = 1.96 * sigma if sigma else 0.0
    horizon_points = []
    for i, value in enumerate(future[:13]):
        horizon_points.append({
            'step': i + 1,
            'forecast': round(max(0.0, value), 1),
            'lower': round(max(0.0, value - interval), 1),
            'upper': round(max(0.0, value + interval), 1),
        })

    forecast_30 = round(sum(p['forecast'] for p in horizon_points[:4]), 1)
    forecast_90 = round(sum(p['forecast'] for p in horizon_points[:13]), 1)
    if slope_out > 0.05:
        direction = 'Increasing'
    elif slope_out < -0.05:
        direction = 'Decreasing'
    else:
        direction = 'Stable'

    return {
        'method': method,
        'selected_model': selected_name,
        'reliability': reliability,
        'reliability_reason': reason,
        'mae': round(mae, 2) if mae is not None else None,
        'wape': round(wape, 3) if wape is not None else None,
        'baseline_mae': round(baseline_mae, 2) if baseline_mae is not None else None,
        'r_squared_in_sample': round(max(0.0, min(1.0, full_r2)), 3),
        'holdout_n': holdout_n,
        'slope': round(slope_out, 3),
        'direction': direction,
        'forecast_30_day': forecast_30,
        'forecast_90_day': forecast_90,
        'horizon_points': horizon_points,
        'interval_sigma': round(sigma, 2),
    }


def _build_recommendations(
    peak_facility,
    avg_util,
    peak_hour,
    quiet_hour,
    quiet_weekday,
    weekday_names,
    forecast_data,
    evaluation,
    pending,
    rejection_rate,
    cancellation_rate,
    facility_rows,
    maintenance_counts,
    facilities_under_maintenance,
):
    recs = []
    if peak_facility and peak_facility['scheduled_hour_utilization_percent'] >= 20:
        recs.append({
            'priority': 'high',
            'title': f"Protect capacity at {peak_facility['facility_name']}",
            'evidence': f"{peak_facility['scheduled_hour_utilization_percent']}% scheduled-hour utilization; {peak_facility['confirmed_hours']} booked hours",
            'description': (
                f"{peak_facility['facility_name']} has {peak_facility['scheduled_hour_utilization_percent']}% "
                f"scheduled-hour utilization over the last 12 months "
                f"({peak_facility['confirmed_hours']} booked hours of {peak_facility['available_hours']} operating hours). "
                'This is booked time, not headcount occupancy.'
            ),
            'action': 'Keep this venue as a priority assignment room and divert overflow to lower-utilization facilities.',
            'impact': 'Reduce conflicts on the busiest campus venue.',
        })
    elif peak_facility:
        recs.append({
            'priority': 'medium',
            'title': f"Monitor demand at {peak_facility['facility_name']}",
            'evidence': f"{peak_facility['scheduled_hour_utilization_percent']}% scheduled-hour utilization",
            'description': (
                f"Highest scheduled-hour utilization is {peak_facility['scheduled_hour_utilization_percent']}% "
                f"at {peak_facility['facility_name']} ({peak_facility['confirmed_hours']} booked hours)."
            ),
            'action': 'Publish remaining open slots so requesters can self-select off-peak times.',
            'impact': 'Spread bookings without adding rooms.',
        })

    peak_label = f'{peak_hour:02d}:00' if peak_hour is not None else 'n/a'
    quiet_label = f'{quiet_hour:02d}:00' if quiet_hour is not None else 'n/a'
    recs.append({
        'priority': 'high' if quiet_hour is not None and (quiet_hour < 9 or quiet_hour >= 17) else 'medium',
        'title': f'Schedule maintenance on {weekday_names[quiet_weekday]} around {quiet_label}',
        'evidence': f'Quiet weekday {weekday_names[quiet_weekday]}; lightest request hour {quiet_label} vs peak {peak_label}',
        'description': (
            f'Confirmed booking hours are lowest on {weekday_names[quiet_weekday]}. '
            f'Request volume is lightest near {quiet_label} versus peak hour {peak_label}.'
        ),
        'action': 'Place preventive maintenance and equipment checks in this window instead of peak class hours.',
        'impact': 'Cut service interruptions during high-demand periods.',
    })

    next_forecast = evaluation.get('forecast_30_day')
    reliability = evaluation.get('reliability', 'Low')
    if evaluation.get('direction') == 'Increasing' and reliability != 'Low':
        recs.append({
            'priority': 'medium',
            'title': 'Confirmed demand is trending upward',
            'evidence': f"30-day forecast {next_forecast}; model {evaluation.get('selected_model')}; reliability {reliability}",
            'description': evaluation.get('reliability_reason', ''),
            'action': 'Pre-block recurring class hours for the next month before walk-in requests fill the calendar.',
            'impact': 'Keep instructional use from competing with one-off events.',
        })
    else:
        recs.append({
            'priority': 'low',
            'title': 'Treat the demand forecast as directional only',
            'evidence': f"Reliability {reliability}; MAE {evaluation.get('mae')}; 30-day forecast {next_forecast}",
            'description': evaluation.get('reliability_reason', 'Holdout error is high relative to a mean baseline.'),
            'action': 'Use the forecast to discuss capacity, not to lock staffing or construction decisions.',
            'impact': 'Avoid over-reacting to a weak time-series fit.',
        })

    if pending >= 50:
        recs.append({
            'priority': 'high',
            'title': f'Clear the {pending} pending requests',
            'evidence': f'{pending} PENDING reservations currently in queue',
            'description': 'Pending requests still hold calendar slots and inflate apparent demand.',
            'action': 'Review the pending queue daily and release declined slots immediately.',
            'impact': 'Free blocking time for new instructional requests.',
        })

    if rejection_rate >= 0.15:
        recs.append({
            'priority': 'medium',
            'title': f'Rejection rate is {rejection_rate * 100:.1f}% of reviewed requests',
            'evidence': f'Rejection rate {rejection_rate * 100:.1f}% among reviewed requests',
            'description': 'High declines usually mean requesters pick peak rooms or incomplete lead time.',
            'action': 'Show alternative facilities and off-peak hours on the request form.',
            'impact': 'Lower wasted submissions and reviewer load.',
        })

    if cancellation_rate >= 0.15:
        recs.append({
            'priority': 'medium',
            'title': f'Cancellation rate is {cancellation_rate * 100:.1f}% of all requests',
            'evidence': f'Cancelled share {cancellation_rate * 100:.1f}%',
            'description': 'Frequent cancellations free slots late and waste reviewer time.',
            'action': 'Require a cancellation reason and remind requesters 48 hours before the event.',
            'impact': 'Recover usable hours on popular facilities.',
        })

    if maintenance_counts.get('scheduled', 0) > 0:
        recs.append({
            'priority': 'medium',
            'title': f"{maintenance_counts['scheduled']} scheduled maintenance window(s) on record",
            'evidence': f"Scheduled {maintenance_counts['scheduled']}; completed {maintenance_counts['completed']}",
            'description': 'Only existing FacilityMaintenance rows are counted. No equipment condition was inferred.',
            'action': 'Keep scheduled windows on quiet weekdays already identified above.',
            'impact': 'Avoid stacking maintenance onto peak request hours.',
        })
    if facilities_under_maintenance:
        names = ', '.join(facilities_under_maintenance[:5])
        recs.append({
            'priority': 'high',
            'title': 'Facilities marked Under Maintenance',
            'evidence': names,
            'description': f'These facilities have status MAINTENANCE: {names}.',
            'action': 'Block new requests until status returns to Available.',
            'impact': 'Prevent bookings against rooms that cannot be used.',
        })

    underused = [row for row in facility_rows if row['scheduled_hour_utilization_percent'] < 10]
    if underused:
        names = ', '.join(row['facility_name'] for row in underused[:3])
        recs.append({
            'priority': 'low',
            'title': 'Steer overflow into under-scheduled rooms',
            'evidence': f'{names} under 10% scheduled-hour utilization',
            'description': f'{names} have scheduled-hour utilization under 10%.',
            'action': 'List these rooms as suggested alternatives when the peak facility is full.',
            'impact': 'Raise use of existing space before considering expansion.',
        })

    priority_order = {'high': 0, 'medium': 1, 'low': 2}
    recs.sort(key=lambda rec: priority_order[rec['priority']])
    for rec in recs:
        rec.setdefault('badge', rec['priority'].capitalize())
    return recs[:6]
