from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from analytics.dashboard import compute_descriptive_analytics
from facilities.models import Facility, FacilityMaintenance, FacilityType
from reservations.models import Reservation

TZ = ZoneInfo('Asia/Manila')


class DescriptiveAnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = date(2026, 12, 9)
        cls.requester = User.objects.create_user(
            username='desc_req', email='desc_req@test.com', password='x',
            role=User.Role.REQUESTER,
        )
        cls.ftype = FacilityType.objects.create(name='Classroom')
        cls.gym = Facility.objects.create(
            name='Gym South', location='Campus', capacity=100,
            facility_type=cls.ftype, status=Facility.Status.AVAILABLE,
        )
        cls.lab = Facility.objects.create(
            name='ComLab 101', location='IT Bldg', capacity=40,
            facility_type=cls.ftype, status=Facility.Status.AVAILABLE,
        )
        cls.empty_room = Facility.objects.create(
            name='Quiet Seminar Room', location='Admin', capacity=12,
            facility_type=cls.ftype, status=Facility.Status.AVAILABLE,
        )
        created = datetime(2026, 11, 1, 9, 0, tzinfo=TZ)
        rows = [
            Reservation(
                requested_by=cls.requester, facility=cls.gym, purpose='Event A',
                reservation_date=cls.today, start_time=time(9, 0), end_time=time(11, 0),
                status=Reservation.Status.APPROVED, is_synthetic=True,
                created_at=created, updated_at=created,
            ),
            Reservation(
                requested_by=cls.requester, facility=cls.gym, purpose='Event B',
                reservation_date=cls.today - timedelta(days=3), start_time=time(14, 0), end_time=time(16, 0),
                status=Reservation.Status.COMPLETED, is_synthetic=True,
                created_at=created, updated_at=created,
            ),
            Reservation(
                requested_by=cls.requester, facility=cls.lab, purpose='Event C',
                reservation_date=cls.today + timedelta(days=2), start_time=time(9, 0), end_time=time(10, 0),
                status=Reservation.Status.PENDING, is_synthetic=False,
                created_at=created, updated_at=created,
            ),
            Reservation(
                requested_by=cls.requester, facility=cls.lab, purpose='Event D',
                reservation_date=cls.today - timedelta(days=1), start_time=time(8, 0), end_time=time(9, 0),
                status=Reservation.Status.REJECTED, is_synthetic=True,
                created_at=created, updated_at=created,
            ),
            Reservation(
                requested_by=cls.requester, facility=cls.lab, purpose='Event E',
                reservation_date=cls.today - timedelta(days=20), start_time=time(10, 0), end_time=time(11, 0),
                status=Reservation.Status.CANCELLED, is_synthetic=True,
                created_at=created, updated_at=created,
            ),
            Reservation(
                requested_by=cls.requester, facility=cls.gym, purpose='Event F',
                reservation_date=cls.today + timedelta(days=5), start_time=time(13, 0), end_time=time(14, 0),
                status=Reservation.Status.APPEAL, is_synthetic=True,
                created_at=created, updated_at=created,
            ),
        ]
        Reservation.objects.bulk_create(rows)
        FacilityMaintenance.objects.create(
            facility=cls.gym,
            title='HVAC check',
            maintenance_date=cls.today + timedelta(days=1),
            start_time=time(6, 0),
            end_time=time(7, 0),
            status=FacilityMaintenance.Status.SCHEDULED,
            created_by=cls.requester,
        )

    def test_counts_and_rate_denominators(self):
        result = compute_descriptive_analytics(self.today)
        self.assertEqual(result['total_reservations'], 6)
        self.assertEqual(result['approved_count'], 1)
        self.assertEqual(result['completed_count'], 1)
        self.assertEqual(result['pending_count'], 1)
        self.assertEqual(result['rejected_count'], 1)
        self.assertEqual(result['cancelled_count'], 1)
        self.assertEqual(result['appeal_count'], 1)
        self.assertEqual(result['synthetic_count'], 5)
        self.assertEqual(result['operational_count'], 1)
        self.assertTrue(result['is_mixed'])
        reviewed = 1 + 1 + 1 + 1
        self.assertEqual(result['reviewed_count'], reviewed)
        self.assertEqual(result['approval_rate_percent'], round(2 / reviewed * 100, 1))
        self.assertEqual(result['rejection_rate_percent'], round(1 / reviewed * 100, 1))
        self.assertEqual(result['cancellation_rate_percent'], round(1 / 6 * 100, 1))
        self.assertIn('all reviewed requests', result['rate_notes']['approval'])
        self.assertIn('all requests', result['rate_notes']['cancellation'])

    def test_facility_demand_uses_readable_names_and_share(self):
        result = compute_descriptive_analytics(self.today)
        most = result['most_requested_facilities']
        names = [row['facility_name'] for row in most]
        self.assertIn('Gym South', names)
        self.assertIn('Quiet Seminar Room', names)
        gym = next(row for row in most if row['facility_name'] == 'Gym South')
        self.assertEqual(gym['reservation_count'], 3)
        self.assertEqual(gym['share_percent'], round(3 / 6 * 100, 1))
        least = result['least_requested_facilities']
        self.assertEqual(least[0]['facility_name'], 'Quiet Seminar Room')
        self.assertEqual(least[0]['reservation_count'], 0)

    def test_lead_time_excludes_invalid_and_reports_summary(self):
        result = compute_descriptive_analytics(self.today)
        lead = result['lead_time']
        self.assertGreater(lead['valid_count'], 0)
        self.assertIsNotNone(lead['mean_days'])
        self.assertGreaterEqual(lead['min_days'], 0)
        self.assertIn('date requested', lead['note'])
        self.assertIn('booking date', lead['note'])

    def test_utilization_is_not_occupancy_and_uses_operating_hours(self):
        result = compute_descriptive_analytics(self.today)
        self.assertIn('not headcount occupancy', result['utilization_note'].lower())
        self.assertIn('07:00', result['utilization_note'])
        for row in result['facility_utilization']:
            self.assertIn('scheduled_hour_utilization_percent', row)
            self.assertGreater(row['available_hours'], 0)

    def test_maintenance_uses_existing_records_only(self):
        result = compute_descriptive_analytics(self.today)
        maint = result['maintenance']
        self.assertEqual(maint['scheduled'], 1)
        self.assertEqual(maint['total'], 1)
        names = [row['facility_name'] for row in maint['facilities_with_records']]
        self.assertIn('Gym South', names)

    def test_trends_group_by_reservation_date(self):
        result = compute_descriptive_analytics(self.today)
        self.assertTrue(result['monthly_volume'])
        self.assertTrue(result['peak_weekdays'])
        self.assertTrue(result['peak_hours'])
        self.assertEqual(result['daily_comparison']['recent_14_days'], 3)
        self.assertEqual(result['daily_comparison']['prior_14_days'], 1)

    def test_empty_dataset_zero_division_safe(self):
        Reservation.objects.all().delete()
        FacilityMaintenance.objects.all().delete()
        result = compute_descriptive_analytics(self.today)
        self.assertEqual(result['total_reservations'], 0)
        self.assertEqual(result['approval_rate_percent'], 0.0)
        self.assertEqual(result['rejection_rate_percent'], 0.0)
        self.assertEqual(result['cancellation_rate_percent'], 0.0)
        self.assertEqual(result['lead_time']['valid_count'], 0)
        self.assertEqual(result['lead_time']['mean_days'], None)
        self.assertFalse(result['is_mixed'])
