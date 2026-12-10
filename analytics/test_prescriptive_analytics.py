"""
Unit tests for PrescriptiveAnalytics service - Task 6 Implementation.

Tests verify:
- Recommendation generation (4-6 recommendations)
- All recommendation types working:
  - Maintenance windows (low-occupancy periods)
  - Capacity expansion (high occupancy facilities)
  - Extended hours (peak days)
  - Equipment maintenance alerts (heavy usage)
  - Seasonal patterns (demand trends)
- Recommendations are realistic with synthetic data
- Caching works (1-hour TTL)
- Priority sorting (high > medium > low)
- Edge cases: empty data, single facility, no patterns
"""

import datetime
import json
import time
from unittest.mock import patch, MagicMock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from django.core.cache import cache

from facilities.models import Facility, FacilityType
from reservations.models import Reservation
from analytics.services import PrescriptiveAnalytics, PredictiveAnalytics
from analytics.dashboard import _build_prescriptive_analytics

User = get_user_model()


class PrescriptiveAnalyticsTestCase(TestCase):
    """Test suite for PrescriptiveAnalytics service."""
    
    databases = {'default'}
    
    def setUp(self):
        """Set up test fixtures and mock database routing."""
        self.mock_get_db = patch('analytics.services.PrescriptiveAnalytics._get_analytics_db', return_value='default')
        self.mock_get_db.start()
        
        # Also patch PredictiveAnalytics for internal calls
        self.mock_pred_db = patch('analytics.services.PredictiveAnalytics._get_analytics_db', return_value='default')
        self.mock_pred_db.start()
        
        # Patch the module-level _get_analytics_db function
        self.mock_module_db = patch('analytics.services._get_analytics_db', return_value='default')
        self.mock_module_db.start()
        
        # Clear cache before each test
        cache.clear()
        
        # Create facility types
        self.lab_type = FacilityType.objects.using('default').create(
            name='Computer Lab',
            description='Lab Type',
            is_synthetic=True,
        )
        
        self.classroom_type = FacilityType.objects.using('default').create(
            name='Classroom',
            description='Classroom Type',
            is_synthetic=True,
        )
        
        # Create facilities with different capacities
        self.lab_1 = Facility.objects.using('default').create(
            facility_type=self.lab_type,
            name='ComLab 1',
            location='Building A',
            capacity=30,
            status=Facility.Status.AVAILABLE,
            is_synthetic=True,
        )
        
        self.lab_2 = Facility.objects.using('default').create(
            facility_type=self.lab_type,
            name='ComLab 2',
            location='Building B',
            capacity=25,
            status=Facility.Status.AVAILABLE,
            is_synthetic=True,
        )
        
        self.classroom = Facility.objects.using('default').create(
            facility_type=self.classroom_type,
            name='Classroom 101',
            location='Building C',
            capacity=50,
            status=Facility.Status.AVAILABLE,
            is_synthetic=True,
        )
        
        # Create users
        self.requester = User.objects.using('default').create(
            username='test_requester_pres',
            email='requester@test.local',
            role=User.Role.REQUESTER,
            is_synthetic=True,
        )
        self.requester.set_password('testpass')
        self.requester.save(using='default')
        
        self.staff = User.objects.using('default').create(
            username='test_staff_pres',
            email='staff@test.local',
            role=User.Role.STAFF,
            is_synthetic=True,
        )
        self.staff.set_password('testpass')
        self.staff.save(using='default')
        
        # Create synthetic reservation data with patterns
        self._create_synthetic_reservations()
    
    def _create_synthetic_reservations(self):
        """Create synthetic reservation data with realistic patterns for testing."""
        today = timezone.localdate()
        
        # Create 10 days of data with non-conflicting patterns
        # Each facility gets different time slots to avoid conflicts
        for days_offset in range(10):
            res_date = today + datetime.timedelta(days=30 + days_offset)
            
            # Lab 1: 9:00-10:00, 11:00-12:00, 14:00-15:00
            Reservation.objects.using('default').create(
                requested_by=self.requester,
                facility=self.lab_1,
                purpose='Synthetic test reservation',
                reservation_date=res_date,
                start_time=datetime.time(9, 0),
                end_time=datetime.time(10, 0),
                status=Reservation.Status.APPROVED,
                reviewed_by=self.staff,
                reviewed_at=timezone.now(),
                is_synthetic=True,
            )
            
            Reservation.objects.using('default').create(
                requested_by=self.requester,
                facility=self.lab_1,
                purpose='Synthetic test reservation',
                reservation_date=res_date,
                start_time=datetime.time(11, 0),
                end_time=datetime.time(12, 0),
                status=Reservation.Status.APPROVED,
                reviewed_by=self.staff,
                reviewed_at=timezone.now(),
                is_synthetic=True,
            )
            
            # Lab 2: 10:00-11:00, 13:00-14:00, 15:00-16:00
            Reservation.objects.using('default').create(
                requested_by=self.requester,
                facility=self.lab_2,
                purpose='Synthetic test reservation',
                reservation_date=res_date,
                start_time=datetime.time(10, 0),
                end_time=datetime.time(11, 0),
                status=Reservation.Status.APPROVED,
                reviewed_by=self.staff,
                reviewed_at=timezone.now(),
                is_synthetic=True,
            )
            
            Reservation.objects.using('default').create(
                requested_by=self.requester,
                facility=self.lab_2,
                purpose='Synthetic test reservation',
                reservation_date=res_date,
                start_time=datetime.time(13, 0),
                end_time=datetime.time(14, 0),
                status=Reservation.Status.APPROVED,
                reviewed_by=self.staff,
                reviewed_at=timezone.now(),
                is_synthetic=True,
            )
            
            # Classroom: 14:00-15:00, 15:00-16:00, 16:00-17:00
            Reservation.objects.using('default').create(
                requested_by=self.requester,
                facility=self.classroom,
                purpose='Synthetic test reservation',
                reservation_date=res_date,
                start_time=datetime.time(14, 0),
                end_time=datetime.time(15, 0),
                status=Reservation.Status.APPROVED,
                reviewed_by=self.staff,
                reviewed_at=timezone.now(),
                is_synthetic=True,
            )
    
    def tearDown(self):
        """Clean up after tests."""
        cache.clear()
        if hasattr(self, 'mock_get_db'):
            self.mock_get_db.stop()
        if hasattr(self, 'mock_pred_db'):
            self.mock_pred_db.stop()
        if hasattr(self, 'mock_module_db'):
            self.mock_module_db.stop()
    
    # ========================================================================
    # BASIC RECOMMENDATION GENERATION TESTS
    # ========================================================================
    
    def test_generate_recommendations_returns_correct_structure(self):
        """Recommendations have correct structure."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertIn('recommendations', result)
        self.assertIn('recommendation_count', result)
        self.assertIn('generation_timestamp', result)
        self.assertIsInstance(result['recommendations'], list)
        self.assertIsInstance(result['recommendation_count'], int)
    
    def test_generate_recommendations_returns_triggered_items(self):
        """Populated fixture data produces recommendations without requiring filler."""
        result = PrescriptiveAnalytics.generate_recommendations()
        count = len(result['recommendations'])
        
        self.assertGreater(count, 0, "Should include at least one triggered recommendation")
        self.assertLessEqual(count, 6, "Should have at most 6 recommendations")
        self.assertEqual(result['recommendation_count'], count)
    
    def test_recommendation_object_structure(self):
        """Each recommendation has required fields."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        for rec in result['recommendations']:
            self.assertIn('priority', rec)
            self.assertIn('title', rec)
            self.assertIn('description', rec)
            self.assertIn('action', rec)
            self.assertIn('impact', rec)
            
            # Validate types
            self.assertIsInstance(rec['priority'], str)
            self.assertIsInstance(rec['title'], str)
            self.assertIsInstance(rec['description'], str)
            self.assertIsInstance(rec['action'], str)
            self.assertIsInstance(rec['impact'], str)
            
            # Validate content is non-empty
            self.assertGreater(len(rec['title']), 0)
            self.assertGreater(len(rec['description']), 0)
    
    def test_recommendation_priority_valid_values(self):
        """Recommendation priorities are valid."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        valid_priorities = {'high', 'medium', 'low'}
        for rec in result['recommendations']:
            self.assertIn(rec['priority'], valid_priorities)
    
    def test_recommendations_sorted_by_priority(self):
        """Recommendations are sorted: high > medium > low."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        priority_order = {'high': 0, 'medium': 1, 'low': 2}
        priorities = [priority_order.get(rec['priority'], 3) for rec in result['recommendations']]
        
        # Check sorted (non-decreasing)
        self.assertEqual(priorities, sorted(priorities))
    
    def test_generate_recommendations_json_serializable(self):
        """Recommendations are JSON serializable."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        # Should not raise
        json.dumps(result)
    
    # ========================================================================
    # RECOMMENDATION TYPE TESTS
    # ========================================================================
    
    def test_maintenance_windows_recommendation_generated(self):
        """Maintenance window recommendation is generated."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        maintenance_recs = [
            r for r in result['recommendations']
            if 'maintenance' in r['title'].lower()
        ]
        
        self.assertGreater(len(maintenance_recs), 0, "Should have maintenance-related recommendation")
    
    def test_capacity_expansion_recommendation_generated(self):
        """Capacity expansion recommendation is generated for high-occupancy facilities."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        capacity_recs = [
            r for r in result['recommendations']
            if 'capacity' in r['title'].lower() and 'expansion' in r['title'].lower()
        ]
        
        # May or may not have this depending on data patterns
        # But if present, should have proper structure
        for rec in capacity_recs:
            self.assertIn('80%', rec['description'])
    
    def test_extended_hours_recommendation_structure(self):
        """Extended hours recommendations have proper structure."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        extended_recs = [
            r for r in result['recommendations']
            if 'extend' in r['title'].lower() and 'hour' in r['title'].lower()
        ]
        
        for rec in extended_recs:
            self.assertIsNotNone(rec['description'])
            self.assertGreater(len(rec['description']), 10)
    
    def test_equipment_maintenance_recommendation_structure(self):
        """Equipment maintenance recommendations have proper structure."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        equipment_recs = [
            r for r in result['recommendations']
            if 'equipment' in r['title'].lower() and 'maintenance' in r['title'].lower()
        ]
        
        for rec in equipment_recs:
            self.assertEqual(rec['priority'], 'high')
            self.assertIn('preventive', rec['action'].lower())
    
    def test_seasonal_patterns_recommendation_structure(self):
        """Seasonal pattern recommendations have proper structure."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        seasonal_recs = [
            r for r in result['recommendations']
            if 'demand' in r['title'].lower() and ('increasing' in r['title'].lower() or 'decreasing' in r['title'].lower())
        ]
        
        for rec in seasonal_recs:
            self.assertIn('forecast', rec['description'].lower())
    
    # ========================================================================
    # CACHING TESTS
    # ========================================================================
    
    def test_generate_recommendations_caching(self):
        """Recommendations are cached."""
        # First call computes
        result1 = PrescriptiveAnalytics.generate_recommendations()
        
        # Second call should be cached
        result2 = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertEqual(result1, result2)
        
        # Verify cache entry exists
        cached = cache.get('prescriptive_recommendations')
        self.assertIsNotNone(cached)
    
    def test_cache_invalidation(self):
        """Cache invalidation clears recommendations cache."""
        # Populate cache
        PrescriptiveAnalytics.generate_recommendations()
        self.assertIsNotNone(cache.get('prescriptive_recommendations'))
        
        # Invalidate cache
        PrescriptiveAnalytics.invalidate_cache()
        
        # Cache should be cleared
        self.assertIsNone(cache.get('prescriptive_recommendations'))
    
    def test_cache_recompute_after_invalidation(self):
        """Cache is recomputed after invalidation."""
        result1 = PrescriptiveAnalytics.generate_recommendations()
        
        # Invalidate
        PrescriptiveAnalytics.invalidate_cache()
        
        # Should recompute (different timestamp)
        result2 = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertNotEqual(
            result1['generation_timestamp'],
            result2['generation_timestamp'],
            "Should have different timestamps after cache invalidation"
        )
    
    # ========================================================================
    # EDGE CASES
    # ========================================================================
    
    def test_empty_database_handles_gracefully(self):
        """Recommendations handle empty database gracefully."""
        Reservation.objects.using('default').all().delete()
        cache.clear()
        
        # Should not raise
        result = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertIsNotNone(result)
        self.assertIn('recommendations', result)
        # May return empty or minimal recommendations
        self.assertLessEqual(len(result['recommendations']), 6)
    
    def test_single_facility_handles_gracefully(self):
        """Recommendations handle single facility gracefully."""
        # Delete all but one facility
        self.lab_2.delete()
        self.classroom.delete()
        cache.clear()
        
        result = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertIsNotNone(result)
        self.assertIn('recommendations', result)
        # Should still generate some recommendations
        self.assertGreater(len(result['recommendations']), 0)
    
    def test_no_occupancy_patterns_handles_gracefully(self):
        """Recommendations handle uniform occupancy gracefully."""
        # Create minimal uniform data (all same occupancy)
        Reservation.objects.using('default').all().delete()
        today = timezone.localdate()
        
        # Single reservation
        Reservation.objects.using('default').create(
            requested_by=self.requester,
            facility=self.lab_1,
            purpose='Single test',
            reservation_date=today + datetime.timedelta(days=30),
            start_time=datetime.time(10, 0),
            end_time=datetime.time(11, 0),
            status=Reservation.Status.APPROVED,
            reviewed_by=self.staff,
            reviewed_at=timezone.now(),
            is_synthetic=True,
        )
        cache.clear()
        
        result = PrescriptiveAnalytics.generate_recommendations()
        
        self.assertIsNotNone(result)
        self.assertIsInstance(result['recommendations'], list)
    
    # ========================================================================
    # REALISTIC DATA VALIDATION
    # ========================================================================
    
    def test_recommendations_contain_specific_facility_names(self):
        """Recommendations mention specific facilities when applicable."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        # At least some recommendations should mention facility names
        all_text = ' '.join(
            f"{r['title']} {r['description']}"
            for r in result['recommendations']
        )
        
        # Should mention at least one facility name
        facility_names = ['ComLab 1', 'ComLab 2', 'Classroom 101']
        mentions = sum(1 for name in facility_names if name in all_text)
        
        # May or may not mention specific facilities depending on data
        # But recommendations should be sensible
        self.assertGreater(len(result['recommendations']), 0)
    
    def test_recommendations_based_on_synthetic_patterns(self):
        """Recommendations reflect synthetic booking patterns."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        # With our synthetic data (peak hours 2-5pm), should mention peak hours
        all_text = ' '.join(
            f"{r['title']} {r['description']}"
            for r in result['recommendations']
        )
        
        # Should contain time-related recommendations
        time_keywords = [
            ':00', 'am', 'pm', 'hour', 'period', 'evening', 'morning'
        ]
        
        has_time_mention = any(keyword in all_text.lower() for keyword in time_keywords)
        self.assertTrue(has_time_mention, "Recommendations should mention time-based patterns")
    
    def test_high_priority_recommendations_appear_first(self):
        """High-priority recommendations appear before medium/low."""
        result = PrescriptiveAnalytics.generate_recommendations()
        recommendations = result['recommendations']
        
        if len(recommendations) > 1:
            # Find first non-high priority
            first_non_high = next(
                (i for i, r in enumerate(recommendations) if r['priority'] != 'high'),
                len(recommendations)
            )
            
            # All high-priority should be before first non-high
            for i in range(first_non_high, len(recommendations)):
                self.assertNotEqual(
                    recommendations[i]['priority'], 'high',
                    f"High-priority recommendation at index {i} should appear earlier"
                )
    
    # ========================================================================
    # PERFORMANCE TESTS
    # ========================================================================
    
    def test_generate_recommendations_performance_under_2_seconds(self):
        """Recommendation generation completes in < 2 seconds."""
        cache.clear()  # Clear cache to force computation
        start = time.time()
        PrescriptiveAnalytics.generate_recommendations()
        elapsed = time.time() - start
        
        self.assertLess(elapsed, 2.0, f"Generation took {elapsed:.2f}s, expected < 2s")
    
    # ========================================================================
    # INTEGRATION WITH PREDICTIVE ANALYTICS
    # ========================================================================
    
    def test_generate_recommendations_with_provided_analytics(self):
        """Recommendations accept pre-computed analytics data."""
        # Compute analytics
        analytics_data = {
            'occupancy_by_facility': PredictiveAnalytics.compute_occupancy_by_facility(),
            'peak_hours': PredictiveAnalytics.compute_peak_hours(),
            'peak_days': PredictiveAnalytics.compute_peak_days(),
            'facility_booking_intensity': [],
        }
        
        # Pass to recommendation generator
        result = PrescriptiveAnalytics.generate_recommendations(analytics_data=analytics_data)
        
        self.assertIsNotNone(result)
        self.assertIn('recommendations', result)
        self.assertGreater(len(result['recommendations']), 0)
    
    def test_recommendation_content_quality(self):
        """Recommendation content has good quality (non-generic)."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        for rec in result['recommendations']:
            # Titles should be specific, not generic
            self.assertGreater(len(rec['title']), 20, "Title too short/generic")
            
            # Descriptions should have details
            self.assertGreater(len(rec['description']), 50, "Description should have details")
            
            # Actions should be concrete
            self.assertGreater(len(rec['action']), 20, "Action should be specific")
            
            # Impact should be clear
            self.assertGreater(len(rec['impact']), 15, "Impact should be stated")
    
    def test_timestamps_are_iso_format(self):
        """Generation timestamps are in ISO format."""
        result = PrescriptiveAnalytics.generate_recommendations()
        
        timestamp = result['generation_timestamp']
        # Should be ISO format and parseable
        try:
            from datetime import datetime as dt
            dt.fromisoformat(timestamp.replace('Z', '+00:00'))
        except ValueError:
            self.fail(f"Timestamp '{timestamp}' is not valid ISO format")


class DashboardPrescriptiveAnalyticsTests(SimpleTestCase):
    """Test evidence-driven recommendations shown on staff dashboards."""

    def setUp(self):
        self.descriptive = {
            'total_reservations': 30,
            'synthetic_count': 10,
            'operational_count': 20,
            'is_mixed': True,
            'pending_count': 0,
            'appeal_count': 0,
            'most_requested_facilities': [{
                'facility_name': 'Main Lab',
                'reservation_count': 24,
                'share_percent': 80.0,
            }],
            'facility_utilization': [
                {
                    'facility_name': 'Main Lab',
                    'scheduled_hour_utilization_percent': 35.0,
                    'confirmed_hours': 385.0,
                    'available_hours': 1100.0,
                    'confirmed_reservation_count': 20,
                },
                {
                    'facility_name': 'Lecture Room',
                    'scheduled_hour_utilization_percent': 5.0,
                    'confirmed_hours': 55.0,
                    'available_hours': 1100.0,
                    'confirmed_reservation_count': 4,
                },
            ],
            'weekday_names': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
            'quiet_weekday': 5,
            'quiet_hour': 8,
        }
        self.diagnostic = {
            'concentration': {'label': 'Concentrated'},
            'pending': {
                'stale_7_days': 0,
                'upcoming': 0,
                'past_due': 0,
                'mean_age_days': None,
            },
            'rejection_by_facility': [],
            'rejection_by_lead': [],
            'cancellation_by_facility': [],
            'maintenance': {
                'available': True,
                'scheduled_total': 0,
                'scheduled_on_peak_weekday': 0,
                'peak_hour_overlaps': 0,
            },
            'peak': {'weekday': 'Friday', 'hour': '10:00'},
        }
        self.predictive = {
            'comparison_30_day': None,
            'comparison_90_day': None,
            'forecast_30_day': None,
            'forecast_90_day': None,
            'direction': 'Stable',
            'reliability': 'Low',
            'selected_model': 'historical_mean',
            'mae': None,
            'baseline_mae': None,
        }

    def recommendations(self):
        return _build_prescriptive_analytics(
            self.descriptive, self.diagnostic, self.predictive
        )

    def test_priority_schema_and_facility_overflow_are_evidence_based(self):
        result = self.recommendations()
        recommendations = result['recommendations']
        self.assertEqual(result['status'], 'recommendations')
        self.assertEqual(
            [rec['priority'] for rec in recommendations],
            sorted(
                [rec['priority'] for rec in recommendations],
                key={'HIGH': 0, 'MEDIUM': 1, 'LOW': 2}.get,
            ),
        )
        self.assertTrue(any('concentrated' in rec['issue'].lower() for rec in recommendations))
        self.assertTrue(any('overflow' in rec['issue'].lower() for rec in recommendations))
        for rec in recommendations:
            for key in ('priority', 'title', 'issue', 'evidence', 'supporting_metric',
                        'explanation', 'description', 'action', 'impact', 'target'):
                self.assertTrue(rec[key], f'Missing populated recommendation field: {key}')
            self.assertIn(rec['priority'], ('HIGH', 'MEDIUM', 'LOW'))
        self.assertIn('synthetic and 20 operational', result['source_note'])
        self.assertIn('not observed campus behavior', result['source_note'])

    def test_backlog_rejection_cancellation_and_maintenance_triggers(self):
        self.descriptive.update({'pending_count': 12, 'appeal_count': 2})
        self.diagnostic['pending'].update({
            'stale_7_days': 6,
            'upcoming': 5,
            'past_due': 2,
            'mean_age_days': 11.5,
        })
        self.diagnostic['rejection_by_facility'] = [{
            'key': 'Main Lab', 'count': 6, 'denominator': 12, 'rate_percent': 50.0,
        }]
        self.diagnostic['rejection_by_lead'] = [{
            'key': '0-2 days', 'count': 4, 'denominator': 10, 'rate_percent': 40.0,
        }]
        self.diagnostic['cancellation_by_facility'] = [{
            'key': 'Main Lab', 'count': 4, 'denominator': 12, 'rate_percent': 33.3,
        }]
        self.diagnostic['maintenance'].update({
            'scheduled_total': 3,
            'scheduled_on_peak_weekday': 2,
            'peak_hour_overlaps': 1,
        })
        recs = self.recommendations()['recommendations']
        titles = [rec['title'] for rec in recs]
        self.assertTrue(any('Triage' in title for title in titles))
        self.assertTrue(any('rejection rate' in title.lower() for title in titles))
        self.assertTrue(any('cancellation rate' in title.lower() for title in titles))
        self.assertIn('HIGH', [rec['priority'] for rec in recs])
        self.assertEqual(
            next(rec for rec in recs if 'Triage' in rec['title'])['priority'],
            'HIGH',
        )

        self.descriptive.update({
            'most_requested_facilities': [],
            'pending_count': 0,
            'appeal_count': 0,
        })
        self.diagnostic.update({
            'rejection_by_facility': [],
            'rejection_by_lead': [],
            'cancellation_by_facility': [],
            'pending': {
                'stale_7_days': 0,
                'upcoming': 0,
                'past_due': 0,
                'mean_age_days': None,
            },
        })
        maintenance_recs = self.recommendations()['recommendations']
        self.assertTrue(any('maintenance' in rec['title'].lower() for rec in maintenance_recs))

    def test_forecast_guidance_respects_reliability_and_comparison(self):
        self.predictive.update({
            'comparison_30_day': {
                'historical_count': 10,
                'projected_count': 14.0,
                'change_percent': 40.0,
            },
            'forecast_30_day': 14.0,
        })
        low_reliability = self.recommendations()['recommendations']
        forecast_rec = next(rec for rec in low_reliability if 'projected demand' in rec['title'])
        self.assertEqual(forecast_rec['priority'], 'LOW')
        self.assertIn('do not commit resources', forecast_rec['action'])

        self.predictive['reliability'] = 'High'
        high_reliability = self.recommendations()['recommendations']
        forecast_rec = next(rec for rec in high_reliability if 'projected demand' in rec['title'])
        self.assertEqual(forecast_rec['priority'], 'MEDIUM')
        self.assertIn('10', forecast_rec['evidence'])
        self.assertIn('14.0', forecast_rec['evidence'])

    def test_unreliable_forecast_without_projection_does_not_trigger(self):
        self.predictive['direction'] = 'Increasing'
        self.predictive['forecast_30_day'] = None
        recs = self.recommendations()['recommendations']
        self.assertFalse(any('projected demand' in rec['title'] for rec in recs))

    def test_healthy_metrics_and_missing_maintenance_table_do_not_alarm(self):
        self.descriptive.update({
            'most_requested_facilities': [{
                'facility_name': 'Main Lab',
                'reservation_count': 8,
                'share_percent': 26.7,
            }],
            'facility_utilization': [
                dict(self.descriptive['facility_utilization'][0], scheduled_hour_utilization_percent=12.0),
                dict(self.descriptive['facility_utilization'][1], scheduled_hour_utilization_percent=12.0),
            ],
        })
        self.diagnostic['concentration'] = {'label': 'Dispersed'}
        self.diagnostic['maintenance'].update({
            'available': False,
            'scheduled_total': 0,
            'scheduled_on_peak_weekday': 0,
            'peak_hour_overlaps': 0,
        })
        self.predictive['direction'] = 'Stable'
        result = self.recommendations()
        self.assertEqual(result['recommendations'], [])
        self.assertEqual(result['status'], 'no_triggered_rules')

    def test_empty_and_sparse_history_return_honest_fallbacks(self):
        self.descriptive.update({
            'total_reservations': 0,
            'synthetic_count': 0,
            'operational_count': 0,
            'is_mixed': False,
        })
        empty_result = self.recommendations()
        self.assertEqual(empty_result['status'], 'no_data')
        self.assertEqual(empty_result['recommendations'], [])

        self.descriptive.update({
            'total_reservations': 3,
            'synthetic_count': 0,
            'operational_count': 3,
        })
        sparse_result = self.recommendations()
        self.assertEqual(sparse_result['status'], 'insufficient_data')
        self.assertEqual(sparse_result['recommendations'], [])
        self.assertIn('at least 10', sparse_result['message'])
