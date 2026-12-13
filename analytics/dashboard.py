"""
Admin dashboard analytics computed from the live default database (Aiven).

Reservation counts are never treated as physical occupancy.
Scheduled-hour utilization = booked hours of APPROVED+COMPLETED
reservations / campus operating hours (Mon-Sat, 07:00-18:00).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from statistics import mean, pstdev

from django.db import connections
from django.db.models import Count, Q
from django.db.utils import OperationalError, ProgrammingError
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


def compute_descriptive_analytics(today: date | None = None) -> dict:
    """
    Descriptive metrics only. Trends use reservation_date (scheduled use date).
    Reservation counts and scheduled-hour utilization are not physical occupancy.
    """
    alias = _analytics_alias()
    today = today or timezone.localdate()
    history_start = today - timedelta(days=365)
    weekday_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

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
    reviewed = (
        totals['approved'] + totals['completed'] + totals['rejected'] + totals['cancelled']
    )
    approval_rate = ((totals['approved'] + totals['completed']) / reviewed) if reviewed else 0.0
    rejection_rate = (totals['rejected'] / reviewed) if reviewed else 0.0
    cancellation_rate = (totals['cancelled'] / totals['total']) if totals['total'] else 0.0

    status_distribution = [
        {'status': 'Completed', 'count': totals['completed']},
        {'status': 'Approved', 'count': totals['approved']},
        {'status': 'Cancelled', 'count': totals['cancelled']},
        {'status': 'Rejected', 'count': totals['rejected']},
        {'status': 'Pending', 'count': totals['pending']},
        {'status': 'Appeal', 'count': totals['appeal']},
    ]

    trend_qs = qs.filter(reservation_date__gte=history_start, reservation_date__lte=today)
    monthly_all = Counter()
    monthly_confirmed = Counter()
    hour_counts = Counter()
    weekday_counts = Counter()
    weekday_confirmed_hours = Counter()
    booked_hours_by_facility = defaultdict(float)
    confirmed_count_by_facility = Counter()

    trend_rows = list(
        trend_qs.values(
            'facility_id', 'reservation_date', 'start_time', 'end_time', 'status', 'is_synthetic',
        )
    )
    for row in trend_rows:
        res_date = row['reservation_date']
        start_t = row['start_time']
        if start_t:
            hour_counts[start_t.hour] += 1
        if res_date:
            weekday_counts[res_date.weekday()] += 1
            monthly_all[res_date.strftime('%Y-%m')] += 1
            if row['status'] in CONFIRMED_STATUSES and row['end_time']:
                hours = _duration_hours(start_t, row['end_time'])
                booked_hours_by_facility[row['facility_id']] += hours
                monthly_confirmed[res_date.strftime('%Y-%m')] += 1
                weekday_confirmed_hours[res_date.weekday()] += hours
                confirmed_count_by_facility[row['facility_id']] += 1

    months = []
    year, month = history_start.year, history_start.month
    while (year, month) <= (today.year, today.month):
        key = f'{year:04d}-{month:02d}'
        months.append({
            'month': key,
            'reservation_count': monthly_all.get(key, 0),
            'confirmed_count': monthly_confirmed.get(key, 0),
        })
        year, month = _month_add(year, month, 1)

    daily_recent_start = today - timedelta(days=13)
    daily_prior_start = today - timedelta(days=27)
    daily_recent = trend_qs.filter(
        reservation_date__gte=daily_recent_start, reservation_date__lte=today
    ).count()
    daily_prior = qs.filter(
        reservation_date__gte=daily_prior_start,
        reservation_date__lte=daily_recent_start - timedelta(days=1),
    ).count()
    daily_delta = daily_recent - daily_prior
    daily_delta_percent = (
        round((daily_delta / daily_prior) * 100, 1) if daily_prior else None
    )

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
    hour_rank = sorted(hour_counts.items(), key=lambda item: item[1], reverse=True)
    weekday_rank = sorted(weekday_counts.items(), key=lambda item: item[1], reverse=True)

    operating_days = _operating_days(history_start, today)
    available_hours = operating_days * OPERATING_HOURS_PER_DAY
    facilities = list(
        Facility.objects.using(alias)
        .annotate(reservation_count=Count('reservations'))
        .order_by('-reservation_count', 'name')
    )
    facility_rows = []
    facility_demand = []
    total_for_share = totals['total']
    for facility in facilities:
        booked = booked_hours_by_facility.get(facility.id, 0.0)
        utilization = (booked / available_hours) if available_hours else 0.0
        share = (facility.reservation_count / total_for_share) if total_for_share else 0.0
        facility_rows.append({
            'facility_id': facility.id,
            'facility_name': facility.name,
            'confirmed_hours': round(booked, 1),
            'available_hours': round(available_hours, 1),
            'scheduled_hour_utilization_percent': round(min(utilization * 100, 100.0), 1),
            'confirmed_reservation_count': confirmed_count_by_facility.get(facility.id, 0),
        })
        facility_demand.append({
            'facility_name': facility.name,
            'reservation_count': facility.reservation_count,
            'share_percent': round(share * 100, 1),
        })
    facility_rows.sort(key=lambda row: row['scheduled_hour_utilization_percent'], reverse=True)
    avg_util = mean(
        [row['scheduled_hour_utilization_percent'] for row in facility_rows]
    ) if facility_rows else 0.0
    peak_facility = facility_rows[0] if facility_rows else None
    most_requested = facility_demand[:5]
    least_requested = list(reversed(facility_demand[-5:])) if facility_demand else []
    volume_by_facility = [
        {'facility__name': row['facility_name'], 'count': row['reservation_count']}
        for row in most_requested
    ]

    lead_days = []
    for res_date, created_at in qs.exclude(created_at__isnull=True).exclude(
        reservation_date__isnull=True
    ).values_list('reservation_date', 'created_at'):
        try:
            created_date = timezone.localtime(created_at).date() if timezone.is_aware(created_at) else created_at.date()
        except (OverflowError, OSError, ValueError, TypeError):
            continue
        delta = (res_date - created_date).days
        if delta >= 0:
            lead_days.append(delta)
    lead_days.sort()
    lead_n = len(lead_days)
    if lead_n:
        mid = lead_n // 2
        median = lead_days[mid] if lead_n % 2 else (lead_days[mid - 1] + lead_days[mid]) / 2
        lead_time = {
            'valid_count': lead_n,
            'mean_days': round(sum(lead_days) / lead_n, 1),
            'median_days': round(float(median), 1),
            'min_days': lead_days[0],
            'max_days': lead_days[-1],
            'note': 'Lead time is the number of days from the date requested to the booking date. Negative or missing dates are excluded.',
        }
    else:
        lead_time = {
            'valid_count': 0,
            'mean_days': None,
            'median_days': None,
            'min_days': None,
            'max_days': None,
            'note': 'No valid date-requested and booking-date pairs are available for lead time.',
        }

    maintenance_available = True
    try:
        maintenance_counts = FacilityMaintenance.objects.using(alias).aggregate(
            scheduled=Count('id', filter=Q(status=FacilityMaintenance.Status.SCHEDULED)),
            completed=Count('id', filter=Q(status=FacilityMaintenance.Status.COMPLETED)),
            cancelled=Count('id', filter=Q(status=FacilityMaintenance.Status.CANCELLED)),
            total=Count('id'),
        )
        facilities_with_maintenance = list(
            FacilityMaintenance.objects.using(alias)
            .values('facility__name')
            .annotate(maintenance_count=Count('id'))
            .order_by('-maintenance_count', 'facility__name')[:8]
        )
        facilities_under_maintenance = list(
            Facility.objects.using(alias)
            .filter(status=Facility.Status.MAINTENANCE)
            .values_list('name', flat=True)
        )
    except (OperationalError, ProgrammingError):
        maintenance_available = False
        maintenance_counts = {'scheduled': 0, 'completed': 0, 'cancelled': 0, 'total': 0}
        facilities_with_maintenance = []
        facilities_under_maintenance = []

    mixed = totals['synthetic'] > 0 and totals['operational'] > 0
    if mixed:
        data_source = (
            'mixed_data: Descriptive counts from the default database. '
            f'{totals["synthetic"]} synthetic reservations and '
            f'{totals["operational"]} operational reservation'
            f'{"s" if totals["operational"] != 1 else ""}. '
            'Scheduled-hour utilization is booked hours / operating hours, not headcount occupancy.'
        )
    elif totals['synthetic'] > 0:
        data_source = 'synthetic_test_data: Descriptive counts from synthetic reservations only.'
    elif totals['total'] > 0:
        data_source = 'real_data: Descriptive counts from operational reservations only.'
    else:
        data_source = 'unknown_source: No reservation rows are available.'

    return {
        'today': today,
        'history_start': history_start,
        'data_source': data_source,
        'is_mixed': mixed,
        'total_reservations': totals['total'],
        'synthetic_count': totals['synthetic'],
        'operational_count': totals['operational'],
        'approved_count': totals['approved'],
        'completed_count': totals['completed'],
        'pending_count': totals['pending'],
        'rejected_count': totals['rejected'],
        'cancelled_count': totals['cancelled'],
        'appeal_count': totals['appeal'],
        'reviewed_count': reviewed,
        'approval_rate_percent': round(approval_rate * 100, 1),
        'rejection_rate_percent': round(rejection_rate * 100, 1),
        'cancellation_rate_percent': round(cancellation_rate * 100, 1),
        'rate_notes': {
            'approval': 'Approved and completed requests divided by all reviewed requests. Pending and appeal requests are excluded.',
            'rejection': 'Rejected requests divided by all reviewed requests.',
            'cancellation': 'Cancelled requests divided by all requests, including pending and appeal requests.',
        },
        'avg_scheduled_hour_utilization_percent': round(avg_util, 1),
        'peak_facility': peak_facility['facility_name'] if peak_facility else 'N/A',
        'peak_hour_label': f'{peak_hour:02d}:00' if peak_hour is not None else 'N/A',
        'peak_weekday': weekday_names[peak_weekday],
        'quiet_hour': quiet_hour,
        'quiet_weekday': quiet_weekday,
        'peak_hours': [
            {'hour': f'{hour:02d}:00', 'count': count} for hour, count in hour_rank[:5]
        ],
        'peak_weekdays': [
            {'day': weekday_names[day], 'count': count} for day, count in weekday_rank
        ],
        'status_distribution': status_distribution,
        'monthly_volume': months,
        'daily_comparison': {
            'recent_14_days': daily_recent,
            'prior_14_days': daily_prior,
            'delta': daily_delta,
            'delta_percent': daily_delta_percent,
            'note': 'Counts compare the latest 14 booking days with the previous 14 booking days.',
        },
        'facility_volume': volume_by_facility,
        'most_requested_facilities': most_requested,
        'least_requested_facilities': least_requested,
        'facility_utilization': facility_rows,
        'lead_time': lead_time,
        'maintenance': {
            'available': maintenance_available,
            'scheduled': maintenance_counts['scheduled'],
            'completed': maintenance_counts['completed'],
            'cancelled': maintenance_counts['cancelled'],
            'total': maintenance_counts['total'],
            'facilities_under_maintenance': facilities_under_maintenance,
            'facilities_with_records': [
                {'facility_name': row['facility__name'], 'maintenance_count': row['maintenance_count']}
                for row in facilities_with_maintenance
            ],
        },
        'utilization_note': (
            'Scheduled-hour utilization = confirmed (Approved + Completed) booked hours '
            'divided by campus operating hours per facility (Monday–Saturday, 07:00–18:00 = 11 hours/day). '
            'This is not headcount occupancy and is not simultaneous capacity use.'
        ),
        'weekday_names': weekday_names,
        'rejection_rate': rejection_rate,
        'cancellation_rate': cancellation_rate,
        'avg_util': avg_util,
        'peak_hour': peak_hour,
        'peak_facility_row': peak_facility,
        'confirmed_trend_rows': [
            row for row in trend_rows if row['status'] in CONFIRMED_STATUSES
        ],
    }


def _lead_bucket(days: int | None) -> str:
    if days is None:
        return 'unknown'
    if days <= 0:
        return 'same_day'
    if days <= 3:
        return 'short_notice'
    return 'advance'


def compute_diagnostic_analytics(today: date | None = None) -> dict:
    """
    Explain where demand, declines, and backlog concentrate.
    Associations only — not causes. Does not invent rejection reasons.
    """
    alias = _analytics_alias()
    today = today or timezone.localdate()
    weekday_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    rows = list(
        Reservation.objects.using(alias).values(
            'facility__name', 'status', 'is_synthetic', 'reservation_date',
            'start_time', 'created_at', 'rejection_reason',
        )
    )
    synthetic = sum(1 for row in rows if row['is_synthetic'])
    operational = len(rows) - synthetic
    if synthetic and operational:
        data_context = 'mixed_data'
    elif synthetic:
        data_context = 'synthetic_test_data'
    elif rows:
        data_context = 'real_data'
    else:
        data_context = 'unknown_source'

    facility_counts = Counter(row['facility__name'] or 'Unnamed facility' for row in rows)
    total = len(rows)
    shares = [(name, count, (count / total) if total else 0.0) for name, count in facility_counts.most_common()]
    hhi = round(sum(share * share for _, _, share in shares), 3) if shares else 0.0
    top_share = round(shares[0][2] * 100, 1) if shares else 0.0
    if not shares:
        concentration_label = 'No data'
    elif hhi >= 0.25 or top_share >= 50:
        concentration_label = 'Concentrated'
    elif hhi >= 0.15:
        concentration_label = 'Moderately concentrated'
    else:
        concentration_label = 'Dispersed'
    facility_names = set(Facility.objects.using(alias).values_list('name', flat=True))
    unused_names = sorted(facility_names - set(facility_counts))

    hour_counts = Counter()
    weekday_counts = Counter()
    weekend = 0
    weekday = 0
    for row in rows:
        if row['start_time']:
            hour_counts[row['start_time'].hour] += 1
        if row['reservation_date']:
            dow = row['reservation_date'].weekday()
            weekday_counts[dow] += 1
            if dow >= 5:
                weekend += 1
            else:
                weekday += 1
    peak_hour = max(hour_counts, key=hour_counts.get) if hour_counts else None
    peak_dow = max(weekday_counts, key=weekday_counts.get) if weekday_counts else None
    peak_cell = 0
    if peak_hour is not None and peak_dow is not None:
        peak_cell = sum(
            1 for row in rows
            if row['start_time'] and row['reservation_date']
            and row['start_time'].hour == peak_hour
            and row['reservation_date'].weekday() == peak_dow
        )
    scheduled_split = weekday + weekend

    def _created_date(value):
        if value is None:
            return None
        try:
            return timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
        except (OverflowError, OSError, ValueError, TypeError):
            return None

    reviewed_statuses = {
        Reservation.Status.APPROVED, Reservation.Status.COMPLETED,
        Reservation.Status.REJECTED, Reservation.Status.CANCELLED,
    }
    by_facility = defaultdict(lambda: Counter())
    by_lead = defaultdict(lambda: Counter())
    rejected_with_reason = 0
    rejected_total = 0
    recent_start = today - timedelta(days=13)
    prior_start = today - timedelta(days=27)
    prior_end = recent_start - timedelta(days=1)
    recent_by_facility = Counter()
    prior_by_facility = Counter()
    recent_by_status = Counter()
    prior_by_status = Counter()
    pending_ages = []
    pending_upcoming = 0
    pending_past = 0
    stale_pending = 0

    for row in rows:
        name = row['facility__name'] or 'Unnamed facility'
        status = row['status']
        by_facility[name][status] += 1
        created_date = _created_date(row['created_at'])
        lead = None
        if created_date and row['reservation_date']:
            lead = (row['reservation_date'] - created_date).days
        by_lead[_lead_bucket(lead)][status] += 1
        if status == Reservation.Status.REJECTED:
            rejected_total += 1
            if (row['rejection_reason'] or '').strip():
                rejected_with_reason += 1
        if row['reservation_date']:
            if recent_start <= row['reservation_date'] <= today:
                recent_by_facility[name] += 1
                recent_by_status[status] += 1
            elif prior_start <= row['reservation_date'] <= prior_end:
                prior_by_facility[name] += 1
                prior_by_status[status] += 1
        if status in (Reservation.Status.PENDING, Reservation.Status.APPEAL) and created_date:
            age = (today - created_date).days
            if age >= 0:
                pending_ages.append(age)
                if age >= 7:
                    stale_pending += 1
            if row['reservation_date'] and row['reservation_date'] >= today:
                pending_upcoming += 1
            elif row['reservation_date'] and row['reservation_date'] < today:
                pending_past += 1

    def _rate_rows(counter_map, numerator_status, denominator_statuses):
        result = []
        for key, counts in counter_map.items():
            denom = sum(counts[status] for status in denominator_statuses)
            numer = counts[numerator_status]
            result.append({
                'key': key,
                'count': numer,
                'denominator': denom,
                'rate_percent': round((numer / denom) * 100, 1) if denom else None,
            })
        result.sort(key=lambda item: (item['count'], item['key']), reverse=True)
        return result

    rejection_by_facility = _rate_rows(by_facility, Reservation.Status.REJECTED, reviewed_statuses)
    cancellation_by_facility = _rate_rows(by_facility, Reservation.Status.CANCELLED, {s for s in reviewed_statuses} | {Reservation.Status.PENDING, Reservation.Status.APPEAL})
    # Cancellation denominator is all rows at that facility.
    cancellation_by_facility = []
    for name, counts in by_facility.items():
        denom = sum(counts.values())
        numer = counts[Reservation.Status.CANCELLED]
        cancellation_by_facility.append({
            'key': name,
            'count': numer,
            'denominator': denom,
            'rate_percent': round((numer / denom) * 100, 1) if denom else None,
        })
    cancellation_by_facility.sort(key=lambda item: (item['count'], item['key']), reverse=True)
    rejection_by_lead = _rate_rows(by_lead, Reservation.Status.REJECTED, reviewed_statuses)

    facility_deltas = []
    for name in set(recent_by_facility) | set(prior_by_facility):
        delta = recent_by_facility[name] - prior_by_facility[name]
        facility_deltas.append({
            'facility_name': name,
            'recent': recent_by_facility[name],
            'prior': prior_by_facility[name],
            'delta': delta,
        })
    facility_deltas.sort(key=lambda item: abs(item['delta']), reverse=True)
    status_deltas = []
    for status in set(recent_by_status) | set(prior_by_status):
        status_deltas.append({
            'status': status,
            'recent': recent_by_status[status],
            'prior': prior_by_status[status],
            'delta': recent_by_status[status] - prior_by_status[status],
        })
    status_deltas.sort(key=lambda item: abs(item['delta']), reverse=True)

    maintenance = {
        'available': True,
        'scheduled_on_peak_weekday': 0,
        'scheduled_total': 0,
        'peak_hour_overlaps': 0,
        'note': 'Uses stored maintenance schedules only.',
    }
    try:
        windows = list(
            FacilityMaintenance.objects.using(alias).filter(
                status=FacilityMaintenance.Status.SCHEDULED,
            ).values('facility__name', 'maintenance_date', 'start_time', 'end_time')
        )
        maintenance['scheduled_total'] = len(windows)
        for window in windows:
            if peak_dow is not None and window['maintenance_date'] and window['maintenance_date'].weekday() == peak_dow:
                maintenance['scheduled_on_peak_weekday'] += 1
            if peak_hour is not None and window['start_time'] and window['end_time']:
                if window['start_time'].hour <= peak_hour < window['end_time'].hour:
                    maintenance['peak_hour_overlaps'] += 1
    except (OperationalError, ProgrammingError):
        maintenance = {
            'available': False,
            'scheduled_on_peak_weekday': 0,
            'scheduled_total': 0,
            'peak_hour_overlaps': 0,
            'note': 'Maintenance table is unavailable. No equipment condition was inferred.',
        }

    mean_age = round(sum(pending_ages) / len(pending_ages), 1) if pending_ages else None
    findings = []
    if shares:
        findings.append({
            'title': 'Demand concentration',
            'metric': f'{shares[0][0]} holds {top_share}% of requests (HHI {hhi})',
            'interpretation': (
                f'Requests are {concentration_label.lower()} across facilities. '
                f'This is a share of reservation rows, not physical occupancy. '
                + (f'Rooms with no requests: {", ".join(unused_names[:5])}.' if unused_names else 'Every recorded facility has at least one request.')
            ),
        })
    else:
        findings.append({
            'title': 'Demand concentration',
            'metric': 'No reservations',
            'interpretation': 'There is no request distribution to diagnose.',
        })
    if peak_dow is not None and peak_hour is not None and total:
        findings.append({
            'title': 'Peak window',
            'metric': (
                f'{weekday_names[peak_dow]} {peak_hour:02d}:00 holds {peak_cell} of {total} requests '
                f'({round(peak_cell / total * 100, 1)}%). Weekday {weekday}, weekend {weekend}.'
            ),
            'interpretation': (
                'Contention is associated with that weekday-hour cell. '
                'The split does not explain why requesters choose it.'
            ),
        })
    top_reject = next((row for row in rejection_by_facility if row['count']), None)
    findings.append({
        'title': 'Rejection clustering',
        'metric': (
            f'{top_reject["key"]}: {top_reject["count"]} rejected / {top_reject["denominator"]} reviewed '
            f'({top_reject["rate_percent"]}%). Stored reasons: {rejected_with_reason} of {rejected_total}.'
            if top_reject else 'No rejected reservations.'
        ),
        'interpretation': (
            'Rejection is concentrated where the reviewed count is shown. '
            'Blank reason fields are not filled in, and a higher rate is not treated as a cause.'
        ),
    })
    findings.append({
        'title': 'Pending backlog age',
        'metric': (
            f'{len(pending_ages)} open pending and appeal requests; mean age {mean_age} days; '
            f'{stale_pending} at least 7 days old; {pending_upcoming} on upcoming dates; {pending_past} on past dates.'
            if pending_ages else 'No pending or appeal requests have a usable date requested.'
        ),
        'interpretation': 'Past-dated pending rows still occupy the queue even though the scheduled date has passed.',
    })
    if facility_deltas:
        driver = facility_deltas[0]
        findings.append({
            'title': '14-day volume change',
            'metric': (
                f'{driver["facility_name"]} delta {driver["delta"]:+d} '
                f'(recent {driver["recent"]} vs prior {driver["prior"]}).'
            ),
            'interpretation': 'The largest facility delta accounts for part of the window change. It is an attribution of counts, not a cause.',
        })
    findings.append({
        'title': 'Maintenance windows',
        'metric': (
            f'{maintenance["scheduled_total"]} scheduled windows; '
            f'{maintenance["scheduled_on_peak_weekday"]} fall on the peak weekday; '
            f'{maintenance["peak_hour_overlaps"]} overlap the peak start hour.'
        ),
        'interpretation': maintenance['note'] + ' Overlap means the clock hours intersect; it is not proof of a booking conflict.',
    })

    return {
        'data_context': data_context,
        'synthetic_count': synthetic,
        'operational_count': operational,
        'concentration': {
            'hhi': hhi,
            'label': concentration_label,
            'top_facility': shares[0][0] if shares else None,
            'top_share_percent': top_share,
            'unused_facilities': unused_names,
            'caveat': 'HHI uses request shares. 0.15 is moderate and 0.25 is concentrated. Not occupancy.',
        },
        'peak': {
            'weekday': weekday_names[peak_dow] if peak_dow is not None else None,
            'hour': f'{peak_hour:02d}:00' if peak_hour is not None else None,
            'cell_count': peak_cell,
            'weekday_count': weekday,
            'weekend_count': weekend,
            'denominator': scheduled_split,
        },
        'rejection_by_facility': rejection_by_facility[:8],
        'cancellation_by_facility': cancellation_by_facility[:8],
        'rejection_by_lead': rejection_by_lead,
        'rejected_with_reason': rejected_with_reason,
        'rejected_total': rejected_total,
        'pending': {
            'count': len(pending_ages),
            'mean_age_days': mean_age,
            'stale_7_days': stale_pending,
            'upcoming': pending_upcoming,
            'past_due': pending_past,
        },
        'window_delta': {
            'by_facility': facility_deltas[:5],
            'by_status': status_deltas,
        },
        'maintenance': maintenance,
        'findings': findings,
    }


def build_admin_analytics(today: date | None = None) -> dict:
    today = today or timezone.localdate()
    descriptive = compute_descriptive_analytics(today)
    history_start = descriptive['history_start']
    weekday_names = descriptive['weekday_names']

    confirmed_values = descriptive['confirmed_trend_rows']
    forecast_synthetic_count = sum(1 for row in confirmed_values if row['is_synthetic'])
    forecast_operational_count = len(confirmed_values) - forecast_synthetic_count
    forecast_history_start = max(
        history_start,
        min((row['reservation_date'] for row in confirmed_values), default=history_start),
    )
    weekly_counts, weekly_labels = (
        _weekly_confirmed_series(confirmed_values, forecast_history_start, today)
        if confirmed_values else ([], [])
    )
    evaluation = evaluate_demand_forecast(weekly_counts, weekly_labels, today)

    forecast_data = []
    for point in evaluation['horizon_points']:
        period_start = today + timedelta(days=1 + (point['step'] - 1) * 7)
        period_end = period_start + timedelta(days=6)
        forecast_data.append({
            'label': f'{period_start.isoformat()} - {period_end.isoformat()}',
            'forecast': point['forecast'],
            'lower': point['lower'],
            'upper': point['upper'],
        })

    historical_data = []
    for label, count in zip(weekly_labels, weekly_counts):
        period_start = date.fromisoformat(label)
        period_end = period_start + timedelta(days=6)
        historical_data.append({
            'label': f'{period_start.isoformat()} - {period_end.isoformat()}',
            'count': count,
        })

    comparison_30_day, comparison_90_day = _historical_demand_comparisons(
        confirmed_values,
        today,
        evaluation['forecast_30_day'],
        evaluation['forecast_90_day'],
    )

    public_descriptive = {
        key: value for key, value in descriptive.items()
        if key not in {
            'weekday_names', 'rejection_rate', 'cancellation_rate', 'avg_util',
            'peak_hour', 'peak_facility_row', 'confirmed_trend_rows', 'today',
        }
    }
    diagnostic = compute_diagnostic_analytics(today)
    predictive = {
        'method': evaluation['method'],
        'selected_model': evaluation['selected_model'],
        'historical_data': historical_data,
        'forecast_data': forecast_data,
        'forecast_30_day': evaluation['forecast_30_day'],
        'forecast_90_day': evaluation['forecast_90_day'],
        'comparison_30_day': comparison_30_day,
        'comparison_90_day': comparison_90_day,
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
        'synthetic_count': forecast_synthetic_count,
        'operational_count': forecast_operational_count,
        'is_mixed': forecast_synthetic_count > 0 and forecast_operational_count > 0,
        'peak_weekday': descriptive['peak_weekday'],
        'quiet_weekday': weekday_names[descriptive['quiet_weekday']],
        'quiet_hour_label': f'{descriptive["quiet_hour"]:02d}:00',
    }
    prescriptive = _build_prescriptive_analytics(descriptive, diagnostic, predictive)

    return {
        'data_source': descriptive['data_source'],
        'is_mixed': descriptive['is_mixed'],
        'synthetic_count': descriptive['synthetic_count'],
        'operational_count': descriptive['operational_count'],
        'descriptive': public_descriptive,
        'diagnostic': diagnostic,
        'predictive': predictive,
        'prescriptive': prescriptive,
        'history_start': history_start,
        'generated_at': timezone.now(),
    }


def _weekly_confirmed_series(confirmed_values, history_start: date, today: date):
    period_count = (today - history_start).days // 7
    if period_count <= 0:
        return [], []

    first_period_start = today - timedelta(days=period_count * 7 - 1)
    counts = [0] * period_count
    for row in confirmed_values:
        reservation_date = row['reservation_date']
        offset = (reservation_date - first_period_start).days
        period_index = offset // 7
        if 0 <= period_index < period_count:
            counts[period_index] += 1
    labels = [
        (first_period_start + timedelta(days=index * 7)).isoformat()
        for index in range(period_count)
    ]
    return counts, labels


def _historical_demand_comparisons(
    confirmed_values,
    today: date,
    forecast_30_day: float | None,
    forecast_90_day: float | None,
):
    observed_dates = [
        row['reservation_date'] for row in confirmed_values if row.get('reservation_date')
    ]
    earliest_observed = min(observed_dates) if observed_dates else None

    def comparison(days: int, forecast: float | None):
        prior_start = today - timedelta(days=days - 1)
        prior_end = today
        if earliest_observed is None or earliest_observed > prior_start or forecast is None:
            return None
        historical_count = sum(
            1 for row in confirmed_values
            if prior_start <= row['reservation_date'] <= prior_end
        )
        change_percent = (
            round((forecast - historical_count) / historical_count * 100, 1)
            if historical_count else None
        )
        return {
            'historical_count': historical_count,
            'projected_count': forecast,
            'change_percent': change_percent,
        }

    return comparison(30, forecast_30_day), comparison(90, forecast_90_day)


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
    Chronological holdout evaluation of fixed 7-day confirmed-demand periods.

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
        if values:
            avg = max(0.0, mean(values))
            empty['method'] = (
                'Insufficient history for chronological holdout evaluation; '
                'a low-reliability historical-mean baseline is shown without intervals.'
            )
            empty['forecast_30_day'] = round(avg * 30 / 7, 1)
            empty['forecast_90_day'] = round(avg * 90 / 7, 1)
            empty['horizon_points'] = [
                {
                    'step': step,
                    'forecast': round(avg, 1),
                    'lower': None,
                    'upper': None,
                }
                for step in range(1, 14)
            ]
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
    sigma = pstdev(residuals) if len(residuals) >= 2 else None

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
            f'No alternative model beat the historical-mean baseline '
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

    interval = 1.96 * sigma if sigma is not None else None
    horizon_points = []
    for i, value in enumerate(future[:13]):
        horizon_points.append({
            'step': i + 1,
            'forecast': round(max(0.0, value), 1),
            'lower': round(max(0.0, value - interval), 1) if interval is not None else None,
            'upper': round(max(0.0, value + interval), 1) if interval is not None else None,
        })

    forecast_30 = round(sum(future[:4]) + future[4] * (2 / 7), 1)
    forecast_90 = round(sum(future[:12]) + future[12] * (6 / 7), 1)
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
        'interval_sigma': round(sigma, 2) if sigma is not None else None,
    }


def _recommendation(priority, issue, evidence, explanation, action, impact, target):
    return {
        'priority': priority,
        'title': issue,
        'issue': issue,
        'evidence': evidence,
        'supporting_metric': evidence,
        'description': explanation,
        'explanation': explanation,
        'action': action,
        'impact': impact,
        'target': target,
        'badge': priority.title(),
    }


def _build_prescriptive_analytics(descriptive, diagnostic, predictive):
    total = descriptive.get('total_reservations', 0)
    synthetic = descriptive.get('synthetic_count', 0)
    operational = descriptive.get('operational_count', 0)
    mixed = descriptive.get('is_mixed', False)
    if mixed:
        source_note = (
            f'This dataset contains {synthetic} synthetic and {operational} operational '
            'reservation rows. Synthetic patterns are not observed campus behavior; '
            'validate any proposed action against operational records.'
        )
    elif synthetic:
        source_note = (
            f'This dataset contains {synthetic} synthetic reservation rows and does not '
            'represent actual DSSC historical behavior.'
        )
    elif operational:
        source_note = (
            f'These recommendations use {operational} operational reservation rows; '
            'they describe recorded activity only.'
        )
    else:
        source_note = 'No reservation records are available.'

    if total == 0:
        return {
            'recommendations': [],
            'status': 'no_data',
            'message': 'Recommendations are unavailable because there is no reservation history.',
            'source_note': source_note,
        }
    if total < 10:
        return {
            'recommendations': [],
            'status': 'insufficient_data',
            'message': (
                f'Recommendations are suppressed: only {total} reservation row(s) are '
                'available; at least 10 are required for these threshold checks.'
            ),
            'source_note': source_note,
        }

    recommendations = _build_recommendations(descriptive, diagnostic, predictive)
    if recommendations:
        message = f'{len(recommendations)} recommendation(s) met evidence thresholds.'
        status = 'recommendations'
    else:
        message = 'No recommendation thresholds were met by the current analytics.'
        status = 'no_triggered_rules'
    return {
        'recommendations': recommendations,
        'status': status,
        'message': message,
        'source_note': source_note,
    }


def _build_recommendations(descriptive, diagnostic, predictive):
    recommendations = []
    total = descriptive.get('total_reservations', 0)
    if total < 10:
        return recommendations

    facility_rows = descriptive.get('facility_utilization', [])
    utilization_by_name = {
        row['facility_name']: row for row in facility_rows if row.get('facility_name')
    }
    popular = [
        row for row in descriptive.get('most_requested_facilities', [])
        if row.get('reservation_count', 0) > 0
    ]
    top = popular[0] if popular else None
    concentration = diagnostic.get('concentration', {})

    if top:
        facility_name = top['facility_name']
        share = top.get('share_percent') or 0
        facility_utilization = utilization_by_name.get(facility_name, {})
        utilization = facility_utilization.get('scheduled_hour_utilization_percent', 0)
        confirmed_count = facility_utilization.get('confirmed_reservation_count', 0)
        concentrated = concentration.get('label') == 'Concentrated'
        if top.get('reservation_count', 0) >= 5 and (concentrated or utilization >= 25):
            priority = 'HIGH' if share >= 60 and utilization >= 30 else 'MEDIUM'
            evidence = (
                f'{top["reservation_count"]}/{total} reservation rows at {facility_name} '
                f'({share:.1f}% share); scheduled-hour utilization {utilization:.1f}% '
                f'({facility_utilization.get("confirmed_hours", 0):.1f}/'
                f'{facility_utilization.get("available_hours", 0):.1f} operating hours; '
                f'{confirmed_count} confirmed reservations).'
            )
            recommendations.append(_recommendation(
                priority,
                f'Demand is concentrated at {facility_name}',
                evidence,
                (
                    f'{concentration.get("label", "Concentrated")} request distribution and '
                    f'{share:.1f}% share identify {facility_name} as the largest recorded '
                    'request destination. Scheduled-hour utilization is booked time, not occupancy.'
                ),
                (
                    'Review upcoming assignments for this facility and offer the listed '
                    'lower-utilization rooms when their schedules and capacities fit.'
                ),
                'May distribute bookings across existing facilities and reduce scheduling pressure.',
                facility_name,
            ))

        underused = [
            row for row in facility_rows
            if row.get('facility_name') != facility_name
            and row.get('scheduled_hour_utilization_percent', 0) < 10
        ]
        if (
            top.get('reservation_count', 0) >= 5
            and (share >= 40 or concentrated)
            and underused
        ):
            alternatives = underused[:3]
            alt_text = ', '.join(
                f'{row["facility_name"]} ({row["scheduled_hour_utilization_percent"]:.1f}%)'
                for row in alternatives
            )
            recommendations.append(_recommendation(
                'MEDIUM',
                'Review overflow options at lower-utilization facilities',
                (
                    f'{facility_name}: {top["reservation_count"]}/{total} requests '
                    f'({share:.1f}% share); lower-utilization alternatives: {alt_text}.'
                ),
                (
                    'A high request share at the leading facility coexists with recorded '
                    'scheduled-hour utilization below 10% at the named alternatives. '
                    'Utilization is not physical occupancy or proof that a room is suitable.'
                ),
                'Check availability, capacity and facility requirements before suggesting these alternatives to requesters.',
                'Could use existing room capacity more evenly when alternatives are suitable.',
                f'{facility_name} and {", ".join(row["facility_name"] for row in alternatives)}',
            ))

    pending = diagnostic.get('pending', {})
    pending_count = descriptive.get('pending_count', 0) + descriptive.get('appeal_count', 0)
    stale = pending.get('stale_7_days', 0)
    upcoming = pending.get('upcoming', 0)
    past_due = pending.get('past_due', 0)
    if pending_count >= 10 or stale or past_due or upcoming >= 5:
        priority = 'HIGH' if past_due or stale >= 5 or pending_count >= 20 else 'MEDIUM'
        mean_age = pending.get('mean_age_days')
        evidence = (
            f'{pending_count} pending and appeal requests; {stale} are at least 7 days old; '
            f'{upcoming} have upcoming dates; {past_due} have past dates; '
            f'mean age {mean_age if mean_age is not None else "unavailable"} days '
            'for rows with usable creation dates.'
        )
        recommendations.append(_recommendation(
            priority,
            'Triage unresolved pending and appeal requests',
            evidence,
            (
                'The counts show unresolved requests, including those at least 7 days old '
                'or attached to past dates. They do not establish why a decision is pending.'
            ),
            'Review stale and past-dated rows first, then resolve each request or appeal under the normal review policy.',
            'May reduce unresolved queue time and clarify which dated requests still need action.',
            'Pending/appeal queue',
        ))

    for items, label in (
        (diagnostic.get('rejection_by_facility', []), 'facility'),
        (diagnostic.get('rejection_by_lead', []), 'lead-time bucket'),
    ):
        eligible = [
            item for item in items
            if item.get('denominator', 0) >= 10
            and item.get('count', 0) >= 3
            and item.get('rate_percent') is not None
            and item['rate_percent'] >= 25
        ]
        if not eligible:
            continue
        hotspot = max(eligible, key=lambda item: (item['rate_percent'], item['count'], item['key']))
        priority = (
            'HIGH'
            if hotspot['rate_percent'] >= 40 and hotspot['count'] >= 5
            else 'MEDIUM'
        )
        recommendations.append(_recommendation(
            priority,
            f'Elevated rejection rate in {hotspot["key"]}',
            (
                f'{hotspot["key"]}: {hotspot["count"]}/{hotspot["denominator"]} reviewed '
                f'requests rejected ({hotspot["rate_percent"]:.1f}%).'
            ),
            (
                f'This {label} meets the rejection threshold; the rate alone does not '
                'identify the reason for rejection.'
            ),
            'Review recorded rejection reasons and request completeness for this group; offer suitable alternatives where policy allows.',
            'May identify preventable intake issues without assuming a cause from the rate alone.',
            f'{label.title()}: {hotspot["key"]}',
        ))

    cancellation_hotspots = [
        item for item in diagnostic.get('cancellation_by_facility', [])
        if item.get('denominator', 0) >= 10
        and item.get('count', 0) >= 3
        and item.get('rate_percent') is not None
        and item['rate_percent'] >= 25
    ]
    if cancellation_hotspots:
        hotspot = max(
            cancellation_hotspots,
            key=lambda item: (item['rate_percent'], item['count'], item['key']),
        )
        priority = (
            'HIGH'
            if hotspot['rate_percent'] >= 40 and hotspot['count'] >= 5
            else 'MEDIUM'
        )
        recommendations.append(_recommendation(
            priority,
            f'Elevated cancellation rate at {hotspot["key"]}',
            (
                f'{hotspot["key"]}: {hotspot["count"]}/{hotspot["denominator"]} reservation '
                f'rows cancelled ({hotspot["rate_percent"]:.1f}%).'
            ),
            'The observed cancellation share meets the review threshold; the counts do not establish why reservations were cancelled.',
            'Review cancellation records and existing notice procedures for this facility before changing policy.',
            'May help administrators identify whether a targeted process review is warranted.',
            hotspot['key'],
        ))

    maintenance = diagnostic.get('maintenance', {})
    peak = diagnostic.get('peak', {})
    if (
        maintenance.get('available')
        and maintenance.get('scheduled_total', 0) > 0
        and (
            maintenance.get('scheduled_on_peak_weekday', 0) > 0
            or maintenance.get('peak_hour_overlaps', 0) > 0
        )
    ):
        weekday_names = descriptive.get('weekday_names', [])
        quiet_weekday_index = descriptive.get('quiet_weekday')
        quiet_weekday = (
            weekday_names[quiet_weekday_index]
            if isinstance(quiet_weekday_index, int) and quiet_weekday_index < len(weekday_names)
            else None
        )
        quiet_hour = descriptive.get('quiet_hour')
        quiet_window = (
            f'{quiet_weekday} around {quiet_hour:02d}:00'
            if quiet_weekday and isinstance(quiet_hour, int)
            else 'an observed lower-demand weekday/hour'
        )
        recommendations.append(_recommendation(
            'MEDIUM',
            'Review scheduled maintenance against observed booking peaks',
            (
                f'{maintenance["scheduled_total"]} scheduled maintenance records; '
                f'{maintenance.get("scheduled_on_peak_weekday", 0)} on the peak weekday; '
                f'{maintenance.get("peak_hour_overlaps", 0)} overlap the peak start hour '
                f'({peak.get("weekday") or "unknown"} {peak.get("hour") or "unknown"}).'
            ),
            (
                'The stored maintenance windows overlap a high-volume weekday or hour. '
                'This is a time-window association, not proof of a booking conflict or equipment condition.'
            ),
            f'Review the affected maintenance schedules and, when feasible, move them to {quiet_window}.',
            'May reduce overlap between recorded maintenance windows and busy booking periods.',
            'Stored scheduled maintenance windows',
        ))

    forecast_signals = []
    for days in (30, 90):
        comparison = predictive.get(f'comparison_{days}_day')
        if not comparison or comparison.get('projected_count') is None:
            continue
        historical = comparison.get('historical_count', 0)
        change = comparison.get('change_percent')
        projected = comparison['projected_count']
        if (change is not None and change >= 20) or (historical == 0 and projected >= 5):
            forecast_signals.append((days, comparison))
    if (
        not forecast_signals
        and predictive.get('direction') == 'Increasing'
        and predictive.get('forecast_30_day') is not None
    ):
        forecast_signals.append((30, None))
    if forecast_signals:
        days, comparison = max(
            forecast_signals,
            key=lambda item: (
                item[1].get('change_percent', 0) if item[1] else 0,
                item[0],
            ),
        )
        reliability = predictive.get('reliability', 'Low')
        model_label = {
            'historical_mean': 'Historical average',
            'linear_trend': 'Linear trend',
            'seasonal_naive_lag4': 'Seasonal pattern',
            'insufficient_data': 'Not enough history',
        }.get(predictive.get('selected_model'), 'Selected forecast method')
        projected = (
            comparison.get('projected_count') if comparison
            else predictive.get(f'forecast_{days}_day')
        )
        historical = comparison.get('historical_count') if comparison else None
        change = comparison.get('change_percent') if comparison else None
        if reliability == 'Low':
            priority = 'LOW'
            action = (
                'Validate the projection against incoming operational reservations and review it again after more holdout history; do not commit resources based on this forecast.'
            )
            explanation = (
                'The selected model has Low holdout reliability. This is a monitoring signal only, not support for a capacity commitment.'
            )
            impact = 'Encourages validation while limiting decisions based on an unreliable projection.'
        else:
            priority = (
                'HIGH'
                if reliability == 'High' and change is not None and change >= 50
                else 'MEDIUM'
            )
            action = (
                'Review near-term room schedules and prepare reversible alternatives; verify actual operational demand before committing additional capacity.'
            )
            explanation = (
                f'The {days}-day projection exceeds the comparable historical period and '
                f'the model is rated {reliability}. Forecasts remain estimates, not guaranteed demand.'
                if comparison
                else f'The fitted direction is increasing and reliability is {reliability}; validate against new bookings before making capacity changes.'
            )
            impact = 'May help administrators prepare scheduling options in proportion to measured forecast reliability.'
        if comparison:
            evidence = (
                f'{days}-day projection {projected} vs prior {days}-day count {historical}'
                f'{f" ({change:+.1f}%)" if change is not None else " (percentage change unavailable because the historical count is zero)"}; '
                f'forecast method {model_label}, reliability {reliability}, '
                f'holdout MAE {predictive.get("mae")}, baseline MAE {predictive.get("baseline_mae")}.'
            )
        else:
            evidence = (
                f'Direction {predictive.get("direction")}; {days}-day projection {projected}; '
                f'forecast method {model_label}, reliability {reliability}, '
                f'holdout MAE {predictive.get("mae")}, baseline MAE {predictive.get("baseline_mae")}.'
            )
        recommendations.append(_recommendation(
            priority,
            f'Prepare for projected demand over the next {days} days',
            evidence,
            explanation,
            action,
            impact,
            f'Next {days} days',
        ))

    priority_order = {'HIGH': 0, 'MEDIUM': 1, 'LOW': 2}
    return sorted(
        recommendations,
        key=lambda rec: (
            priority_order[rec['priority']],
            rec['target'].casefold(),
            rec['issue'].casefold(),
        ),
    )[:6]
