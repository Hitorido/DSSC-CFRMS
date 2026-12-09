# Tasks: Analytics Enhancement Implementation — Part 2 & Facility Condition Insights

## Overview

**Scope**: Complete Prescriptive Analytics implementation, add Facility Condition Insights, and validate all analytics endpoints.

**Goal**: Transform basic analytics into a credible Decision Support System for final examination.

**Status**: Ready to begin implementation

**Effort Estimate**: 6-8 hours total

---

## Task 1: Validate Prescriptive Analytics Implementation
**Status**: not_started | **Priority**: high | **Effort**: 1.5h

**Description**: 
Review and validate the existing PrescriptiveAnalytics.generate_recommendations() implementation to ensure it's production-ready, properly handles edge cases, and aligns with the documented requirements.

**Sub-tasks**:
- [x] Review PrescriptiveAnalytics class structure (lines 911-1240 in services.py)
- [x] Verify generate_recommendations() method is complete and callable
- [x] Check all 5 recommendation generators are implemented:
  - _recommend_maintenance_windows()
  - _recommend_capacity_expansion()
  - _recommend_extended_hours()
  - _recommend_equipment_maintenance()
  - _recommend_seasonal_patterns()
- [x] Validate caching mechanism (1-hour TTL)
- [x] Verify recommendations endpoint in views.py calls the service correctly
- [x] Check error handling for missing analytics data
- [x] Confirm data quality safeguards are in place (no fabricated conditions)
- [x] Run static syntax validation (no import errors, no undefined references)
- [x] Document any edge cases or limitations found

**Dependencies**: None

**Acceptance Criteria**:
- ✅ PrescriptiveAnalytics.generate_recommendations() is fully implemented
- ✅ All 5 recommendation generator methods are present and callable
- ✅ No syntax errors or undefined references
- ✅ Recommendations endpoint (GET /api/analytics/recommendations/) returns correct JSON format
- ✅ Caching is properly configured
- ✅ Edge cases documented (empty data, insufficient history, etc.)

---

## Task 2: Implement Facility Condition Analytics Service
**Status**: not_started | **Priority**: high | **Effort**: 2.5h

**Description**: 
Create a new ConditionAnalytics service class that analyzes facility equipment status, maintenance history, and correlates with demand patterns to generate facility health insights.

**Location**: `analytics/services.py`

**Implementation Details**:

### New Class: ConditionAnalytics

**Methods to implement**:

1. **parse_equipment_list(equipment_text: str) -> Dict**
   - Parse comma-separated equipment_list field from Facility model
   - Return: {has_ac: bool, ac_count: int, equipment_types: List[str]}
   - Handle variations: "A/C", "AC", "Air-Conditioning", "air conditioning", case-insensitive
   - Only set ac_count if explicit number found, otherwise 0 if mentioned, None if unknown

2. **get_maintenance_burden(facility_id: int, days: int = 90) -> Dict**
   - Query FacilityMaintenance records for facility in last N days
   - Return: {
       scheduled_count: int,
       completed_count: int,
       cancelled_count: int,
       avg_maintenance_duration_days: float (or None),
       maintenance_types: List[str] (from title/description parsing),
       has_pending_maintenance: bool (any SCHEDULED records)
     }

3. **correlate_maintenance_with_demand(facility_id: int) -> Dict**
   - Compare facility demand vs. maintenance load
   - Return: {
       facility_id: int,
       facility_name: str,
       demand_level: "high"|"medium"|"low",  # based on booking_intensity
       maintenance_burden: "high"|"medium"|"low",  # based on maintenance_count vs avg
       demand_maintenance_ratio: float,  # maintenance_count / booking_intensity
       is_concerning: bool  # high demand AND high maintenance
     }

4. **identify_facility_health_issues() -> List[Dict]**
   - Scan all facilities for condition concerns
   - Return list of facilities with issues:
     - High demand + pending maintenance
     - High maintenance + equipment failures
     - AC absence + high demand
   - Each item: {
       facility_id: int,
       facility_name: str,
       issue_type: str,  # "high_demand_pending_maintenance", "equipment_risk", "ac_unavailable_high_demand", etc.
       severity: "high"|"medium",
       description: str,
       supporting_data: Dict (maintenance counts, demand metrics, etc.)
     }

