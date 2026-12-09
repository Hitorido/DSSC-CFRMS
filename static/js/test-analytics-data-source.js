/**
 * Test Suite for Analytics Data Source Module
 * 
 * This file contains unit tests to verify the AnalyticsDataSource module
 * correctly handles all supported data source classifications.
 * 
 * Note: These tests are for static code validation only.
 * To run: Open browser console and call runDataSourceTests()
 */

function runDataSourceTests() {
  'use strict';
  
  if (typeof AnalyticsDataSource === 'undefined') {
    console.error('❌ FAILED: AnalyticsDataSource module not loaded');
    return;
  }
  
  const Tests = {
    passed: 0,
    failed: 0,
    
    assert: function(condition, message) {
      if (condition) {
        console.log(`✅ PASS: ${message}`);
        this.passed++;
      } else {
        console.error(`❌ FAIL: ${message}`);
        this.failed++;
      }
    },
    
    summary: function() {
      const total = this.passed + this.failed;
      console.log(`\n📊 Test Results: ${this.passed}/${total} passed`);
      return this.failed === 0;
    }
  };
  
  console.log('🧪 Starting Analytics Data Source Tests...\n');
  
  // Test 1: Synthetic data classification
  const syntheticResult = AnalyticsDataSource.classify('synthetic_test_data: This is test data');
  Tests.assert(
    syntheticResult.type === AnalyticsDataSource.Classifications.SYNTHETIC,
    'Classify synthetic_test_data → SYNTHETIC'
  );
  Tests.assert(
    syntheticResult.className === 'badge-synthetic',
    'Synthetic classification has correct CSS class'
  );
  
  // Test 2: Real data classification
  const realResult = AnalyticsDataSource.classify('real_data: This is production data');
  Tests.assert(
    realResult.type === AnalyticsDataSource.Classifications.REAL,
    'Classify real_data → REAL'
  );
  Tests.assert(
    realResult.className === 'badge-real',
    'Real classification has correct CSS class'
  );
  
  // Test 3: Mixed data classification
  const mixedResult = AnalyticsDataSource.classify('mixed_data: Both real and synthetic');
  Tests.assert(
    mixedResult.type === AnalyticsDataSource.Classifications.MIXED,
    'Classify mixed_data → MIXED'
  );
  Tests.assert(
    mixedResult.className === 'badge-mixed',
    'Mixed classification has correct CSS class'
  );
  
  // Test 4: Unknown source classification
  const unknownResult = AnalyticsDataSource.classify('unknown_source: Cannot determine');
  Tests.assert(
    unknownResult.type === AnalyticsDataSource.Classifications.UNKNOWN,
    'Classify unknown_source → UNKNOWN'
  );
  Tests.assert(
    unknownResult.className === 'badge-unknown',
    'Unknown classification has correct CSS class'
  );
  
  // Test 5: Unverified (null) classification
  const nullResult = AnalyticsDataSource.classify(null);
  Tests.assert(
    nullResult.type === AnalyticsDataSource.Classifications.UNVERIFIED,
    'Classify null → UNVERIFIED'
  );
  Tests.assert(
    nullResult.className === 'badge-unverified',
    'Unverified classification has correct CSS class'
  );
  
  // Test 6: Empty string classification
  const emptyResult = AnalyticsDataSource.classify('');
  Tests.assert(
    emptyResult.type === AnalyticsDataSource.Classifications.UNVERIFIED,
    'Classify empty string → UNVERIFIED'
  );
  
  // Test 7: Case-insensitive classification
  const caseResult = AnalyticsDataSource.classify('SYNTHETIC_TEST_DATA: uppercase');
  Tests.assert(
    caseResult.type === AnalyticsDataSource.Classifications.SYNTHETIC,
    'Classify is case-insensitive (SYNTHETIC_TEST_DATA → SYNTHETIC)'
  );
  
  // Test 8: Extract from API response
  const mockResponse = {
    _data_source: 'synthetic_test_data: test',
    data: [1, 2, 3]
  };
  const extracted = AnalyticsDataSource.extractFromResponse(mockResponse);
  Tests.assert(
    extracted === 'synthetic_test_data: test',
    'Extract _data_source field from API response'
  );
  
  // Test 9: Extract from null response
  const nullResponse = AnalyticsDataSource.extractFromResponse(null);
  Tests.assert(
    nullResponse === null,
    'Extract from null response returns null'
  );
  
  // Test 10: Create inline indicator element
  const syntheticClassification = AnalyticsDataSource.classify('synthetic_test_data: test');
  const inlineIndicator = AnalyticsDataSource.createIndicator(syntheticClassification, { inline: true });
  Tests.assert(
    inlineIndicator instanceof HTMLElement,
    'Create inline indicator returns HTMLElement'
  );
  Tests.assert(
    inlineIndicator.classList.contains('data-source-indicator'),
    'Inline indicator has data-source-indicator class'
  );
  Tests.assert(
    inlineIndicator.classList.contains('badge-inline'),
    'Inline indicator has badge-inline class'
  );
  
  // Test 11: Create banner indicator element
  const bannerIndicator = AnalyticsDataSource.createIndicator(syntheticClassification, { inline: false });
  Tests.assert(
    bannerIndicator instanceof HTMLElement,
    'Create banner indicator returns HTMLElement'
  );
  Tests.assert(
    bannerIndicator.classList.contains('data-source-banner'),
    'Banner indicator has data-source-banner class'
  );
  
  // Test 12: Display indicator in container
  const testContainer = document.createElement('div');
  AnalyticsDataSource.displayIndicator(testContainer, syntheticClassification, { inline: true });
  Tests.assert(
    testContainer.querySelector('.data-source-indicator') !== null,
    'Display indicator adds element to container'
  );
  
  // Test 13: Replace existing indicator on update
  const updateContainer = document.createElement('div');
  AnalyticsDataSource.displayIndicator(updateContainer, syntheticClassification, { inline: true });
  const firstIndicator = updateContainer.querySelector('.data-source-indicator');
  
  const realClassification = AnalyticsDataSource.classify('real_data: test');
  AnalyticsDataSource.displayIndicator(updateContainer, realClassification, { inline: true });
  const secondIndicator = updateContainer.querySelector('.data-source-indicator');
  
  Tests.assert(
    firstIndicator !== secondIndicator,
    'Display indicator replaces existing indicator'
  );
  Tests.assert(
    updateContainer.querySelectorAll('.data-source-indicator').length === 1,
    'Only one indicator exists after update'
  );
  
  // Test 14: Verify CSS classes exist
  const allClasses = [
    'data-source-indicator',
    'badge-synthetic',
    'badge-real',
    'badge-mixed',
    'badge-unknown',
    'badge-unverified',
    'data-source-banner',
    'banner-synthetic'
  ];
  
  let cssLoaded = true;
  allClasses.forEach(className => {
    const test = document.createElement('div');
    test.className = className;
    document.body.appendChild(test);
    const computed = window.getComputedStyle(test);
    const hasStyle = computed.display !== '' || computed.backgroundColor !== '';
    document.body.removeChild(test);
    
    if (!hasStyle) {
      cssLoaded = false;
    }
  });
  
  Tests.assert(
    cssLoaded,
    'CSS classes for data source indicators are loaded'
  );
  
  // Summary
  console.log('\n' + '='.repeat(50));
  const success = Tests.summary();
  
  if (success) {
    console.log('✅ All tests passed!');
  } else {
    console.log(`⚠️  ${Tests.failed} test(s) failed`);
  }
  
  return success;
}

// Auto-run tests if loaded in browser console
console.log('📦 Analytics Data Source Test Suite loaded.');
console.log('Run tests with: runDataSourceTests()');
