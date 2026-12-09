/**
 * Analytics Data Source Handler
 * 
 * Utility module for handling the _data_source field in analytics API responses.
 * Provides functions to:
 * - Parse and classify data source from API responses
 * - Create visual indicators for data classification
 * - Update UI when data is refreshed
 * 
 * Usage:
 *   const response = await fetch('/api/analytics/facility-booking-intensity/');
 *   const data = await response.json();
 *   const classification = AnalyticsDataSource.classify(data._data_source);
 *   AnalyticsDataSource.displayIndicator(element, classification);
 */

const AnalyticsDataSource = (function() {
  
  /**
   * Classification types for data source
   */
  const Classifications = {
    SYNTHETIC: 'synthetic',
    REAL: 'real',
    MIXED: 'mixed',
    UNKNOWN: 'unknown',
    UNVERIFIED: 'unverified'
  };
  
  /**
   * Classify the data source based on the _data_source field
   * 
   * @param {string|null} dataSourceField - The _data_source field from API response
   * @returns {object} Classification object with type and metadata
   */
  function classify(dataSourceField) {
    if (!dataSourceField) {
      return {
        type: Classifications.UNVERIFIED,
        message: 'Data source not specified',
        icon: 'bi-info-circle',
        className: 'badge-unverified'
      };
    }
    
    const field = String(dataSourceField).toLowerCase();
    
    if (field.includes('synthetic')) {
      return {
        type: Classifications.SYNTHETIC,
        message: 'Synthetic test data - Not operational data',
        description: 'This analytics displays synthetic reservation records created for testing and development purposes only. This data does not represent actual facility usage or demand.',
        icon: 'bi-database',
        className: 'badge-synthetic'
      };
    }
    
    if (field.includes('mixed')) {
      return {
        type: Classifications.MIXED,
        message: 'Mixed data - Both real and synthetic records',
        description: 'This analytics includes both real and synthetic data. Results may not be fully representative.',
        icon: 'bi-exclamation-triangle',
        className: 'badge-mixed'
      };
    }
    
    if (field.includes('real')) {
      return {
        type: Classifications.REAL,
        message: 'Real operational data',
        description: 'This analytics displays actual facility usage and reservation data.',
        icon: 'bi-check-circle',
        className: 'badge-real'
      };
    }
    
    if (field.includes('unknown') || field.includes('unverified')) {
      return {
        type: Classifications.UNKNOWN,
        message: 'Unknown data source',
        description: 'The source of this data could not be verified. Interpret results with caution.',
        icon: 'bi-question-circle',
        className: 'badge-unknown'
      };
    }
    
    // Default for unrecognized sources
    return {
      type: Classifications.UNVERIFIED,
      message: 'Unverified data source',
      icon: 'bi-info-circle',
      className: 'badge-unverified'
    };
  }
  
  /**
   * Create a badge element for the data source
   * 
   * @param {object} classification - Result from classify()
   * @param {object} options - Configuration options
   *   - inline: boolean (true for inline badge, false for banner)
   * @returns {HTMLElement} The indicator element
   */
  function createIndicator(classification, options = {}) {
    const inline = options.inline !== false;
    
    if (inline) {
      const badge = document.createElement('span');
      badge.className = `data-source-indicator badge-inline ${classification.className}`;
      badge.setAttribute('title', classification.message);
      badge.setAttribute('data-toggle', 'tooltip');
      badge.setAttribute('data-bs-placement', 'top');
      
      const icon = document.createElement('i');
      icon.className = `bi ${classification.icon} me-1`;
      
      const text = document.createElement('span');
      text.textContent = classification.type.toUpperCase();
      
      badge.appendChild(icon);
      badge.appendChild(text);
      
      // Initialize Bootstrap tooltip if available
      if (window.bootstrap && window.bootstrap.Tooltip) {
        new window.bootstrap.Tooltip(badge);
      }
      
      return badge;
    } else {
      const banner = document.createElement('div');
      banner.className = `data-source-banner banner-${classification.className.replace('badge-', '')} mb-3`;
      
      const icon = document.createElement('i');
      icon.className = `bi ${classification.icon}`;
      
      const textDiv = document.createElement('div');
      textDiv.className = 'data-source-banner-text';
      
      const title = document.createElement('div');
      title.className = 'data-source-banner-title';
      title.textContent = classification.message;
      
      if (classification.description) {
        const desc = document.createElement('p');
        desc.className = 'data-source-banner-description';
        desc.textContent = classification.description;
        textDiv.appendChild(desc);
      }
      
      textDiv.insertBefore(title, textDiv.firstChild);
      banner.appendChild(icon);
      banner.appendChild(textDiv);
      
      return banner;
    }
  }
  
  /**
   * Display an indicator in a container element
   * 
   * @param {HTMLElement} container - Target container
   * @param {object} classification - Result from classify()
   * @param {object} options - Configuration options
   */
  function displayIndicator(container, classification, options = {}) {
    if (!container) return;
    
    // Remove any existing indicator
    const existing = container.querySelector('.data-source-indicator, .data-source-banner');
    if (existing) {
      existing.remove();
    }
    
    // Create and insert new indicator
    const indicator = createIndicator(classification, options);
    
    if (options.position === 'prepend') {
      container.insertBefore(indicator, container.firstChild);
    } else {
      container.appendChild(indicator);
    }
  }
  
  /**
   * Extract _data_source from API response and validate it
   * 
   * @param {object} apiResponse - Response object from API
   * @returns {string|null} The _data_source field or null
   */
  function extractFromResponse(apiResponse) {
    if (!apiResponse || typeof apiResponse !== 'object') {
      return null;
    }
    
    return apiResponse._data_source || null;
  }
  
  /**
   * Update all analytics indicators on page when data is refreshed
   * 
   * @param {string} dataSourceField - The _data_source field value
   */
  function updatePageIndicators(dataSourceField) {
    const classification = classify(dataSourceField);
    
    // Find all indicator containers with data-analytics-source attribute
    const containers = document.querySelectorAll('[data-analytics-source-container]');
    containers.forEach(container => {
      displayIndicator(container, classification, { position: 'prepend' });
    });
  }
  
  // Public API
  return {
    Classifications: Classifications,
    classify: classify,
    createIndicator: createIndicator,
    displayIndicator: displayIndicator,
    extractFromResponse: extractFromResponse,
    updatePageIndicators: updatePageIndicators
  };
})();

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = AnalyticsDataSource;
}
