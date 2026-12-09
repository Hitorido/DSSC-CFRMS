"""
Append-only synthetic reservations to reach exactly 5,000 total rows.

Safeguards:
- Never updates or deletes existing reservations.
- Inserts only is_synthetic=True rows with a unique purpose fingerprint.
- Validates each batch before bulk_create.
- Resumable: existing SYN5000#NNNN# purposes are skipped.
- Confirms MySQL/Aiven (never SQLite) before writing.
"""

from __future__ import annotations

import random
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django.db.models import Case, DateTimeField, When
from django.utils import timezone

TARGET_TOTAL = 5000
PURPOSE_PREFIX = 'SYN5000#'
PURPOSE_RE = re.compile(r'^SYN5000#(\d{4})#')
BATCH_SIZE = 200
TZ = ZoneInfo('Asia/Manila')
_LOCAL_HOSTS = {'127.0.0.1', 'localhost', '::1', ''}

_MONTHLY_WEIGHTS = {
    1: 7, 2: 8, 3: 6, 4: 4, 5: 5,
    6: 2, 7: 2, 8: 9, 9: 8, 10: 5, 11: 7, 12: 3,
}
_TIME_SLOTS = [
    (7, 0, 60), (7, 30, 90),
    (8, 0, 60), (8, 0, 90),
    (9, 0, 60), (9, 0, 120),
    (10, 0, 60), (10, 0, 90),
    (11, 0, 60),
    (12, 0, 60),
    (13, 0, 60), (13, 0, 120),
    (14, 0, 60), (14, 0, 90),
    (15, 0, 60), (15, 0, 90),
    (16, 0, 60),
    (17, 0, 60),
    (18, 0, 90),
]
_PURPOSES_BY_TYPE = {
    'Computer Laboratory': [
        'BSIT Network Administration Lab',
        'Computer Programming Laboratory Class',
        'Web Development Workshop',
        'Database Management Practical Exam',
        'IT Capstone Project Defense',
        'Software Engineering Lab Session',
    ],
    'Classroom': [
        'BSED Methods of Teaching Lecture',
        'Business Administration Case Study',
        'Nursing Theory Review Session',
        'General Education Lecture',
        'Psychology Research Presentation',
        'Engineering Mathematics Class',
    ],
    'Conference Room': [
        'Faculty Senate Meeting',
        'Department Curriculum Review',
        'Student Council Executive Meeting',
        'Research Colloquium',
        'Faculty Development Workshop',
        'College Accreditation Planning',
    ],
    'Auditorium': [
        'College Recognition Ceremony',
        'Department General Assembly',
        'Career Fair Orientation',
        'Seminar on Campus Leadership',
        'Alumni Homecoming Program',
        'Institutional Convocation',
    ],
    'Laboratory': [
        'Nursing Skills Demonstration',
        'Science Research Experiment',
        'Chemistry Laboratory Practical',
        'Biology Field Specimen Analysis',
        'Engineering Design Experiment',
        'Medical Technology Practicum',
    ],
    'Gymnasium': [
        'NSTP Physical Training Activity',
        'Intramural Sports Event',
        'Physical Education Class',
        'College Foundation Day Program',
        'Student Leadership Retreat',
        'Campus-wide Sports Festival',
    ],
}
_DEFAULT_PURPOSES = [
    'Academic Activity',
    'Department Event',
    'Student Organization Meeting',
    'College Program',
    'Institutional activity',
]
_REJECTION_REASONS = [
    'Facility reserved for institutional accreditation activity.',
    'Overlapping event already approved by administration.',
    'Facility under preventive maintenance on requested date.',
    'Insufficient lead time; request submitted too close to event.',
    'Required supporting documents not submitted with request.',
    'Requesting department has outstanding facility obligations.',
    'Event conflicts with DSSC academic calendar activity.',
    'Capacity requirements exceed available facility space.',
]


def _fingerprint(index: int) -> str:
    return f'{PURPOSE_PREFIX}{index:04d}#'


