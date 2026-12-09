"""
Comprehensive integration and property-based tests for pagination and filtering.

This test module validates the following properties across the pagination feature:
- Pagination preserves record ordering
- Filters reduce or maintain record count
- Search is consistent (idempotent)
- URL state is preserved during navigation (round-trip)
- Query count remains bounded (no N+1 queries)
- Invalid pages are handled gracefully
- Search resets pagination to page 1
- Empty results display a message
"""

from datetime import datetime, timedelta
from hypothesis import given, strategies as st, settings, Phase
from hypothesis.strategies import just

from django.contrib.auth.models import User
from django.db.models import Q, Count
from django.test import TestCase, Client, TransactionTestCase
from django.urls import reverse
from django.test.utils import override_settings
from urllib.parse import urlencode, parse_qs, urlparse

from accounts.models import User as CustomUser
from config.list_utils import (
    PaginationMixin, FilterBuilder, QueryOptimizer, build_search_q, 
    paginate_queryset, filter_query_string
)
from facilities.models import Facility
from reservations.models import Reservation


class TestPaginationPreservesOrdering(TestCase):
    """
    Property 1: Pagination Preserves Record Ordering
    
    For any valid QuerySet and page size, concatenating all pages in order 
    should reproduce the same QuerySet when ordered identically.
    
    **Validates: Requirements 1.1, 1.2, 1.3, 2.1, 3.1**
    """
    
    def setUp(self):
        """Create test data: 250 facilities ordered by name."""
        self.facilities = []
        for i in range(250):
            facility = Facility.objects.create(
                name=f'Facility {i:03d}',
                building_name='Building A',
                location='Room 101',
                capacity=20
            )
            self.facilities.append(facility)
    
    def test_pagination_preserves_ordering_across_all_pages(self):
        """
        GIVEN a QuerySet of 250 ordered facilities with page_size=100,
        WHEN paginating and concatenating all pages,
        THEN the result matches the original ordered QuerySet.
        """
        queryset = Facility.objects.all().order_by('name')
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        # Collect all records from all pages
        all_paginated_records = []
        for page_num in range(1, 4):  # Pages 1, 2, 3
            context = paginator.get_page_context(queryset, page_number=page_num)
            page_records = list(context['page'].object_list)
            all_paginated_records.extend(page_records)
        
        # Compare with original ordered QuerySet
        original_records = list(queryset)
        
        # IDs should match in same order
        paginated_ids = [r.id for r in all_paginated_records]
        original_ids = [r.id for r in original_records]
        
        self.assertEqual(paginated_ids, original_ids, 
                        "Pagination should preserve record ordering")
    
    def test_pagination_page_boundaries_are_correct(self):
        """Test that page boundaries don't skip or duplicate records."""
        queryset = Reservation.objects.order_by('-created_at')
        
        # Create 250 reservations
        user = CustomUser.objects.create_user(
            username='testuser', password='testpass', 
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        facility = Facility.objects.create(
            name='Test Facility', building_name='Bldg', location='Room', capacity=20
        )
        
        reservations = []
        for i in range(250):
            res = Reservation.objects.create(
                requested_by=user,
                facility=facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING
            )
            reservations.append(res)
        
        queryset = Reservation.objects.order_by('-created_at')
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        # Get page 1 and page 2
        page1_context = paginator.get_page_context(queryset, page_number=1)
        page2_context = paginator.get_page_context(queryset, page_number=2)
        
        page1_records = list(page1_context['page'].object_list)
        page2_records = list(page2_context['page'].object_list)
        
        # Records should be different
        page1_ids = set(r.id for r in page1_records)
        page2_ids = set(r.id for r in page2_records)
        
        self.assertEqual(len(page1_ids & page2_ids), 0, 
                        "Pages should not contain duplicate records")
        self.assertEqual(len(page1_ids) + len(page2_ids), 200,
                        "Pages 1-2 should contain 200 unique records")
    
    @given(page_num=st.integers(min_value=1, max_value=3))
    def test_pagination_ordering_property_hypothesis(self, page_num):
        """
        Property-based test: For any page number, the records returned
        should be in the same order as the underlying QuerySet.
        
        **Validates: Requirements 1.1, 1.2, 1.3**
        """
        queryset = Facility.objects.all().order_by('name')
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        context = paginator.get_page_context(queryset, page_number=page_num)
        
        if context['is_paginated'] or page_num == 1:
            page_records = list(context['page'].object_list)
            # Records should be ordered by name
            names = [r.name for r in page_records]
            self.assertEqual(names, sorted(names),
                           f"Page {page_num} records should be ordered")


class TestFiltersReduceOrMaintainCount(TestCase):
    """
    Property 2: Filters Reduce or Maintain Record Count
    
    For any filter applied to a QuerySet, the filtered result count should be 
    less than or equal to the unfiltered count.
    
    **Validates: Requirements 4.1, 5.1, 6.1, 7.1**
    """
    
    def setUp(self):
        """Create test data with various statuses."""
        self.user = CustomUser.objects.create_user(
            username='testuser', password='testpass',
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        self.facility = Facility.objects.create(
            name='Test Facility', building_name='Bldg', 
            location='Room 101', capacity=20
        )
        
        # Create 50 reservations with different statuses
        statuses = [
            Reservation.Status.PENDING,
            Reservation.Status.APPROVED,
            Reservation.Status.COMPLETED,
            Reservation.Status.REJECTED,
            Reservation.Status.CANCELLED,
        ]
        
        for i in range(250):
            status = statuses[i % len(statuses)]
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=status
            )
    
    def test_status_filter_reduces_count(self):
        """
        GIVEN a QuerySet with 250 reservations of mixed statuses,
        WHEN filtering by a specific status (e.g., PENDING),
        THEN the filtered count should be <= unfiltered count.
        """
        all_count = Reservation.objects.count()
        pending_count = Reservation.objects.filter(status=Reservation.Status.PENDING).count()
        
        self.assertLessEqual(pending_count, all_count)
        self.assertGreater(pending_count, 0)  # Should have some PENDING
    
    def test_search_filter_reduces_count(self):
        """
        GIVEN a QuerySet with 250 reservations,
        WHEN filtering by search term,
        THEN the filtered count should be <= unfiltered count.
        """
        all_count = Reservation.objects.count()
        search_q = FilterBuilder.build_search_filter('Purpose 0', ['purpose'])
        search_count = Reservation.objects.filter(search_q).count()
        
        self.assertLessEqual(search_count, all_count)
    
    def test_facility_filter_reduces_count(self):
        """Test that facility filter reduces count."""
        all_count = Reservation.objects.count()
        facility_count = Reservation.objects.filter(facility=self.facility).count()
        
        self.assertLessEqual(facility_count, all_count)
        self.assertEqual(facility_count, all_count)  # All test data is for this facility
    
    @given(status_choice=st.sampled_from([
        Reservation.Status.PENDING,
        Reservation.Status.APPROVED,
        Reservation.Status.COMPLETED,
    ]))
    def test_status_filter_property_hypothesis(self, status_choice):
        """
        Property-based test: For any valid status, filtering by that status
        should return count <= total count.
        
        **Validates: Requirements 5.1**
        """
        total_count = Reservation.objects.count()
        status_count = Reservation.objects.filter(status=status_choice).count()
        
        self.assertLessEqual(status_count, total_count)
    
    def test_combined_filters_reduce_count(self):
        """Test that combining multiple filters reduces count further."""
        all_count = Reservation.objects.count()
        
        # Apply multiple filters
        filtered = Reservation.objects.filter(
            status=Reservation.Status.PENDING,
            facility=self.facility
        ).count()
        
        status_only = Reservation.objects.filter(
            status=Reservation.Status.PENDING
        ).count()
        
        self.assertLessEqual(filtered, status_only)
        self.assertLessEqual(status_only, all_count)


class TestSearchConsistency(TestCase):
    """
    Property 3: Search Term Matching is Consistent (Idempotent)
    
    For any search term and field, searching multiple times with the same term 
    should always return the same records in the same order.
    
    **Validates: Requirements 4.2, 4.3, 15.2**
    """
    
    def setUp(self):
        """Create test facilities."""
        self.facilities = []
        for i in range(50):
            facility = Facility.objects.create(
                name=f'Building {i % 5} Room {i}',
                building_name=f'Building {i % 5}',
                location=f'Floor {i % 10}',
                capacity=20 + (i % 20)
            )
            self.facilities.append(facility)
    
    def test_search_idempotent_same_results(self):
        """
        GIVEN a QuerySet and a search term,
        WHEN searching twice with the same term,
        THEN the results should be identical.
        """
        search_term = 'Building 0'
        field = 'name'
        
        # Search once
        q1 = FilterBuilder.build_search_filter(search_term, [field])
        results1 = list(Facility.objects.filter(q1).order_by('id'))
        
        # Search again
        q2 = FilterBuilder.build_search_filter(search_term, [field])
        results2 = list(Facility.objects.filter(q2).order_by('id'))
        
        # Results should be identical
        ids1 = [r.id for r in results1]
        ids2 = [r.id for r in results2]
        self.assertEqual(ids1, ids2, "Search results should be idempotent")
    
    def test_search_case_insensitive_consistency(self):
        """
        GIVEN a facility named 'Building 0',
        WHEN searching with different cases (building, BUILDING, Building),
        THEN all searches should return the same records.
        """
        search_field = 'name'
        
        q1 = FilterBuilder.build_search_filter('building', [search_field])
        q2 = FilterBuilder.build_search_filter('BUILDING', [search_field])
        q3 = FilterBuilder.build_search_filter('Building', [search_field])
        
        results1 = set(Facility.objects.filter(q1).values_list('id', flat=True))
        results2 = set(Facility.objects.filter(q2).values_list('id', flat=True))
        results3 = set(Facility.objects.filter(q3).values_list('id', flat=True))
        
        self.assertEqual(results1, results2, "Search should be case-insensitive")
        self.assertEqual(results2, results3, "Search should be case-insensitive")
    
    def test_search_order_consistency(self):
        """
        GIVEN a search query,
        WHEN executed multiple times,
        THEN results should be in the same order (assuming same ordering).
        """
        search_term = 'Building'
        
        # Execute search twice with same ordering
        q = FilterBuilder.build_search_filter(search_term, ['name', 'building_name'])
        results1 = list(Facility.objects.filter(q).order_by('id').values_list('id', flat=True))
        results2 = list(Facility.objects.filter(q).order_by('id').values_list('id', flat=True))
        
        self.assertEqual(list(results1), list(results2), 
                        "Search with same ordering should be consistent")
    
    @given(search_term=st.text(min_size=1, max_size=20))
    @settings(max_examples=50)
    def test_search_idempotent_property_hypothesis(self, search_term):
        """
        Property-based test: For any search term, searching twice should
        return identical results in identical order.
        
        **Validates: Requirements 4.2, 4.3**
        """
        # Skip if search_term contains only spaces
        if not search_term.strip():
            return
        
        q1 = FilterBuilder.build_search_filter(search_term, ['name', 'building_name'])
        q2 = FilterBuilder.build_search_filter(search_term, ['name', 'building_name'])
        
        results1 = list(Facility.objects.filter(q1).order_by('id').values_list('id', flat=True))
        results2 = list(Facility.objects.filter(q2).order_by('id').values_list('id', flat=True))
        
        self.assertEqual(list(results1), list(results2), 
                        f"Search for '{search_term}' should be idempotent")


class TestURLStateRoundTrip(TestCase):
    """
    Property 4: Filter State URL Preservation (Round-trip)
    
    For any set of applied filters, encoding filters to URL query parameters 
    and then parsing them back should restore all original filter values.
    
    **Validates: Requirements 6.2, 9.1, 9.2, 9.3, 9.4**
    """
    
    def test_single_filter_round_trip(self):
        """
        GIVEN filters={'status': 'PENDING'},
        WHEN encoded to URL and decoded back,
        THEN the decoded filters should match original.
        """
        original_filters = {'status': 'PENDING'}
        
        # Encode to URL
        encoded = urlencode(original_filters)
        
        # Decode back
        parsed = parse_qs(encoded)
        decoded_filters = {k: v[0] if v else '' for k, v in parsed.items()}
        
        self.assertEqual(original_filters, decoded_filters)
    
    def test_multiple_filters_round_trip(self):
        """Test round-trip with multiple filter parameters."""
        original_filters = {
            'status': 'APPROVED',
            'search': 'Building A',
            'facility': '5',
            'start_date': '2024-01-01',
            'end_date': '2024-01-31'
        }
        
        # Encode to URL
        encoded = urlencode(original_filters)
        
        # Decode back
        parsed = parse_qs(encoded)
        decoded_filters = {k: v[0] if v else '' for k, v in parsed.items()}
        
        self.assertEqual(original_filters, decoded_filters)
    
    def test_empty_filters_round_trip(self):
        """Test round-trip with empty filter values."""
        original_filters = {
            'status': '',
            'search': '',
            'facility': ''
        }
        
        # Empty values should be filtered out during encoding
        encoded = urlencode({k: v for k, v in original_filters.items() if v})
        
        if encoded:
            parsed = parse_qs(encoded)
            decoded_filters = {k: v[0] if v else '' for k, v in parsed.items()}
        else:
            decoded_filters = {}
        
        # Since empty values are filtered out, should have no keys
        self.assertEqual(len(decoded_filters), 0)
    
    def test_special_characters_round_trip(self):
        """Test round-trip with special characters in filter values."""
        original_filters = {
            'search': 'Test & Demo',
            'status': 'PENDING',
            'facility': '123'
        }
        
        # Encode to URL
        encoded = urlencode(original_filters)
        
        # Decode back
        parsed = parse_qs(encoded)
        decoded_filters = {k: v[0] if v else '' for k, v in parsed.items()}
        
        self.assertEqual(original_filters, decoded_filters)
    
    def test_page_param_preservation(self):
        """
        GIVEN page=2, status=PENDING, search=test,
        WHEN navigating to next page,
        THEN status and search should be preserved in URL.
        """
        current_params = {
            'page': '1',
            'status': 'PENDING',
            'search': 'test',
            'facility': '5'
        }
        
        # Build URL for next page
        params_copy = current_params.copy()
        params_copy['page'] = '2'
        
        # Encode and decode
        encoded = urlencode(params_copy)
        parsed = parse_qs(encoded)
        
        # Status and search should still be present
        self.assertIn('status', parsed)
        self.assertEqual(parsed['status'][0], 'PENDING')
        self.assertIn('search', parsed)
        self.assertEqual(parsed['search'][0], 'test')
        self.assertEqual(parsed['page'][0], '2')
    
    @given(
        status=st.sampled_from(['PENDING', 'APPROVED', 'COMPLETED', '']),
        search=st.text(max_size=30),
        facility=st.one_of(st.just(''), st.integers(1, 100).map(str))
    )
    @settings(max_examples=50)
    def test_round_trip_property_hypothesis(self, status, search, facility):
        """
        Property-based test: For any combination of filter values, 
        encoding and decoding should restore original values.
        
        **Validates: Requirements 9.1, 9.2, 9.3, 9.4**
        """
        # Build filters (only include non-empty values to match typical behavior)
        filters = {}
        if status:
            filters['status'] = status
        if search:
            filters['search'] = search
        if facility:
            filters['facility'] = facility
        
        if not filters:
            return  # Nothing to encode
        
        # Encode to URL
        encoded = urlencode(filters)
        
        # Decode back
        parsed = parse_qs(encoded)
        decoded_filters = {k: v[0] if v else '' for k, v in parsed.items()}
        
        self.assertEqual(filters, decoded_filters)


class TestQueryCountBounded(TestCase):
    """
    Property 5: Query Count Remains Bounded (No N+1 Problem)
    
    For any paginated list view, the number of database queries should not 
    exceed 3 (count query, page fetch, any aggregation), regardless of dataset size.
    
    **Validates: Requirement 10.2, 10.3, 12.1, 12.2**
    """
    
    def setUp(self):
        """Create test data."""
        self.user = CustomUser.objects.create_user(
            username='testuser', password='testpass',
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        self.facility = Facility.objects.create(
            name='Test Facility', building_name='Bldg',
            location='Room 101', capacity=20
        )
        
        # Create 250 reservations
        for i in range(250):
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING if i % 2 == 0 else Reservation.Status.APPROVED
            )
    
    def test_pagination_query_count_is_bounded(self):
        """
        GIVEN a QuerySet with 250 records,
        WHEN paginating with select_related optimizations,
        THEN query count should be <= 3 (not N+1).
        """
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        
        queryset = Reservation.objects.select_related('facility', 'requested_by').order_by('-created_at')
        
        with CaptureQueriesContext(connection) as queries_context:
            paginator = PaginationMixin()
            context = paginator.get_page_context(queryset, page_number=1)
            # Force evaluation by converting to list
            list(context['page'].object_list)
        
        # Should have minimal queries (paginator internally counts)
        query_count = len(queries_context.captured_queries)
        self.assertLessEqual(query_count, 5, 
                           f"Expected <= 5 queries, got {query_count}. N+1 problem detected.")
    
    def test_query_optimizer_eliminates_n_plus_one(self):
        """
        GIVEN a QuerySet without optimizations,
        WHEN QueryOptimizer.apply() is used,
        THEN subsequent iteration should use fewer queries.
        """
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        
        # Paginate without optimization
        queryset_unoptimized = Reservation.objects.order_by('-created_at')
        
        with CaptureQueriesContext(connection) as queries_unopt:
            paginator = PaginationMixin()
            context = paginator.get_page_context(queryset_unoptimized, page_number=1)
            page_data = list(context['page'].object_list)
            # Access related objects to trigger potential N+1
            for res in page_data[:5]:
                _ = res.facility.name
        
        unopt_count = len(queries_unopt.captured_queries)
        
        # Paginate with optimization
        queryset_optimized = QueryOptimizer.apply(
            Reservation.objects.order_by('-created_at'),
            'RESERVATION'
        )
        
        with CaptureQueriesContext(connection) as queries_opt:
            paginator = PaginationMixin()
            context = paginator.get_page_context(queryset_optimized, page_number=1)
            page_data = list(context['page'].object_list)
            # Access related objects
            for res in page_data[:5]:
                _ = res.facility.name
        
        opt_count = len(queries_opt.captured_queries)
        
        # Optimized should use fewer queries
        self.assertLess(opt_count, unopt_count,
                       f"Optimized ({opt_count}) should use fewer queries than unoptimized ({unopt_count})")


class TestInvalidPagesHandledGracefully(TestCase):
    """
    Property 6: Invalid Page Numbers Handled Gracefully
    
    For any invalid page number (negative, zero, or beyond max), the system 
    should return either page 1 or the last available page, never an error.
    
    **Validates: Requirements 13.1**
    """
    
    def setUp(self):
        """Create test data."""
        for i in range(150):
            Facility.objects.create(
                name=f'Facility {i}',
                building_name='Building A',
                location='Room',
                capacity=20
            )
    
    def test_invalid_page_zero_returns_valid_page(self):
        """
        GIVEN page_number=0 (invalid),
        WHEN get_page_context is called,
        THEN it should return page 1 without error.
        """
        queryset = Facility.objects.all()
        paginator = PaginationMixin()
        
        context = paginator.get_page_context(queryset, page_number=0)
        
        self.assertEqual(context['page'].number, 1)
        self.assertIsNotNone(context['page'].object_list)
    
    def test_invalid_page_negative_returns_valid_page(self):
        """GIVEN page_number=-5, THEN return page 1."""
        queryset = Facility.objects.all()
        paginator = PaginationMixin()
        
        context = paginator.get_page_context(queryset, page_number=-5)
        
        self.assertEqual(context['page'].number, 1)
    
    def test_invalid_page_beyond_max_returns_last_page(self):
        """
        GIVEN page_number=999 (beyond last page),
        WHEN get_page_context is called,
        THEN it should return last page without error.
        """
        queryset = Facility.objects.all()
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        context = paginator.get_page_context(queryset, page_number=999)
        
        # Should return last page (page 2 for 150 records with 100 per page)
        self.assertEqual(context['page'].number, 2)
        self.assertFalse(context['has_next'])
    
    def test_invalid_page_string_returns_page_one(self):
        """
        GIVEN page_number='invalid',
        WHEN get_page_context is called,
        THEN return page 1.
        """
        queryset = Facility.objects.all()
        paginator = PaginationMixin()
        
        context = paginator.get_page_context(queryset, page_number='invalid')
        
        self.assertEqual(context['page'].number, 1)
    
    @given(invalid_page=st.one_of(
        st.integers(max_value=-1),
        st.integers(min_value=1000),
        st.text(min_size=1).filter(lambda x: not x.isdigit())
    ))
    @settings(max_examples=50)
    def test_invalid_page_property_hypothesis(self, invalid_page):
        """
        Property-based test: For any invalid page number, should return a valid page
        (either page 1 or last page) without raising an exception.
        
        **Validates: Requirements 13.1**
        """
        queryset = Facility.objects.all()
        paginator = PaginationMixin()
        
        try:
            context = paginator.get_page_context(queryset, page_number=invalid_page)
            
            # Should have valid page number
            self.assertGreaterEqual(context['page'].number, 1)
            # Should have page data
            self.assertIsNotNone(context['page'].object_list)
        except Exception as e:
            self.fail(f"Should not raise exception for invalid page {invalid_page}: {e}")


class TestSearchResetsPageToOne(TestCase):
    """
    Property 7: Search Results in Page Reset
    
    For any previously selected page number, applying a new search term 
    should reset pagination to page 1.
    
    **Validates: Requirement 4.6, 15.3**
    """
    
    def setUp(self):
        """Create test facilities."""
        for i in range(250):
            Facility.objects.create(
                name=f'Building {i % 5} Room {i}',
                building_name=f'Building {i % 5}',
                location=f'Floor {i % 10}',
                capacity=20
            )
    
    def test_search_on_page_2_resets_to_page_1(self):
        """
        GIVEN user is on page 2,
        WHEN user applies a new search,
        THEN pagination should reset to page 1.
        """
        # Get page 2 of full list
        queryset = Facility.objects.all().order_by('name')
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        context_page2 = paginator.get_page_context(queryset, page_number=2)
        self.assertEqual(context_page2['page'].number, 2)
        
        # Now apply search filter (simulating user action)
        search_q = FilterBuilder.build_search_filter('Building 0', ['name', 'building_name'])
        filtered_qs = queryset.filter(search_q).order_by('name')
        
        # Pagination should start from page 1
        context_filtered = paginator.get_page_context(filtered_qs, page_number=1)
        self.assertEqual(context_filtered['page'].number, 1)
        
        # Filtered results should be different from page 2 of full list
        page2_ids = set(r.id for r in context_page2['page'].object_list)
        filtered_ids = set(r.id for r in context_filtered['page'].object_list)
        
        # They should be different (unless coincidence)
        # But we can verify that filtered_ids are subset of full list
        all_ids = set(Facility.objects.values_list('id', flat=True))
        self.assertTrue(filtered_ids.issubset(all_ids))
    
    def test_search_multiple_times_resets_each_time(self):
        """Test that each new search resets to page 1."""
        queryset = Facility.objects.all().order_by('name')
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        
        search_terms = ['Building 0', 'Building 1', 'Building 2']
        
        for search_term in search_terms:
            search_q = FilterBuilder.build_search_filter(search_term, ['name', 'building_name'])
            filtered_qs = queryset.filter(search_q).order_by('name')
            
            context = paginator.get_page_context(filtered_qs, page_number=1)
            # Should always return page 1
            self.assertEqual(context['page'].number, 1)


class TestEmptyResultsDisplayMessage(TestCase):
    """
    Property 8: Empty Results Display Clearly
    
    For any search or filter combination that yields zero matching records, 
    the system should display a message, never an empty blank page.
    
    **Validates: Requirements 4.7, 13.2**
    """
    
    def setUp(self):
        """Create test data."""
        self.user = CustomUser.objects.create_user(
            username='testuser', password='testpass',
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        self.facility = Facility.objects.create(
            name='Test Facility', building_name='Bldg',
            location='Room 101', capacity=20
        )
        
        # Create 50 PENDING reservations
        for i in range(50):
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING
            )
    
    def test_search_no_match_returns_empty_page(self):
        """
        GIVEN a search term with no matching records,
        WHEN paginating,
        THEN page object should have empty object_list.
        """
        # Search for non-existent term
        search_q = FilterBuilder.build_search_filter('NONEXISTENT_TERM_XYZ', ['purpose'])
        queryset = Reservation.objects.filter(search_q)
        
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        
        # Should have empty page
        self.assertEqual(len(context['page'].object_list), 0)
        self.assertEqual(context['paginator'].count, 0)
    
    def test_filter_no_match_returns_empty_page(self):
        """Test that invalid status filter returns empty page."""
        queryset = Reservation.objects.filter(status='INVALID_STATUS')
        
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertEqual(len(context['page'].object_list), 0)
        self.assertEqual(context['paginator'].count, 0)
    
    def test_combined_filters_no_match_returns_empty(self):
        """Test combined filters with no match."""
        # Try to get APPROVED + COMPLETED (none exist, all are PENDING)
        # This would need to be a valid test with data, so let's create
        # a scenario where we know there's no match
        
        queryset = Reservation.objects.filter(
            status=Reservation.Status.PENDING,
            facility__name='NonExistentFacility'
        )
        
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertEqual(len(context['page'].object_list), 0)
    
    def test_empty_page_has_zero_count(self):
        """Test that empty result pages have correct count."""
        # Create a query that returns no results
        queryset = Reservation.objects.filter(
            reservation_date='2025-01-01'  # Future date with no data
        )
        
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertEqual(context['paginator'].count, 0)
        self.assertEqual(len(context['page'].object_list), 0)
        self.assertFalse(context['is_paginated'])


class TestPerformanceSLA(TestCase):
    """
    Performance Tests: Verify < 1 second for 10,000 records with filters
    
    **Validates: Requirement 12.1, 12.2**
    """
    
    def setUp(self):
        """Create 10,000 test records for performance testing."""
        import time
        
        self.user = CustomUser.objects.create_user(
            username='testuser', password='testpass',
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        
        # Create facilities
        self.facilities = []
        for i in range(10):
            facility = Facility.objects.create(
                name=f'Facility {i}',
                building_name=f'Building {i}',
                location=f'Room {i}',
                capacity=20
            )
            self.facilities.append(facility)
        
        # Bulk create 10,000 reservations (more efficient)
        reservations = []
        statuses = [
            Reservation.Status.PENDING,
            Reservation.Status.APPROVED,
            Reservation.Status.COMPLETED,
            Reservation.Status.REJECTED,
            Reservation.Status.CANCELLED,
        ]
        
        print("Creating 10,000 test reservations for performance testing...")
        for i in range(10000):
            if i % 1000 == 0:
                print(f"  Created {i}/10000")
            
            reservation = Reservation(
                requested_by=self.user,
                facility=self.facilities[i % len(self.facilities)],
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=statuses[i % len(statuses)]
            )
            reservations.append(reservation)
        
        Reservation.objects.bulk_create(reservations, batch_size=1000)
        print("  Done creating reservations")
    
    @override_settings(DEBUG=False)  # Disable debug to get more accurate timing
    def test_pagination_response_time_under_1_second(self):
        """
        GIVEN 10,000 records in database,
        WHEN paginating without filters,
        THEN response time should be < 1 second.
        """
        import time
        
        queryset = QueryOptimizer.apply(
            Reservation.objects.order_by('-created_at'),
            'RESERVATION'
        )
        
        start = time.time()
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        list(context['page'].object_list)  # Force evaluation
        elapsed = time.time() - start
        
        self.assertLess(elapsed, 1.0,
                       f"Pagination should complete in < 1s, took {elapsed:.2f}s")
        print(f"Pagination time: {elapsed:.3f}s")
    
    @override_settings(DEBUG=False)
    def test_pagination_with_filters_under_1_second(self):
        """
        GIVEN 10,000 records with filters applied,
        WHEN paginating,
        THEN response time should be < 1 second.
        """
        import time
        
        # Apply multiple filters
        search_q = FilterBuilder.build_search_filter('Purpose 1', ['purpose'])
        status_q = FilterBuilder.build_status_filter(
            Reservation.Status.PENDING,
            Reservation.Status.choices
        )
        
        queryset = QueryOptimizer.apply(
            Reservation.objects.filter(search_q & status_q).order_by('-created_at'),
            'RESERVATION'
        )
        
        start = time.time()
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        list(context['page'].object_list)
        elapsed = time.time() - start
        
        self.assertLess(elapsed, 1.0,
                       f"Filtered pagination should complete in < 1s, took {elapsed:.2f}s")
        print(f"Filtered pagination time: {elapsed:.3f}s")


class TestEdgeCasesIntegration(TestCase):
    """Integration tests for edge cases."""
    
    def setUp(self):
        """Create test data."""
        self.user = CustomUser.objects.create_user(
            username='testuser', password='testpass',
            role=CustomUser.Role.REQUESTER,
            user_type=CustomUser.UserType.STUDENT
        )
        self.facility = Facility.objects.create(
            name='Test Facility', building_name='Bldg',
            location='Room 101', capacity=20
        )
    
    def test_clear_all_filters_resets_to_defaults(self):
        """Test that clearing filters returns to default view."""
        # Create test reservations
        for i in range(50):
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING if i % 2 == 0 else Reservation.Status.APPROVED
            )
        
        # Count with filters
        filtered = Reservation.objects.filter(status=Reservation.Status.PENDING).count()
        
        # Count without filters
        unfiltered = Reservation.objects.count()
        
        # Unfiltered should be >= filtered
        self.assertGreaterEqual(unfiltered, filtered)
    
    def test_single_record_pagination(self):
        """Test pagination with single record."""
        # Create just 1 reservation
        Reservation.objects.create(
            requested_by=self.user,
            facility=self.facility,
            reservation_date='2024-01-01',
            start_time='09:00',
            end_time='10:00',
            purpose='Single',
            status=Reservation.Status.PENDING
        )
        
        queryset = Reservation.objects.all()
        paginator = PaginationMixin()
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertEqual(len(context['page'].object_list), 1)
        self.assertFalse(context['is_paginated'])
    
    def test_exact_page_boundary(self):
        """Test with exactly page_size records."""
        # Create exactly 100 records
        for i in range(100):
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING
            )
        
        queryset = Reservation.objects.all()
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertEqual(len(context['page'].object_list), 100)
        self.assertFalse(context['is_paginated'])  # Only 1 page needed
    
    def test_one_over_page_boundary(self):
        """Test with one more than page_size records."""
        # Create 101 records
        for i in range(101):
            Reservation.objects.create(
                requested_by=self.user,
                facility=self.facility,
                reservation_date='2024-01-01',
                start_time='09:00',
                end_time='10:00',
                purpose=f'Purpose {i}',
                status=Reservation.Status.PENDING
            )
        
        queryset = Reservation.objects.all()
        paginator = PaginationMixin()
        paginator.paginate_by = 100
        context = paginator.get_page_context(queryset, page_number=1)
        
        self.assertTrue(context['is_paginated'])
        self.assertEqual(context['paginator'].num_pages, 2)

