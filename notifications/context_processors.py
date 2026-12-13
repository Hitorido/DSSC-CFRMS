from django.db import OperationalError, ProgrammingError
from django.db.models import Count, Q

from .models import Notification


def unread_notification_count(request):
    """
    Context processor: injects notification counts and a recent preview into
    every template context for authenticated users.
    """
    empty_result = {
        'unread_notification_count': 0,
        'notification_total_count': 0,
        'notification_preview': [],
        'deleted_notification_count': 0,
    }
    if not request.user.is_authenticated:
        return empty_result

    recipient_notifications = Notification.objects.filter(recipient=request.user)
    try:
        counts = recipient_notifications.aggregate(
            unread=Count('pk', filter=Q(is_deleted=False, is_read=False)),
            active=Count('pk', filter=Q(is_deleted=False)),
            deleted=Count('pk', filter=Q(is_deleted=True)),
        )
        preview = list(
            recipient_notifications
            .filter(is_deleted=False)
            .select_related('reservation', 'reservation__facility')
            .order_by('-created_at')[:5]
        )
        return {
            'unread_notification_count': counts['unread'],
            'notification_total_count': counts['active'],
            'notification_preview': preview,
            'deleted_notification_count': counts['deleted'],
        }
    except (OperationalError, ProgrammingError):
        # Fallback when `is_deleted` has not been added to the database table yet.
        try:
            unread_count = recipient_notifications.filter(is_read=False).count()
            total_count = recipient_notifications.count()
            preview = list(
                recipient_notifications
                .select_related('reservation', 'reservation__facility')
                .order_by('-created_at')[:5]
            )
            return {
                'unread_notification_count': unread_count,
                'notification_total_count': total_count,
                'notification_preview': preview,
                'deleted_notification_count': 0,
            }
        except (OperationalError, ProgrammingError):
            return empty_result
