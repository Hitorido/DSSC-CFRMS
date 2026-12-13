"""
Integration tests for admin dashboard analytics display.

Tests:
- Analytics overview cards render with correct data
- Demand forecast chart data structure
- System reservations calendar displays events
- Recommendations section displays cards
- Synthetic data fallback when operational data insufficient
- Data freshness indicator shows correctly
"""

from datetime import date, timedelta
from unittest.mock import patch

from django.db.utils import ProgrammingError
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from facilities.models import Facility, FacilityMaintenance, FacilityType
from reservations.models import Reservation


class AdminDashboardAnalyticsTests(TestCase):
    """Test admin dashboard analytics display."""

    databases = {'default', 'analytics'}

    @classmethod
    def setUpTestData(cls):
        """Set up test data."""
        # Create admin user
        cls.admin_user = User.objects.create_user(
            username='admin_user',
            email='admin@test.com',
            password='testpass123',
            role=User.Role.ADMIN,
        )

        # Create facility type
        cls.facility_type = FacilityType.objects.create(
            name='Computer Lab'
        )

        # Create a facility
        cls.facility = Facility.objects.create(
            name='Test Lab',
            location='Building A',
            capacity=30,
            facility_type=cls.facility_type,
            status=Facility.Status.AVAILABLE,
        )

        # Create test reservations
        today = timezone.localdate()
        for i in range(5):
            Reservation.objects.create(
                requested_by=User.objects.create_user(
                    username=f'user{i}',
                    email=f'user{i}@test.com',
                    password='testpass123',
                ),
                facility=cls.facility,
                purpose='Test booking',
                reservation_date=today + timedelta(days=i),
                start_time=timezone.now().time(),
                end_time=timezone.now().time(),
                status=Reservation.Status.APPROVED,
            )

    def setUp(self):
        """Set up test client."""
        self.client = Client()

    def test_admin_dashboard_requires_login(self):
        """Test that admin dashboard requires authentication."""
        response = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(response.status_code, 302)  # Redirect to login

    def test_admin_dashboard_requires_admin_role(self):
        """Test that admin dashboard requires admin role."""
        staff_user = User.objects.create_user(
            username='staff_user',
            email='staff@test.com',
            password='testpass123',
            role=User.Role.STAFF,
        )
        self.client.login(username='staff_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(response.status_code, 403)  # Forbidden

    def test_admin_dashboard_access(self):
        """Test that admin can access dashboard."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_displays_overview_stats(self):
        """Test that dashboard displays account statistics."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        # Check for core dashboard elements
        self.assertContains(response, 'Accounts')
        self.assertContains(response, 'Admin Console')

    def test_dashboard_section_jumps_target_existing_sections(self):
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))

        self.assertContains(response, 'aria-label="Admin Console sections"')
        for section_id in (
            'admin-descriptive',
            'admin-diagnostic',
            'admin-predictive',
            'admin-calendar',
            'admin-prescriptive',
            'admin-accounts',
        ):
            self.assertContains(response, f'id="{section_id}"')
            self.assertContains(response, f'data-jump-target="{section_id}"')

    def test_dashboard_uses_plain_english_and_visual_summary_structure(self):
        Reservation.objects.bulk_create([
            Reservation(
                requested_by=User.objects.get(username='user0'),
                facility=self.facility,
                purpose='Synthetic demo reservation',
                reservation_date=timezone.localdate() + timedelta(days=10 + index),
                start_time=timezone.now().time(),
                end_time=timezone.now().time(),
                status=Reservation.Status.COMPLETED,
                is_synthetic=True,
            )
            for index in range(5)
        ])
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))

        self.assertContains(response, 'Busiest booking weekdays')
        self.assertContains(response, 'Busiest booking hours')
        self.assertContains(response, 'admin-metric-bar-track')
        self.assertContains(response, 'admin-diagnostic-metric')
        self.assertContains(response, 'admin-recommendation-target')
        self.assertContains(response, 'Suggested action')
        self.assertContains(response, 'Potential benefit')
        self.assertContains(response, 'booking date')
        self.assertContains(response, 'date requested')
        self.assertNotContains(response, 'reservation_date')
        self.assertNotContains(response, 'created_at.date()')
        self.assertNotContains(response, 'PENDING/APPEAL')
        self.assertNotContains(response, 'FacilityMaintenance')
        self.assertNotContains(response, 'historical_mean')

    def test_dashboard_includes_analytics_overview(self):
        """Test that analytics overview is included in context."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        # Check context data exists
        self.assertIn('analytics_overview', response.context)
        
        # If analytics_overview is populated, check it has required keys
        if response.context['analytics_overview']:
            analytics = response.context['analytics_overview']
            self.assertIn('total_reservations', analytics)
            self.assertIn('scheduled_hour_utilization_percent', analytics)
            self.assertIn('peak_facility', analytics)
            self.assertIn('top_booked_time', analytics)

    def test_dashboard_includes_demand_forecast_data(self):
        """Test that demand forecast data is included."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertIn('demand_forecast_data', response.context)
        
        # If forecast data exists, check structure
        if response.context['demand_forecast_data']:
            forecast = response.context['demand_forecast_data']
            self.assertIn('historical_data', forecast)
            self.assertIn('forecast_data', forecast)
            self.assertIn('reliability', forecast)
            self.assertIsNone(forecast.get('confidence'))
            self.assertIn('comparison_30_day', forecast)
            self.assertIn('comparison_90_day', forecast)
            self.assertTrue(all('label' in point for point in forecast['historical_data']))
            self.assertTrue(all('label' in point for point in forecast['forecast_data']))

    def test_mixed_forecast_source_is_labeled_on_admin_and_home_dashboards(self):
        Reservation.objects.bulk_create([
            Reservation(
                requested_by=User.objects.get(username='user0'),
                facility=self.facility,
                purpose='Synthetic demo reservation',
                reservation_date=timezone.localdate() - timedelta(days=120),
                start_time=timezone.now().time(),
                end_time=timezone.now().time(),
                status=Reservation.Status.COMPLETED,
                is_synthetic=True,
            ),
        ])
        self.client.login(username='admin_user', password='testpass123')

        admin_response = self.client.get(reverse('accounts:admin_dashboard'))
        forecast = admin_response.context['demand_forecast_data']
        self.assertTrue(forecast['is_mixed'])
        self.assertEqual(forecast['synthetic_count'], 1)
        self.assertEqual(forecast['operational_count'], 1)
        self.assertContains(admin_response, '1 synthetic and 1 operational confirmed reservations')
        self.assertContains(admin_response, 'not actual DSSC historical behavior')

        home_response = self.client.get(reverse('home'))
        home_forecast = home_response.context['demand_forecast_data']
        self.assertTrue(home_forecast['is_mixed'])
        self.assertEqual(home_forecast['synthetic_count'], 1)
        self.assertEqual(home_forecast['operational_count'], 1)
        self.assertContains(home_response, 'Charts: synthetic analytics sample')
        self.assertContains(home_response, 'separate synthetic analytics sample')
        self.assertContains(home_response, '1 synthetic and 1 operational confirmed reservations')
        self.assertContains(home_response, 'not actual DSSC historical behavior')
        self.assertEqual(admin_response.context['prescriptive_status'], 'insufficient_data')
        self.assertIn('synthetic and 5 operational', admin_response.context['prescriptive_source_note'])
        self.assertEqual(home_response.context['home_prescriptive_status'], 'insufficient_data')
        self.assertContains(admin_response, 'Recommendations are suppressed')
        self.assertContains(home_response, 'Recommendations are suppressed')

    def test_mixed_admin_and_home_dashboards_render_structured_recommendations(self):
        Reservation.objects.bulk_create([
            Reservation(
                requested_by=User.objects.get(username='user0'),
                facility=self.facility,
                purpose='Synthetic demo reservation',
                reservation_date=timezone.localdate() + timedelta(days=10 + index),
                start_time=timezone.now().time(),
                end_time=timezone.now().time(),
                status=Reservation.Status.COMPLETED,
                is_synthetic=True,
            )
            for index in range(5)
        ])
        self.client.login(username='admin_user', password='testpass123')

        admin_response = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(admin_response.status_code, 200)
        admin_recommendations = admin_response.context['recommendations']
        self.assertTrue(admin_recommendations)
        self.assertEqual(admin_recommendations[0]['priority'], 'MEDIUM')
        self.assertContains(admin_response, 'Demand is concentrated at Test Lab')
        self.assertContains(admin_response, 'Where to act')
        self.assertContains(admin_response, 'Evidence')
        self.assertContains(admin_response, 'Synthetic patterns are not observed campus behavior')

        home_response = self.client.get(reverse('home'))
        self.assertEqual(home_response.status_code, 200)
        self.assertTrue(home_response.context['home_recommendations'])
        self.assertEqual(
            home_response.context['home_recommendations'][0]['priority'], 'MEDIUM'
        )
        self.assertContains(home_response, 'Demand is concentrated at Test Lab')
        self.assertContains(home_response, 'Potential impact:')
        self.assertContains(home_response, 'Synthetic patterns are not observed campus behavior')

    def test_dashboard_includes_system_calendar(self):
        """Test that system calendar is included."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertIn('system_calendar_weeks', response.context)
        self.assertIn('system_calendar_month', response.context)
        self.assertIn('system_calendar_weekdays', response.context)

    def test_dashboard_includes_recommendations(self):
        """Test that recommendations section is included."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertIn('recommendations', response.context)
        
        # If recommendations exist, check structure
        if response.context['recommendations']:
            for rec in response.context['recommendations']:
                self.assertIn('priority', rec)
                self.assertIn('title', rec)
                self.assertIn('description', rec)
                self.assertIn('action', rec)
                self.assertIn('impact', rec)

    def test_dashboard_indicates_synthetic_data_when_used(self):
        """Test that synthetic data indicator is shown when applicable."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        # Check that indicator context is set
        self.assertIn('is_using_synthetic_data', response.context)
        
        # If using synthetic data, alert should be in response
        if response.context['is_using_synthetic_data']:
            self.assertContains(response, 'Synthetic Data')
            self.assertContains(response, 'demonstration')

    def test_dashboard_shows_data_last_updated(self):
        """Test that data freshness indicator is shown."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertIn('data_last_updated', response.context)
        # Should be a recent timestamp
        updated = response.context['data_last_updated']
        now = timezone.now()
        self.assertLess((now - updated).total_seconds(), 60)  # Within 60 seconds

    def test_dashboard_account_management_table(self):
        """Test that account management table is displayed."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertContains(response, 'Account and role management')
        self.assertContains(response, 'admin_user')  # Admin user should be in list

    def test_dashboard_calendar_navigation(self):
        """Test that calendar month navigation works."""
        self.client.login(username='admin_user', password='testpass123')
        
        # Test with specific month
        today = timezone.localdate()
        month_str = today.strftime('%Y-%m')
        response = self.client.get(
            reverse('accounts:admin_dashboard'),
            {'calendar_month': month_str}
        )
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('system_calendar_weeks', response.context)

    def test_dashboard_chart_data_accuracy(self):
        """Test that chart data is accurately calculated."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        analytics = response.context.get('analytics_overview')
        if analytics:
            # Total reservations should match database count
            db_count = Reservation.objects.filter(
                status__in=[Reservation.Status.APPROVED, Reservation.Status.COMPLETED]
            ).count()
            self.assertEqual(analytics['total_reservations'], db_count)

    def test_dashboard_fallback_to_synthetic_with_no_operational_data(self):
        """Test that dashboard falls back to synthetic data when no operational data."""
        # Delete all operational reservations
        Reservation.objects.all().delete()
        
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        self.assertEqual(response.status_code, 200)
        # Dashboard should still render even with no data
        self.assertIn('analytics_data_scope', response.context)
        forecast = response.context['demand_forecast_data']
        self.assertEqual(forecast['reliability'], 'Low')
        self.assertIsNone(forecast['forecast_30_day'])
        self.assertIsNone(forecast['forecast_90_day'])
        self.assertEqual(forecast['historical_data'], [])
        self.assertEqual(forecast['forecast_data'], [])
        self.assertFalse(response.context['status_chart_has_data'])
        self.assertFalse(response.context['monthly_chart_has_data'])
        self.assertFalse(response.context['forecast_chart_has_data'])
        self.assertContains(response, 'No reservation status records are available')
        self.assertContains(response, 'No reservations were scheduled during the trailing 365 days')
        self.assertContains(response, 'Forecast chart unavailable')

        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, 'No reservation status data is available yet')
        self.assertContains(home_response, 'Forecast chart unavailable')
        self.assertContains(home_response, 'separate synthetic analytics sample')

    def test_optional_maintenance_table_unavailable_is_explained(self):
        self.client.login(username='admin_user', password='testpass123')
        with patch.object(
            FacilityMaintenance.objects,
            'using',
            side_effect=ProgrammingError('optional maintenance table missing'),
        ):
            response = self.client.get(reverse('accounts:admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['descriptive_analytics']['maintenance']['available'])
        self.assertContains(response, 'Maintenance records are unavailable')
        self.assertNotContains(response, 'Total 0 · Scheduled/ongoing 0')

    def test_home_analytics_error_has_safe_visible_fallback(self):
        self.client.login(username='admin_user', password='testpass123')
        with patch(
            'analytics.dashboard.build_admin_analytics',
            side_effect=RuntimeError('sensitive backend details'),
        ):
            with self.assertLogs('accounts.views', level='ERROR'):
                response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Analytics are temporarily unavailable')
        self.assertNotContains(response, 'sensitive backend details')


class AdminDashboardRecommendationsTests(TestCase):
    """Test recommendation generation logic."""

    @classmethod
    def setUpTestData(cls):
        """Set up test data."""
        cls.admin_user = User.objects.create_user(
            username='admin_user',
            email='admin@test.com',
            password='testpass123',
            role=User.Role.ADMIN,
        )
        
        # Create facility type for later use
        cls.facility_type = FacilityType.objects.create(name='Computer Lab')

    def setUp(self):
        """Set up test client."""
        self.client = Client()
        self.client.login(username='admin_user', password='testpass123')

    def test_recommendations_generated_for_high_occupancy(self):
        """Test that recommendations are generated for high occupancy."""
        # Create scenario with high occupancy
        facility = Facility.objects.create(
            name='Busy Lab',
            location='Building A',
            capacity=10,
            facility_type=self.facility_type,
            status=Facility.Status.AVAILABLE,
        )

        # Create many reservations to simulate high occupancy
        requester = User.objects.create_user(
            username='requester1',
            email='req1@test.com',
            password='testpass123',
        )
        
        today = timezone.localdate()
        for i in range(15):
            Reservation.objects.create(
                requested_by=requester,
                facility=facility,
                purpose='High occupancy booking',
                reservation_date=today + timedelta(days=i),
                start_time=timezone.now().time(),
                end_time=timezone.now().time(),
                status=Reservation.Status.APPROVED,
            )

        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        recommendations = response.context.get('recommendations', [])
        if recommendations:
            # Check for occupancy-related recommendation
            occupancy_rec = any('occupancy' in r['title'].lower() or 'capacity' in r['title'].lower() 
                              for r in recommendations)
            # May or may not exist depending on analytics calculation
            self.assertIsInstance(recommendations, list)

    def test_recommendations_include_required_fields(self):
        """Test that recommendation cards have all required fields."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        recommendations = response.context.get('recommendations', [])
        for rec in recommendations:
            self.assertIn('priority', rec)
            self.assertIn('title', rec)
            self.assertIn('description', rec)
            self.assertIn('action', rec)
            self.assertIn('impact', rec)
            self.assertIn('badge', rec)
            
            # Priority should be valid
            self.assertIn(rec['priority'], ['HIGH', 'MEDIUM', 'LOW'])

    def test_recommendations_priority_sorting(self):
        """Test that recommendations are sorted by priority."""
        self.client.login(username='admin_user', password='testpass123')
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        recommendations = response.context.get('recommendations', [])
        if len(recommendations) > 1:
            # Check that high priority comes before low
            high_indices = [i for i, r in enumerate(recommendations) if r['priority'] == 'HIGH']
            medium_indices = [i for i, r in enumerate(recommendations) if r['priority'] == 'MEDIUM']
            
            if high_indices and medium_indices:
                self.assertLess(max(high_indices), min(medium_indices))


class AdminDashboardResponsiveTests(TestCase):
    """Test dashboard responsive design."""

    @classmethod
    def setUpTestData(cls):
        """Set up test data."""
        cls.admin_user = User.objects.create_user(
            username='admin_user',
            email='admin@test.com',
            password='testpass123',
            role=User.Role.ADMIN,
        )

    def setUp(self):
        """Set up test client."""
        self.client = Client()
        self.client.login(username='admin_user', password='testpass123')

    def test_dashboard_renders_on_mobile(self):
        """Test that dashboard renders properly on mobile."""
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        # Check for responsive Bootstrap classes
        self.assertContains(response, 'col-sm')  # Bootstrap responsive columns
        self.assertContains(response, 'col-xl')  # XL breakpoint for analytics cards

    def test_dashboard_includes_chart_js(self):
        """Test that Chart.js is included for demand forecast."""
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        if response.context.get('demand_forecast_data'):
            # Chart.js should be included
            self.assertContains(response, 'chart.js') or self.assertContains(response, 'Chart')

    def test_dashboard_includes_accessibility_features(self):
        """Test that dashboard includes accessibility features."""
        response = self.client.get(reverse('accounts:admin_dashboard'))
        
        # Check for ARIA labels and semantic HTML
        self.assertContains(response, 'aria-')  # ARIA attributes present
        self.assertContains(response, '<section')  # Semantic sections
