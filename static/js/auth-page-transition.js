(function () {
  'use strict';

  var root = document.documentElement;
  var currentPage = root.dataset.authPage;
  var storageKey = 'cfrms-auth-page-transition';

  if (currentPage !== 'login' && currentPage !== 'register') return;

  try {
    var savedTransition = window.sessionStorage.getItem(storageKey);
    window.sessionStorage.removeItem(storageKey);

    if (savedTransition) {
      var separator = savedTransition.indexOf('>');
      var fromPage = savedTransition.slice(0, separator);
      var toPage = savedTransition.slice(separator + 1);
      if (separator > 0 && toPage === currentPage) {
        root.dataset.authTransition = fromPage + '-to-' + toPage;
      }
    }
  } catch (error) {
    // The page still works as a normal link if session storage is unavailable.
  }

  document.addEventListener('click', function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    var target = event.target;
    var link = target && target.closest ? target.closest('[data-auth-transition-to]') : null;
    if (!link || link.hasAttribute('download') || (link.target && link.target.toLowerCase() !== '_self')) return;
    if (link.origin !== window.location.origin) return;

    var toPage = link.dataset.authTransitionTo;
    if ((toPage !== 'login' && toPage !== 'register') || toPage === currentPage) return;

    event.preventDefault();
    root.dataset.authLeaving = toPage;
    try {
      window.sessionStorage.setItem(storageKey, currentPage + '>' + toPage);
    } catch (error) {
      // Navigation continues with the outgoing animation if storage is unavailable.
    }

    var destination = link.href;
    window.setTimeout(function () {
      window.location.assign(destination);
    }, 300);
  });
}());
