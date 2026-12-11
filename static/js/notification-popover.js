(function () {
  var widget = document.getElementById('notificationWidget');
  var toggle = document.getElementById('notificationToggle');
  var popover = document.getElementById('notificationPopover');
  var list = document.getElementById('notificationPopoverList');
  var emptyState = document.getElementById('notificationPopoverEmpty');

  if (!widget || !toggle || !popover) return;

  function setOpen(open) {
    popover.hidden = !open;
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    toggle.classList.toggle('is-open', open);
  }

  toggle.addEventListener('click', function () {
    setOpen(popover.hidden);
  });

  document.addEventListener('click', function (event) {
    if (!popover.hidden && !widget.contains(event.target)) setOpen(false);
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !popover.hidden) {
      setOpen(false);
      toggle.focus();
    }
  });

  function updateUnreadCount(count) {
    count = Math.max(0, Number(count) || 0);
    var badge = document.getElementById('topbarNotificationBadge');
    var sidebarBadge = document.getElementById('sidebarUnreadNotificationBadge');
    var status = document.getElementById('notificationUnreadStatus');

    if (badge) {
      badge.textContent = count > 99 ? '99+' : String(count);
      badge.hidden = count === 0;
    }
    if (sidebarBadge) {
      sidebarBadge.textContent = count > 99 ? '99+' : String(count);
      sidebarBadge.setAttribute('aria-label', count + ' unread');
      sidebarBadge.hidden = count === 0;
    }
    toggle.setAttribute('aria-label', count
      ? 'Notifications, ' + count + ' unread'
      : 'Notifications');
    if (status) status.textContent = count ? count + ' unread' : 'No unread notifications';
  }

  function updateDeletedCount(count) {
    count = Math.max(0, Number(count) || 0);
    var badge = document.getElementById('settingsDeletedNotificationBadge');
    if (!badge) return;
    badge.textContent = String(count);
    badge.hidden = count === 0;
  }

  widget.addEventListener('submit', async function (event) {
    var form = event.target.closest('[data-notification-delete]');
    if (!form || typeof window.fetch !== 'function') return;

    event.preventDefault();
    var button = form.querySelector('button[type="submit"]');
    if (button) button.disabled = true;

    try {
      var response = await window.fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        credentials: 'same-origin',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'Accept': 'application/json'
        }
      });
      if (!response.ok) throw new Error('Could not move notification to recycle bin.');

      var result = await response.json();
      if (!result.deleted) throw new Error('Could not move notification to recycle bin.');

      var item = form.closest('[data-notification-item]');
      if (item) item.remove();
      updateUnreadCount(result.unread_count);
      updateDeletedCount(result.deleted_count);

      if (list && list.querySelectorAll('[data-notification-item]').length === 0) {
        list.hidden = true;
        if (emptyState) {
          emptyState.hidden = false;
          var title = document.getElementById('notificationEmptyTitle');
          var copy = document.getElementById('notificationEmptyCopy');
          if (Number(result.active_count) > 0) {
            if (title) title.textContent = 'More notifications';
            if (copy) copy.textContent = 'Open your full notifications list to see older updates.';
          } else {
            if (title) title.textContent = 'You’re all caught up';
            if (copy) copy.textContent = 'New notifications will appear here.';
          }
        }
      }

      var liveRegion = document.getElementById('notificationPopoverLive');
      if (liveRegion) liveRegion.textContent = 'Notification moved to the recycle bin.';
    } catch (error) {
      window.location.reload();
    }
  });
}());
