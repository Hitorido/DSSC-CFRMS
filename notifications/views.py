from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from config.list_utils import filter_query_string, paginate_queryset
from .models import Notification


@login_required
def notification_list_view(request):
    """
    Display all notifications belonging to the currently authenticated user,
    newest first. All authenticated users (any role) may access this view.

    Security: QuerySet is always scoped to request.user — the user identity
    comes from the server-side session, never from URL parameters or POST data.

    Backend-Frontend Contract:
    - Template: 'notifications/notification_list.html'
    - Context:
        - notifications: current page of Notification rows for request.user
        - page_obj / paginator / page_range_choices: pagination metadata
    """
    notifications = (
        Notification.objects
        .filter(recipient=request.user, is_deleted=False)
        .select_related('reservation', 'reservation__facility', 'reservation__requested_by')
        .order_by('-created_at')
    )
    search = request.GET.get('search', '').strip()
    if search:
        notifications = notifications.filter(
            Q(message__icontains=search)
            | Q(reservation__facility__name__icontains=search)
        )

    pagination = paginate_queryset(notifications, request.GET.get('page'))
    return render(request, 'notifications/notification_list.html', {
        'notifications': pagination['page_obj'],
        'filters': {'search': search},
        'filter_query': filter_query_string(request),
        **pagination,
    })


@login_required
def mark_notification_read_view(request, pk):
    """
    Mark a single notification as read.

    POST-only: GET returns 405. State changes must not be triggered by link
    pre-fetching or browser navigation.

    Object-level ownership: only the recipient may mark their own notification
    as read. Any attempt to act on another user's notification returns 403.
    This prevents IDOR — a user cannot mark someone else's notification read
    by guessing or enumerating notification PKs in the URL.

    Backend-Frontend Contract:
    - No dedicated template; POSTs from notification_list.
    - On success: redirect to notification_list.
    """
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    notification = get_object_or_404(Notification, pk=pk, is_deleted=False)

    if notification.recipient != request.user:
        raise PermissionDenied('You can only manage your own notifications.')

    notification.is_read = True
    notification.save()

    return redirect('notifications:notification_list')


@login_required
def mark_all_notifications_read_view(request):
    """
    Mark all of the current user's unread notifications as read in one action.

    POST-only: GET returns 405.

    Security: update is always scoped to recipient=request.user. The
    QuerySet never touches another user's notifications regardless of what
    is in the POST body.

    Backend-Frontend Contract:
    - No dedicated template; POSTs from notification_list.
    - On success: redirect to notification_list.
    """
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    Notification.objects.filter(
        recipient=request.user,
        is_read=False,
        is_deleted=False,
    ).update(is_read=True)

    return redirect('notifications:notification_list')


def _safe_return_url(request):
    """Return a same-host redirect target from a notification form."""
    next_url = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse('home')


@login_required
def delete_notification_view(request, pk):
    """Move one of the current user's notifications to the recycle bin."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    notification = get_object_or_404(
        Notification,
        pk=pk,
        recipient=request.user,
        is_deleted=False,
    )
    notification.is_deleted = True
    notification.deleted_at = timezone.now()
    notification.save(update_fields=['is_deleted', 'deleted_at'])

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        counts = Notification.objects.filter(recipient=request.user).aggregate(
            unread=Count('pk', filter=Q(is_deleted=False, is_read=False)),
            active=Count('pk', filter=Q(is_deleted=False)),
            deleted=Count('pk', filter=Q(is_deleted=True)),
        )
        return JsonResponse({
            'deleted': True,
            'unread_count': counts['unread'],
            'active_count': counts['active'],
            'deleted_count': counts['deleted'],
        })

    return redirect(_safe_return_url(request))


@login_required
def recycle_bin_view(request):
    """Show deleted notifications owned by the signed-in user."""
    notifications = (
        Notification.objects
        .filter(recipient=request.user, is_deleted=True)
        .select_related('reservation', 'reservation__facility')
        .order_by('-deleted_at', '-created_at')
    )
    pagination = paginate_queryset(notifications, request.GET.get('page'))
    return render(request, 'notifications/recycle_bin.html', {
        'notifications': pagination['page_obj'],
        **pagination,
    })


@login_required
def restore_notification_view(request, pk):
    """Restore one of the current user's notifications from the recycle bin."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    notification = get_object_or_404(
        Notification,
        pk=pk,
        recipient=request.user,
        is_deleted=True,
    )
    notification.is_deleted = False
    notification.deleted_at = None
    notification.save(update_fields=['is_deleted', 'deleted_at'])
    messages.success(request, 'Notification restored.')
    return redirect('notifications:recycle_bin')


@login_required
def permanently_delete_notification_view(request, pk):
    """Permanently remove one of the current user's binned notifications."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    notification = get_object_or_404(
        Notification,
        pk=pk,
        recipient=request.user,
        is_deleted=True,
    )
    notification.delete()
    messages.success(request, 'Notification permanently deleted.')
    return redirect('notifications:recycle_bin')
