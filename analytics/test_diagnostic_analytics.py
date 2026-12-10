from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase

from accounts.models import User
from analytics.dashboard import compute_diagnostic_analytics
from facilities.models import Facility, FacilityMaintenance, FacilityType
from reservations.models import Reservation

TZ = ZoneInfo('Asia/Manila')


class DiagnosticAnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = date(2026, 12, 9)
        cls.user = User.objects.create_user(
            username='diag_req', email='diag@test.com', password='x', role=User.Role.REQUESTER,
        )
        ftype = FacilityType.objects.create(name='Room')
        cls.busy = Facility.objects.create(
            name='Gym South', location='A', capacity=80, facility_type=ftype, status=Facility.Status.AVAILABLE,
        )
        cls.quiet = Facility.objects.create(
            name='Quiet Seminar Room', location='B', capacity=12, facility_type=ftype, status=Facility.Status.AVAILABLE,
        )
        created_recent = datetime(2026, 12, 8, 8, 0, tzinfo=TZ)
        created_old = datetime(2026, 11, 1, 8, 0, tzinfo=TZ)
        rows = [
            Reservation(requested_by=cls.user, facility=cls.busy, purpose='A', reservation_date=cls.today,
                        start_time=time(9, 0), end_time=time(10, 0), status=Reservation.Status.APPROVED,
                        is_synthetic=True, created_at=created_recent, updated_at=created_recent),
            Reservation(requested_by=cls.user, facility=cls.busy, purpose='B', reservation_date=cls.today,
                        start_time=time(9, 0), end_time=time(10, 30), status=Reservation.Status.REJECTED,
                        rejection_reason='Overlap', is_synthetic=True, created_at=created_recent, updated_at=created_recent),
            Reservation(requested_by=cls.user, facility=cls.busy, purpose='C', reservation_date=cls.today - timedelta(days=20),
                        start_time=time(14, 0), end_time=time(15, 0), status=Reservation.Status.CANCELLED,
                        is_synthetic=False, created_at=created_old, updated_at=created_old),
            Reservation(requested_by=cls.user, facility=cls.busy, purpose='D', reservation_date=cls.today + timedelta(days=2),
                        start_time=time(9, 0), end_time=time(11, 0), status=Reservation.Status.PENDING,
                        is_synthetic=True, created_at=created_old, updated_at=created_old),
        ]
        Reservation.objects.bulk_create(rows)
        Reservation.objects.filter(purpose='D').update(created_at=created_old)
        FacilityMaintenance.objects.create(
            facility=cls.quiet, title='Check', maintenance_date=cls.today,
            start_time=time(9, 0), end_time=time(11, 0),
            status=FacilityMaintenance.Status.SCHEDULED, created_by=cls.user,
        )

    def test_concentration_and_unused_facility(self):
        result = compute_diagnostic_analytics(self.today)
        self.assertEqual(result['concentration']['top_facility'], 'Gym South')
        self.assertEqual(result['concentration']['top_share_percent'], 100.0)
        self.assertIn('Quiet Seminar Room', result['concentration']['unused_facilities'])
        self.assertEqual(result['concentration']['label'], 'Concentrated')
        self.assertTrue(result['data_context'].startswith('mixed'))

    def test_peak_cell(self):
        result = compute_diagnostic_analytics(self.today)
        self.assertEqual(result['peak']['hour'], '09:00')
        self.assertGreaterEqual(result['peak']['cell_count'], 2)

    def test_rejection_lead_and_zero_denominator_safe(self):
        result = compute_diagnostic_analytics(self.today)
        gym = next(row for row in result['rejection_by_facility'] if row['key'] == 'Gym South')
        self.assertEqual(gym['count'], 1)
        self.assertIsNotNone(gym['rate_percent'])
        self.assertEqual(result['rejected_with_reason'], 1)
        for row in result['rejection_by_lead']:
            if row['denominator'] == 0:
                self.assertIsNone(row['rate_percent'])

    def test_pending_aging(self):
        result = compute_diagnostic_analytics(self.today)
        self.assertEqual(result['pending']['upcoming'], 1)
        self.assertEqual(result['pending']['past_due'], 0)
        self.assertGreaterEqual(result['pending']['stale_7_days'], 1)

    def test_window_delta_and_maintenance(self):
        result = compute_diagnostic_analytics(self.today)
        driver = result['window_delta']['by_facility'][0]
        self.assertEqual(driver['facility_name'], 'Gym South')
        self.assertEqual(result['maintenance']['scheduled_total'], 1)
        self.assertEqual(result['maintenance']['peak_hour_overlaps'], 1)

    def test_empty_dataset(self):
        Reservation.objects.all().delete()
        FacilityMaintenance.objects.all().delete()
        result = compute_diagnostic_analytics(self.today)
        self.assertEqual(result['data_context'], 'unknown_source')
        self.assertEqual(result['concentration']['label'], 'No data')
        self.assertEqual(result['pending']['count'], 0)
        self.assertEqual(result['maintenance']['scheduled_total'], 0)
