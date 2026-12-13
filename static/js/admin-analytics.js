/**
 * Admin Analytics Integration
 * 
 * Handles display of analytics data with data source indicators in the admin dashboard.
 * Automatically updates indicators when analytics data is refreshed.
 */

(function() {
  'use strict';
  
  /**
   * Initialize analytics data source indicators on page load
   */
  function initializeIndicators() {
    if (typeof AnalyticsDataSource === 'undefined') {
      console.warn('AnalyticsDataSource module not loaded');
    }

    // AnalyticsDataSource module loaded - available for programmatic calls
    // See AdminAnalytics.fetchAndDisplayAnalytics() for dynamic indicator updates
  }

  function initializeSectionJumps() {
    const navigation = document.querySelector('.admin-section-jumps');
    if (!navigation) return;

    const links = Array.from(navigation.querySelectorAll('[data-jump-target]'));
    const sections = links
      .map(link => document.getElementById(link.dataset.jumpTarget))
      .filter(Boolean);

    function activate(sectionId) {
      links.forEach(link => {
        const isActive = link.dataset.jumpTarget === sectionId;
        link.classList.toggle('is-active', isActive);
        if (isActive) {
          link.setAttribute('aria-current', 'location');
        } else {
          link.removeAttribute('aria-current');
        }
      });
    }

    if (!('IntersectionObserver' in window)) {
      activate(sections.length ? sections[0].id : '');
      return;
    }

    const observer = new IntersectionObserver(entries => {
      const visible = entries
        .filter(entry => entry.isIntersecting)
        .sort((left, right) => left.boundingClientRect.top - right.boundingClientRect.top);
      if (visible.length) activate(visible[0].target.id);
    }, {
      rootMargin: '-96px 0px -68% 0px',
      threshold: 0
    });

    sections.forEach(section => observer.observe(section));
    if (sections.length) activate(sections[0].id);
  }
  
  /**
   * Fetch analytics data from API endpoint and update indicators
   * 
   * @param {string} endpoint - The API endpoint path (e.g., '/api/analytics/facility-booking-intensity/')
   * @param {string} containerSelector - CSS selector for container to update
   */
  function fetchAndDisplayAnalytics(endpoint, containerSelector) {
    if (typeof AnalyticsDataSource === 'undefined') {
      console.error('AnalyticsDataSource module not loaded');
      return;
    }
    
    fetch(endpoint, {
      headers: {
        'Accept': 'application/json',
        'X-Requested-With': 'XMLHttpRequest'
      }
    })
    .then(response => {
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      return response.json();
    })
    .then(data => {
      // Extract _data_source field from response
      const dataSourceField = AnalyticsDataSource.extractFromResponse(data);
      
      // Classify and display
      if (dataSourceField) {
        const classification = AnalyticsDataSource.classify(dataSourceField);
        
        if (containerSelector) {
          const container = document.querySelector(containerSelector);
          if (container) {
            AnalyticsDataSource.displayIndicator(container, classification, { 
              inline: true,
              position: 'prepend' 
            });
          }
        } else {
          // Update all containers with analytics data
          updateAllIndicators(dataSourceField);
        }
      }
    })
    .catch(error => {
      console.warn('Failed to fetch analytics data:', error);
      // Fail gracefully - don't break the page
    });
  }
  
  /**
   * Update all analytics indicators with the same data source
   * 
   * @param {string} dataSourceField - The _data_source field value
   */
  function updateAllIndicators(dataSourceField) {
    if (typeof AnalyticsDataSource === 'undefined') {
      return;
    }
    
    const classification = AnalyticsDataSource.classify(dataSourceField);
    const containers = document.querySelectorAll('[data-analytics-source-container]');
    
    containers.forEach(container => {
      AnalyticsDataSource.displayIndicator(container, classification, { 
        inline: true,
        position: 'prepend' 
      });
    });
  }
  
  /**
   * Create a data source banner for use at the top of analytics sections
   * 
   * @param {string} dataSourceField - The _data_source field value
   * @returns {HTMLElement|null} The banner element, or null if no source specified
   */
  function createDataSourceBanner(dataSourceField) {
    if (typeof AnalyticsDataSource === 'undefined' || !dataSourceField) {
      return null;
    }
    
    const classification = AnalyticsDataSource.classify(dataSourceField);
    return AnalyticsDataSource.createIndicator(classification, { inline: false });
  }
  
  /**
   * Handle the case where analytics data is not available
   * 
   * @param {string} containerSelector - CSS selector for container
   * @param {string} message - Optional custom message
   */
  function showAnalyticsUnavailable(containerSelector, message) {
    const container = document.querySelector(containerSelector);
    if (!container) return;
    
    const banner = document.createElement('div');
    banner.className = 'alert alert-warning';
    banner.innerHTML = `
      <i class="bi bi-exclamation-triangle me-2"></i>
      <strong>Analytics Not Available:</strong> ${message || 'Unable to load analytics data at this time.'}
    `;
    
    container.insertBefore(banner, container.firstChild);
  }
  
  // Initialize on DOM ready
  document.addEventListener('DOMContentLoaded', function() {
    initializeIndicators();
    initializeSectionJumps();
  });
  
  // Export public API
  window.AdminAnalytics = {
    fetchAndDisplayAnalytics: fetchAndDisplayAnalytics,
    updateAllIndicators: updateAllIndicators,
    createDataSourceBanner: createDataSourceBanner,
    showAnalyticsUnavailable: showAnalyticsUnavailable
  };
})();
