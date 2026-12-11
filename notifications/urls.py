from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_list_view, name='notification_list'),
    path('recycle-bin/', views.recycle_bin_view, name='recycle_bin'),
    path('<int:pk>/delete/', views.delete_notification_view, name='delete'),
    path('<int:pk>/restore/', views.restore_notification_view, name='restore'),
    path(
        '<int:pk>/delete-permanently/',
        views.permanently_delete_notification_view,
        name='delete_permanently',
    ),
    path('<int:pk>/read/', views.mark_notification_read_view, name='mark_read'),
    path('read-all/', views.mark_all_notifications_read_view, name='mark_all_read'),
]