class Command(BaseCommand):
    help = 'Append synthetic reservations on Aiven until exactly 5,000 total rows exist.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', default=False)

    def handle(self, *args, **options):
        from django.contrib.auth import get_user_model
        from facilities.models import Facility, FacilityMaintenance
        from reservations.models import Reservation

        User = get_user_model()
        dry_run = options['dry_run']
        alias = self._require_aiven_default()

        total = Reservation.objects.using(alias).count()
        synthetic = Reservation.objects.using(alias).filter(is_synthetic=True).count()
        operational_qs = Reservation.objects.using(alias).filter(is_synthetic=False)
        operational = operational_qs.count()
        ops_snapshot = self._snapshot_operational(operational_qs)

        self.stdout.write(f'Pre-insert totals: total={total} synthetic={synthetic} operational={operational}')
        if ops_snapshot:
            self.stdout.write(
                f'Operational snapshot pk={ops_snapshot["pk"]} '
                f'status={ops_snapshot["status"]} updated_at={ops_snapshot["updated_at"]}'
            )

        if total > TARGET_TOTAL:
            raise CommandError(f'Refused: total {total} already exceeds {TARGET_TOTAL}.')
        if total == TARGET_TOTAL:
            self.stdout.write(self.style.SUCCESS('Already at 5,000 reservations. Nothing to insert.'))
            self._verify(alias, ops_snapshot)
            return

        needed = TARGET_TOTAL - total
        claimed = self._claimed_indices(alias)
        self.stdout.write(f'Need {needed} new synthetic rows. Already claimed fingerprints: {len(claimed)}')

        requesters = list(User.objects.using(alias).filter(role=User.Role.REQUESTER, is_active=True))
        reviewers = list(User.objects.using(alias).filter(role__in=[User.Role.ADMIN, User.Role.STAFF, User.Role.FACULTY], is_active=True))
        facilities = list(Facility.objects.using(alias).filter(status=Facility.Status.AVAILABLE).select_related('facility_type'))
        if not requesters:
            raise CommandError('No REQUESTER users available as FKs.')
        if not reviewers:
            raise CommandError('No reviewer users available as FKs.')
        if not facilities:
            raise CommandError('No AVAILABLE facilities available as FKs.')

        tracker = self._build_tracker(alias)
        today = timezone.localdate()
        window_start = today - timedelta(days=365)
        window_end = today + timedelta(days=14)

        if dry_run:
            self.stdout.write(self.style.WARNING(
                f'DRY RUN: would insert {needed} synthetic reservations into HOST={settings.DATABASES[alias]["HOST"]} '
                f'NAME={settings.DATABASES[alias]["NAME"]} window={window_start}..{window_end}'
            ))
            return

        inserted = 0
        index = 1
        batch = []
        ts_data = []
        attempts = 0
        max_attempts = needed * 40

        while inserted < needed:
            if attempts >= max_attempts:
                raise CommandError(
                    f'Stopped after {max_attempts} attempts; inserted {inserted}/{needed}. '
                    'Not enough conflict-free slots.'
                )
            attempts += 1
            while index in claimed:
                index += 1
            if index > 9999:
                raise CommandError('Fingerprint index space exhausted.')

            rng = random.Random(42 + index * 17 + attempts)
            record, timestamps = self._make_record(
                rng=rng,
                index=index,
                requesters=requesters,
                reviewers=reviewers,
                facilities=facilities,
                tracker=tracker,
                today=today,
                window_start=window_start,
                window_end=window_end,
            )
            if record is None:
                continue

            batch.append(record)
            ts_data.append(timestamps)
            claimed.add(index)
            index += 1
            inserted += 1

            if len(batch) >= BATCH_SIZE or inserted == needed:
                current = Reservation.objects.using(alias).count()
                remaining_room = TARGET_TOTAL - current
                if remaining_room <= 0:
                    self.stdout.write('Target already reached before this batch. Stopping.')
                    return
                if len(batch) > remaining_room:
                    batch = batch[:remaining_room]
                    ts_data = ts_data[:remaining_room]
                self._validate_batch(batch, requesters, reviewers, facilities, tracker)
                with transaction.atomic(using=alias):
                    self._flush_batch(alias, batch, ts_data)
                after = Reservation.objects.using(alias).count()
                self.stdout.write(f'  batch committed: total now {after} (inserted this run {inserted}/{needed})')
                if after > TARGET_TOTAL:
                    raise CommandError(f'Stopped: total {after} exceeded {TARGET_TOTAL}.')
                if after == TARGET_TOTAL:
                    break
                batch = []
                ts_data = []

        self._verify(alias, ops_snapshot)

    def _require_aiven_default(self) -> str:
        db = settings.DATABASES.get('default') or {}
        engine = db.get('ENGINE') or ''
        host = str(db.get('HOST') or '').strip()
        name = str(db.get('NAME') or '').strip()
        port = db.get('PORT')
        self.stdout.write('Confirmed write target (credentials not printed):')
        self.stdout.write(f'  ENGINE={engine}')
        self.stdout.write(f'  HOST={host}')
        self.stdout.write(f'  NAME={name}')
        self.stdout.write(f'  PORT={port}')
        if 'sqlite' in engine.lower():
            raise CommandError('Refused: default database is SQLite. Aiven MySQL is required.')
        if 'mysql' not in engine.lower():
            raise CommandError(f'Refused: expected MySQL engine, got {engine}.')
        if not host or host in _LOCAL_HOSTS:
            raise CommandError(f'Refused: HOST "{host}" is not a remote Aiven host.')
        if 'aiven' not in host.lower():
            raise CommandError(f'Refused: HOST "{host}" does not look like Aiven.')
        if not name:
            raise CommandError('Refused: database NAME is empty.')
        connections['default'].ensure_connection()
        vendor = connections['default'].vendor
        if vendor != 'mysql':
            raise CommandError(f'Refused: live vendor is {vendor}, not mysql.')
        return 'default'

    def _snapshot_operational(self, qs):
        row = qs.values(
            'pk', 'status', 'purpose', 'reservation_date', 'start_time', 'end_time',
            'facility_id', 'requested_by_id', 'updated_at', 'created_at',
        ).first()
        return row

    def _claimed_indices(self, alias):
        from reservations.models import Reservation
        claimed = set()
        purposes = (
            Reservation.objects.using(alias)
            .filter(is_synthetic=True, purpose__startswith=PURPOSE_PREFIX)
            .values_list('purpose', flat=True)
        )
        for purpose in purposes:
            match = PURPOSE_RE.match(purpose)
            if match:
                claimed.add(int(match.group(1)))
        return claimed

    def _build_tracker(self, alias):
        from facilities.models import FacilityMaintenance
        from reservations.models import Reservation
        tracker = {}
        blocking = Reservation.objects.using(alias).filter(
            status__in=Reservation.BLOCKING_STATUSES,
        ).values_list('facility_id', 'reservation_date', 'start_time', 'end_time')
        for facility_id, res_date, start_t, end_t in blocking:
            tracker.setdefault((facility_id, res_date), []).append((start_t, end_t))
        scheduled = FacilityMaintenance.objects.using(alias).filter(
            status=FacilityMaintenance.Status.SCHEDULED,
        ).values_list('facility_id', 'maintenance_date', 'start_time', 'end_time')
        for facility_id, maint_date, start_t, end_t in scheduled:
            tracker.setdefault((facility_id, maint_date), []).append((start_t, end_t))
        return tracker

    def _slot_free(self, facility_id, res_date, start_t, end_t, tracker):
        for busy_start, busy_end in tracker.get((facility_id, res_date), []):
            if start_t < busy_end and end_t > busy_start:
                return False
        return True

    def _claim(self, facility_id, res_date, start_t, end_t, tracker):
        tracker.setdefault((facility_id, res_date), []).append((start_t, end_t))

    def _sample_date(self, rng, window_start, window_end):
        span = (window_end - window_start).days
        for _ in range(40):
            candidate = window_start + timedelta(days=rng.randint(0, span))
            if candidate.weekday() == 6:
                continue
            if rng.random() <= (_MONTHLY_WEIGHTS.get(candidate.month, 5) / 9.0):
                return candidate
        candidate = window_start + timedelta(days=rng.randint(0, span))
        while candidate.weekday() == 6:
            candidate -= timedelta(days=1)
        return candidate

    def _sample_slot(self, rng):
        hour, minute, duration = rng.choice(_TIME_SLOTS)
        start_t = time(hour, minute)
        end_dt = datetime.combine(date.today(), start_t) + timedelta(minutes=duration)
        return start_t, end_dt.time()

    def _make_record(self, rng, index, requesters, reviewers, facilities, tracker, today, window_start, window_end):
        from reservations.models import Reservation

        res_date = self._sample_date(rng, window_start, window_end)
        facility = rng.choice(facilities)
        start_t, end_t = self._sample_slot(rng)
        if end_t <= start_t:
            return None, None

        is_future = res_date > today
        is_past = res_date < today
        roll = rng.random()
        if is_future:
            if roll < 0.55:
                status = Reservation.Status.APPROVED
            elif roll < 0.85:
                status = Reservation.Status.PENDING
            else:
                status = Reservation.Status.REJECTED
        elif is_past:
            if roll < 0.42:
                status = Reservation.Status.COMPLETED
            elif roll < 0.58:
                status = Reservation.Status.APPROVED
            elif roll < 0.73:
                status = Reservation.Status.REJECTED
            elif roll < 0.90:
                status = Reservation.Status.CANCELLED
            else:
                status = Reservation.Status.PENDING
        else:
            status = Reservation.Status.APPROVED if roll < 0.7 else Reservation.Status.PENDING

        if status in Reservation.BLOCKING_STATUSES:
            if not self._slot_free(facility.id, res_date, start_t, end_t, tracker):
                return None, None

        ftype = facility.facility_type.name if facility.facility_type_id else ''
        purpose_text = rng.choice(_PURPOSES_BY_TYPE.get(ftype, _DEFAULT_PURPOSES))
        purpose = f'{_fingerprint(index)} {purpose_text}'
        if len(purpose) > 255:
            purpose = purpose[:255]

        requester = rng.choice(requesters)
        reviewer = None
        reviewed_at = None
        completed_by = None
        completed_at = None
        rejection_reason = ''

        created_at = datetime.combine(res_date - timedelta(days=rng.randint(1, 10)), time(rng.randint(8, 16), rng.choice([0, 15, 30, 45])), tzinfo=TZ)
        if created_at.date() >= res_date:
            created_at = datetime.combine(res_date, time(7, 0), tzinfo=TZ) - timedelta(hours=6)

        if status in (Reservation.Status.APPROVED, Reservation.Status.REJECTED, Reservation.Status.COMPLETED):
            reviewer = rng.choice(reviewers)
            reviewed_at = created_at + timedelta(hours=rng.randint(2, 48))
        if status == Reservation.Status.REJECTED:
            rejection_reason = rng.choice(_REJECTION_REASONS)
        if status == Reservation.Status.COMPLETED:
            completed_by = reviewer
            completed_at = datetime.combine(res_date, end_t, tzinfo=TZ) + timedelta(minutes=rng.randint(5, 90))

        updated_at = completed_at or reviewed_at or created_at

        record = Reservation(
            requested_by=requester,
            facility=facility,
            purpose=purpose,
            reservation_date=res_date,
            start_time=start_t,
            end_time=end_t,
            status=status,
            reviewed_by=reviewer,
            reviewed_at=reviewed_at,
            rejection_reason=rejection_reason,
            completed_by=completed_by,
            completed_at=completed_at,
            appeal_count=0,
            is_synthetic=True,
            created_at=created_at,
            updated_at=updated_at,
        )
        if status in Reservation.BLOCKING_STATUSES:
            self._claim(facility.id, res_date, start_t, end_t, tracker)
        return record, (created_at, updated_at)

    def _validate_batch(self, batch, requesters, reviewers, facilities, tracker):
        from reservations.models import Reservation

        requester_ids = {u.id for u in requesters}
        reviewer_ids = {u.id for u in reviewers}
        facility_ids = {f.id for f in facilities}
        seen_purposes = set()
        blocking_seen = {}

        for i, record in enumerate(batch):
            if not record.is_synthetic:
                raise CommandError(f'Batch[{i}]: is_synthetic must be True.')
            if not record.purpose or not PURPOSE_RE.match(record.purpose):
                raise CommandError(f'Batch[{i}]: missing SYN5000 fingerprint.')
            if record.purpose in seen_purposes:
                raise CommandError(f'Batch[{i}]: duplicate purpose in batch.')
            seen_purposes.add(record.purpose)
            if record.end_time <= record.start_time:
                raise CommandError(f'Batch[{i}]: end_time must be after start_time.')
            if record.requested_by_id not in requester_ids:
                raise CommandError(f'Batch[{i}]: invalid requester FK.')
            if record.facility_id not in facility_ids:
                raise CommandError(f'Batch[{i}]: invalid facility FK.')
            if record.status not in {s.value for s in Reservation.Status}:
                raise CommandError(f'Batch[{i}]: invalid status {record.status}.')
            if record.status == Reservation.Status.REJECTED and not record.rejection_reason:
                raise CommandError(f'Batch[{i}]: REJECTED without reason.')
            if record.status in (Reservation.Status.APPROVED, Reservation.Status.REJECTED, Reservation.Status.COMPLETED):
                if record.reviewed_by_id not in reviewer_ids or record.reviewed_at is None:
                    raise CommandError(f'Batch[{i}]: reviewed fields required.')
            if record.status == Reservation.Status.COMPLETED:
                if record.completed_by_id is None or record.completed_at is None:
                    raise CommandError(f'Batch[{i}]: COMPLETED requires completed_by/at.')
            if record.appeal_count != 0:
                raise CommandError(f'Batch[{i}]: appeal_count must be 0.')
            if record.status in Reservation.BLOCKING_STATUSES:
                key = (record.facility_id, record.reservation_date)
                for busy_start, busy_end in list(tracker.get(key, [])) + blocking_seen.get(key, []):
                    if record.start_time < busy_end and record.end_time > busy_start:
                        # tracker already contains this record's own claim; ignore exact self match once
                        continue
                overlaps = 0
                for busy_start, busy_end in tracker.get(key, []):
                    if record.start_time < busy_end and record.end_time > busy_start:
                        overlaps += 1
                if overlaps > 1:
                    raise CommandError(f'Batch[{i}]: blocking overlap for facility {record.facility_id} on {record.reservation_date}.')

    def _flush_batch(self, alias, batch, ts_data):
        from reservations.models import Reservation

        n = len(batch)
        Reservation.objects.using(alias).bulk_create(batch, batch_size=n)
        with connections[alias].cursor() as cursor:
            cursor.execute('SELECT LAST_INSERT_ID()')
            first_pk = cursor.fetchone()[0]
        if not first_pk:
            raise CommandError('LAST_INSERT_ID() returned empty after bulk_create.')
        pks = list(range(first_pk, first_pk + n))
        inserted = list(
            Reservation.objects.using(alias).filter(pk__in=pks, is_synthetic=True).order_by('pk')
        )
        if len(inserted) != n:
            raise CommandError(
                f'PK backfill mismatch: expected {n} synthetic rows in {pks[0]}-{pks[-1]}, found {len(inserted)}.'
            )
        for row, expected in zip(inserted, batch):
            if row.purpose != expected.purpose:
                raise CommandError('Inserted purpose does not match batch; refusing timestamp backfill.')
        Reservation.objects.using(alias).filter(pk__in=pks, is_synthetic=True).update(
            created_at=Case(
                *[When(pk=pk, then=ts_data[i][0]) for i, pk in enumerate(pks)],
                output_field=DateTimeField(),
            ),
            updated_at=Case(
                *[When(pk=pk, then=ts_data[i][1]) for i, pk in enumerate(pks)],
                output_field=DateTimeField(),
            ),
        )

    def _verify(self, alias, ops_snapshot):
        from django.db.models import Count, Min, Max
        from reservations.models import Reservation

        total = Reservation.objects.using(alias).count()
        synthetic = Reservation.objects.using(alias).filter(is_synthetic=True).count()
        operational = Reservation.objects.using(alias).filter(is_synthetic=False).count()
        self.stdout.write(f'Verify totals: total={total} synthetic={synthetic} operational={operational}')
        if total != TARGET_TOTAL or synthetic != TARGET_TOTAL - 1 or operational != 1:
            raise CommandError('Verification failed: expected 5000 / 4999 / 1.')

        statuses = list(Reservation.objects.using(alias).values('status').annotate(c=Count('id')).order_by('status'))
        self.stdout.write(f'Status distribution: {statuses}')
        if any(row['c'] <= 0 for row in statuses):
            raise CommandError('Verification failed: empty status bucket.')
        required = {
            Reservation.Status.APPROVED,
            Reservation.Status.COMPLETED,
            Reservation.Status.PENDING,
            Reservation.Status.REJECTED,
            Reservation.Status.CANCELLED,
        }
        present = {row['status'] for row in statuses}
        missing = required - present
        if missing:
            raise CommandError(f'Verification failed: missing statuses {missing}.')

        bounds = Reservation.objects.using(alias).filter(is_synthetic=True).aggregate(
            mn=Min('reservation_date'), mx=Max('reservation_date')
        )
        self.stdout.write(f'Synthetic date coverage: {bounds["mn"]} .. {bounds["mx"]}')
        if not bounds['mn'] or (timezone.localdate() - bounds['mn']).days < 300:
            raise CommandError('Verification failed: historical coverage is under ~12 months.')

        fingerprints = list(
            Reservation.objects.using(alias)
            .filter(purpose__startswith=PURPOSE_PREFIX)
            .values_list('purpose', flat=True)
        )
        parsed = []
        for purpose in fingerprints:
            match = PURPOSE_RE.match(purpose)
            if match:
                parsed.append(match.group(1))
        if len(parsed) != len(set(parsed)):
            raise CommandError('Verification failed: duplicate SYN5000 fingerprints.')

        current_ops = Reservation.objects.using(alias).filter(is_synthetic=False).values(
            'pk', 'status', 'purpose', 'reservation_date', 'start_time', 'end_time',
            'facility_id', 'requested_by_id', 'updated_at', 'created_at',
        ).first()
        if not ops_snapshot or not current_ops:
            raise CommandError('Verification failed: operational reservation missing.')
        for key in ops_snapshot:
            if str(ops_snapshot[key]) != str(current_ops[key]):
                raise CommandError(f'Verification failed: operational field {key} changed.')

        self.stdout.write(self.style.SUCCESS('Verification passed: 5000 total, 4999 synthetic, 1 operational unchanged.'))