5. **get_facility_health_metrics(facility_id: int) -> Dict**
   - Comprehensive health dashboard for a single facility
   - Return: {
       facility_id: int,
       facility_name: str,
       health_status: "excellent"|"good"|"fair"|"poor",
       metrics: {
         equipment: {...},  # AC status, equipment_list analysis
         maintenance: {...},  # from get_maintenance_burden()
         demand: {...},  # booking_intensity, occupancy rate
         combined_assessment: str
       },
       recommendations: List[str]  # specific actions for this facility
     }

**Data Quality Safeguards**:
- ✅ Distinguish synthetic vs. real data (is_synthetic filtering)
- ✅ Don't assume missing equipment = broken equipment
- ✅ Don't fabricate maintenance conditions (use actual FacilityMaintenance records only)
- ✅ Use appropriate denominators (maintenance per days, not raw counts)
- ✅ Don't label facilities "unhealthy" without sufficient data
- ✅ Correlate maintenance with demand, don't assume causation

**Sub-tasks**:
- [x] Create ConditionAnalytics class stub with all method signatures
- [x] Implement parse_equipment_list() with AC detection logic
- [x] Implement get_maintenance_burden() with query and aggregation
- [x] Implement correlate_maintenance_with_demand() with ratio calculations
- [x] Implement identify_facility_health_issues() with multi-condition scanning
- [x] Implement get_facility_health_metrics() with comprehensive assessment
- [x] Add docstrings with example outputs for each method
- [x] Add caching mechanism (1-hour TTL) for computed metrics
- [x] Run static validation (imports, syntax, type hints)
- [x] Document edge cases and limitations

**Dependencies**: Task 1 (must understand existing analytics patterns)

**Acceptance Criteria**:
- ✅ ConditionAnalytics class fully implemented with all 5 methods
- ✅ parse_equipment_list() correctly identifies AC mentions in various formats
- ✅ get_maintenance_burden() queries FacilityMaintenance correctly
- ✅ No synthetic data mixed with real data in metrics
- ✅ All methods include example docstrings showing return format
- ✅ No syntax errors, all imports present
- ✅ Methods follow existing code patterns (caching, error handling, ORM queries)

---

## Task 3: Create Facility Condition Analytics Endpoint
**Status**: not_started | **Priority**: high | **Effort**: 1h

**Description**: 
Create new API endpoint in analytics/views.py that exposes facility condition insights via the ConditionAnalytics service.

**New Endpoints to implement**:

1. **GET /api/analytics/facility-health-overview/**
   - Lists all facilities with health status summary
   - Response: {
       facilities: [
         {
           facility_id: int,
           facility_name: str,
           health_status: "excellent"|"good"|"fair"|"poor",
           demand_level: "high"|"medium"|"low",
           maintenance_burden: "high"|"medium"|"low",
           has_ac: bool,
           is_concerning: bool
         },
         ...
       ]
     }
   - Sorted by health_status (poor → good)
   - Auth: @admin_only

2. **GET /api/analytics/facility-health/<facility_id>/**
   - Detailed health assessment for single facility
   - Response: Full output from ConditionAnalytics.get_facility_health_metrics()
   - Auth: @admin_only

3. **GET /api/analytics/facility-health-issues/**
   - Lists all facilities with identified concerns
   - Response: {
       issues: [
         {
           facility_id: int,
           facility_name: str,
           issue_type: str,
           severity: "high"|"medium",
           description: str
         },
         ...
       ]
     }
   - Sorted by severity (high first)
   - Auth: @admin_only

**Sub-tasks**:
- [x] Add facility_health_overview() endpoint in views.py
- [x] Add facility_health_detail() endpoint in views.py
- [x] Add facility_health_issues() endpoint in views.py
- [x] Implement @require_http_methods(['GET']) decorator for all
- [x] Implement @admin_only authorization for all
- [x] Add error handling (404 for missing facility, 503 for database unavailable)
- [x] Add endpoint docstrings with response format examples
- [x] Add caching headers and cache invalidation
- [x] Run static validation on views.py

**Dependencies**: Task 2 (ConditionAnalytics must exist)

**Acceptance Criteria**:
- ✅ All 3 endpoints implemented and callable
- ✅ Endpoints return correct JSON format matching docstrings
- ✅ Authentication and authorization working (@admin_only enforced)
- ✅ Error handling present (404, 503 responses)
- ✅ No syntax errors in views.py

---

## Task 4: Integrate Condition Insights into Prescriptive Recommendations
**Status**: not_started | **Priority**: medium | **Effort**: 1h

**Description**: 
Enhance PrescriptiveAnalytics to include facility condition insights in recommendations, so maintenance and equipment concerns are part of the decision support system.

**Implementation Details**:

1. **Add facility health insights to generate_recommendations()**
   - Call ConditionAnalytics.identify_facility_health_issues()
   - For high-severity issues, generate corresponding recommendations
   - Add facility condition recommendations to output list
   - Ensure recommendations include facility name and specific equipment concern

2. **Facility condition recommendation examples**:
   - "Critical: Facility XYZ has pending maintenance and 85% utilization"
   - "Alert: AC unavailable in high-demand facility ABC"
   - "Maintenance Risk: Facility DEF scheduled for maintenance during peak hours"

**Sub-tasks**:
- [x] Add method: _recommend_facility_condition_concerns()
- [x] Query ConditionAnalytics.identify_facility_health_issues()
- [x] Convert high-severity issues to recommendations
- [x] Add facility condition recommendations to generate_recommendations()
- [x] Ensure recommendations include actionable steps for each issue
- [x] Run static validation

**Dependencies**: Task 2 (ConditionAnalytics must exist)

**Acceptance Criteria**:
- ✅ Facility condition insights appear in recommendations
- ✅ High-severity issues converted to high-priority recommendations
- ✅ Recommendations are actionable (specific facility, specific action)
- ✅ No duplicate recommendations

---

## Task 5: Complete System Calendar Endpoint
**Status**: not_started | **Priority**: medium | **Effort**: 1h

**Description**: 
Complete the system_calendar() endpoint implementation to show facility reservations and maintenance events in a calendar view.

**Location**: `analytics/views.py` system_calendar() endpoint

**Implementation Details**:

1. **Query parameters**:
   - month (optional): int 1-12, defaults to current month
   - year (optional): int, defaults to current year

2. **Response format**:
   ```json
   {
     "month": 12,
     "year": 2024,
     "days": [
       {
         "date": "2024-12-15",
         "day_number": 15,
         "day_of_week": "Sunday",
         "reservations": [
           {
             "facility_id": 1,
             "facility_name": "ComLab 1",
             "start_time": "14:00",
             "end_time": "16:00",
             "count": 1
           }
         ],
         "maintenance": [
           {
             "facility_id": 2,
             "facility_name": "Gym",
             "title": "Annual electrical inspection",
             "start_time": "09:00",
             "end_time": "17:00"
           }
         ]
       },
       ...
     ]
   }
   ```

3. **Implementation steps**:
   - Parse month/year parameters with validation
   - Calculate date range for the month
   - Query Reservations for the month
   - Query FacilityMaintenance (SCHEDULED only) for the month
   - Group by date and format response
   - Sort by date ascending

**Sub-tasks**:
- [x] Parse and validate month/year parameters
- [x] Calculate month date range
- [x] Query Reservations in date range, group by date
- [x] Query FacilityMaintenance (SCHEDULED status only), group by date
- [x] Build response structure as documented above
- [x] Add error handling (invalid month/year, database errors)
- [x] Add docstring with response format example
- [ ] Run static validation

**Dependencies**: None (independent endpoint)

**Acceptance Criteria**:
- ✅ Endpoint returns calendar view for requested month/year
- ✅ Shows reservations grouped by date
- ✅ Shows maintenance events (SCHEDULED only)
- ✅ Response matches documented format
- ✅ Error handling present (invalid dates, 503 for database unavailable)
- ✅ No syntax errors

---

## Task 6: Validation & Static Analysis
**Status**: not_started | **Priority**: high | **Effort**: 1h

**Description**: 
Perform comprehensive static validation on all modified analytics files to ensure code quality, consistency, and readiness for testing.

**Validation Checks**:

1. **Syntax & Imports** (Python AST analysis)
   - [x] No syntax errors in services.py
   - [x] No undefined imports or missing dependencies
   - [x] All Django imports present (models, cache, timezone, etc.)
   - [x] Type hints consistent with existing code

2. **Code Quality**
   - [x] Docstrings present for all public methods
   - [x] Example outputs provided in docstrings
   - [x] Error handling present (RuntimeError for config, ValueError for data)
   - [x] Caching properly configured (1-hour TTL, cache key naming consistent)
   - [x] No hardcoded values (all configurable)

3. **Data Quality Safeguards**
   - [x] All queries filter by is_synthetic appropriately (or don't, based on requirements)
   - [x] No fabricated conditions in recommendations
   - [x] Proper denominators used (not raw counts)
   - [x] Clear distinction between synthetic and real data

4. **Architecture Compliance**
   - [x] All new code follows existing patterns in services.py
   - [x] New endpoints follow existing patterns in views.py
   - [x] Authentication/authorization consistent (@admin_only decorator)
   - [x] Error responses use standard error_response() helper
   - [x] Database routing uses _get_analytics_db() correctly

5. **Performance**
   - [x] No N+1 queries (use select_related, prefetch_related)
   - [x] Aggregations done at database level where possible
   - [x] Caching implemented for expensive computations
   - [x] No unnecessary queries in loops

6. **Breaking Changes**
   - [x] No modifications to existing endpoint contracts
   - [x] Existing endpoints still return same response format
   - [x] No removal of existing fields from responses
   - [x] New features are additive only

**Sub-tasks**:
- [x] Run Python -m py_compile on services.py
- [x] Run Python -m py_compile on views.py
- [x] Check all imports are present and correct
- [x] Review docstrings for completeness
- [x] Verify caching mechanism consistency
- [x] Check for N+1 queries
- [x] Verify authentication/authorization on all endpoints
- [x] Run mypy or similar type checker (if available)
- [x] Document any warnings or issues found
- [x] Confirm no breaking changes to existing endpoints

**Dependencies**: Tasks 1-5 (all code must be complete)

**Acceptance Criteria**:
- ✅ No syntax errors in any modified files
- ✅ All imports valid and available
- ✅ No undefined references
- ✅ Type hints present and consistent
- ✅ All public methods have docstrings
- ✅ Error handling present in all endpoints
- ✅ No breaking changes to existing endpoints
- ✅ Performance acceptable (no N+1 queries)

---

## Task 7: Create Implementation Report
**Status**: not_started | **Priority**: high | **Effort**: 1h

**Description**: 
Document all implementation work, decisions, and validation results in a comprehensive technical report suitable for final examination review.

**Report File**: `ANALYTICS_ENHANCEMENT_IMPLEMENTATION_REPORT.md`

**Report Contents**:

1. **Executive Summary**
   - Scope and objectives achieved
   - High-level improvements implemented
   - Validation results summary

2. **Part 1: Prescriptive Analytics Validation**
   - Existing implementation review
   - Completeness assessment
   - Any modifications or enhancements made
   - Example recommendations output

3. **Part 2: Facility Condition Analytics**
   - ConditionAnalytics class structure
   - Methods implemented and their purpose
   - Equipment parsing logic
   - Maintenance correlation methodology
   - Data quality safeguards applied
   - Example health assessment output

4. **Part 3: New Endpoints**
   - Facility condition endpoints (3 new)
   - System calendar endpoint completion
   - Response format documentation
   - Authentication/authorization
   - Error handling approach

5. **Part 4: Backend Implementation**
   - Files modified (analytics/services.py, analytics/views.py)
   - Lines of code added/modified
   - New classes and methods
   - Pattern adherence (caching, error handling, ORM usage)

6. **Part 5: Data Quality Safeguards**
   - Synthetic vs. real data handling
   - Assumptions documented
   - Limitations clearly stated
   - No fabricated conditions
   - Appropriate use of denominators

7. **Part 6: Validation & Testing**
   - Static analysis performed
   - Syntax validation results
   - Import validation results
   - Code quality checks
   - Breaking changes assessment
   - **Note**: Database-dependent tests not executed (test databases not provisioned)

8. **Part 7: Technical Decisions**
   - Why facility condition insights were prioritized
   - Why specific calculation methods chosen
   - Any trade-offs or design decisions
   - Rationale for caching strategy
   - Rationale for new endpoint design

9. **Part 8: Integration Points**
   - How ConditionAnalytics integrates with PrescriptiveAnalytics
   - How facility data feeds into recommendations
   - API client integration points
   - Frontend dashboard integration requirements

10. **Part 9: Remaining Work & Limitations**
    - What was not implemented and why
    - Known limitations of facility condition analysis
    - Data schema limitations
    - Recommendations for future enhancements
    - What would require database schema changes

11. **Part 10: Conclusion**
    - Decision support system ready for evaluation
    - Analytics sophistication achieved
    - Practical administrative value demonstrated

**Sub-tasks**:
- [x] Create ANALYTICS_ENHANCEMENT_IMPLEMENTATION_REPORT.md file
- [x] Document validation results from Task 6
- [x] Include code examples and snippets
- [x] Include response format examples for new endpoints
- [x] Explain data quality safeguards
- [x] Document limitations and assumptions
- [x] Review for completeness and accuracy
- [x] Final formatting and polish

**Dependencies**: Tasks 1-6 (all work must be complete)

**Acceptance Criteria**:
- ✅ Report covers all required sections
- ✅ Implementation documented with examples
- ✅ Data quality safeguards explained
- ✅ Validation results documented
- ✅ Limitations and assumptions listed
- ✅ Report is comprehensive and suitable for examination review

---

## Summary of Changes

**New Classes**:
- `ConditionAnalytics` in analytics/services.py

**New Methods** (in existing classes):
- `_recommend_facility_condition_concerns()` in PrescriptiveAnalytics

**New Endpoints**:
- GET /api/analytics/facility-health-overview/
- GET /api/analytics/facility-health/<facility_id>/
- GET /api/analytics/facility-health-issues/

**Completed Endpoints**:
- GET /api/analytics/system-calendar/ (finish implementation)

**Modified Methods**:
- `generate_recommendations()` in PrescriptiveAnalytics (enhanced with facility condition insights)

**New Files**:
- ANALYTICS_ENHANCEMENT_IMPLEMENTATION_REPORT.md

**Modified Files**:
- analytics/services.py (add ConditionAnalytics class, enhance PrescriptiveAnalytics)
- analytics/views.py (add new endpoints, complete system_calendar)

---

## Effort & Timeline

| Task | Effort | Priority |
|------|--------|----------|
| 1. Validate Prescriptive Analytics | 1.5h | HIGH |
| 2. Facility Condition Analytics | 2.5h | HIGH |
| 3. Condition Analytics Endpoints | 1h | HIGH |
| 4. Integrate into Recommendations | 1h | MEDIUM |
| 5. Complete System Calendar | 1h | MEDIUM |
| 6. Validation & Static Analysis | 1h | HIGH |
| 7. Create Report | 1h | HIGH |
| **TOTAL** | **8-9h** | - |

---

## Success Criteria

✅ Prescriptive Analytics fully validated and ready for use  
✅ Facility Condition Analytics implemented with all safeguards  
✅ 3 new facility condition endpoints operational  
✅ System calendar endpoint completed  
✅ All code passes static validation (no syntax errors, imports correct)  
✅ All endpoints follow established patterns (auth, error handling, caching)  
✅ No breaking changes to existing endpoints  
✅ Documentation complete and examination-ready  
✅ Data quality safeguards applied throughout  
✅ Limited only by unprovisioned test databases (no runtime validation possible)

---

**Spec Version**: 1.0  
**Status**: Ready for implementation  
**Last Updated**: December 2024
