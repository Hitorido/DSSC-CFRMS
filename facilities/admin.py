from django.contrib import admin
from django.db import ProgrammingError
from .models import Facility, FacilityMaintenance, FacilityType, EquipmentType, FacilityEquipment


@admin.register(EquipmentType)
class EquipmentTypeAdmin(admin.ModelAdmin):
    """Admin configuration for equipment and amenity types."""
    list_display = ('name', 'is_amenity', 'description_truncated', 'created_at')
    list_filter = ('is_amenity', 'created_at')
    search_fields = ('name', 'description')
    ordering = ('name',)
    readonly_fields = ('created_at', 'updated_at')

    def description_truncated(self, obj):
        """Display truncated description in list view."""
        if obj.description:
            text = obj.description[:60]
            if len(obj.description) > 60:
                text += '...'
            return text
        return '(none)'
    description_truncated.short_description = 'Description'


class FacilityEquipmentInline(admin.TabularInline):
    """Inline admin for facility equipment."""
    model = FacilityEquipment
    extra = 1
    ordering = ('equipment_type__name',)
    readonly_fields = ('created_at', 'updated_at', 'operational_percentage')
    fields = (
        'equipment_type',
        'quantity_total',
        'quantity_functional',
        'quantity_nonfunctional',
        'quantity_maintenance_needed',
        'condition_status',
        'operational_percentage',
        'last_inspection_date',
        'remarks',
        'is_synthetic',
    )

    def operational_percentage(self, obj):
        """Display operational percentage."""
        return f"{obj.operational_percentage}%"
    operational_percentage.short_description = 'Operational %'


@admin.register(FacilityEquipment)
class FacilityEquipmentAdmin(admin.ModelAdmin):
    """Admin configuration for facility equipment records."""
    list_display = (
        'facility',
        'equipment_type',
        'quantity_total',
        'quantity_functional',
        'condition_status',
        'operational_pct_col',
        'last_inspection_date',
    )
    list_filter = ('condition_status', 'facility', 'equipment_type', 'last_inspection_date')
    search_fields = ('facility__name', 'equipment_type__name', 'remarks')
    ordering = ('facility__name', 'equipment_type__name')
    readonly_fields = ('created_at', 'updated_at', 'quantity_unknown', 'operational_percentage')
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('facility', 'equipment_type')
        }),
        ('Quantity Tracking', {
            'fields': (
                'quantity_total',
                'quantity_functional',
                'quantity_nonfunctional',
                'quantity_maintenance_needed',
                'quantity_unknown',
            ),
            'description': 'Track functional vs. nonfunctional units'
        }),
        ('Condition & Maintenance', {
            'fields': ('condition_status', 'operational_percentage', 'last_inspection_date', 'remarks')
        }),
        ('System', {
            'fields': ('created_at', 'updated_at', 'is_synthetic'),
            'classes': ('collapse',)
        }),
    )

    def operational_pct_col(self, obj):
        """Display operational percentage in list view."""
        return f"{obj.operational_percentage}%"
    operational_pct_col.short_description = 'Operational %'

    def quantity_unknown(self, obj):
        """Display unknown quantity as read-only field."""
        return obj.quantity_unknown
    quantity_unknown.short_description = 'Unknown/Unaccounted For'


@admin.register(FacilityType)
class FacilityTypeAdmin(admin.ModelAdmin):
    """Admin configuration for facility categories."""
    list_display = ('name', 'description', 'created_at')
    search_fields = ('name', 'description')
    ordering = ('name',)


@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    """Admin configuration for individual campus facilities."""
    list_display = (
        'name',
        'capacity',
        'equipment_count',
        'status',
    )
    list_filter = ('facility_type', 'status', 'noise_level', 'has_wheelchair_access')
    search_fields = ('name', 'location', 'description', 'building_code')
    ordering = ('name',)
    readonly_fields = ('created_at', 'updated_at', 'avg_reservation_duration_display')
    inlines = [FacilityEquipmentInline]

    fieldsets = (
        ('Basic Information', {
            'fields': ('facility_type', 'name', 'location', 'status')
        }),
        ('Details', {
            'fields': ('capacity', 'description', 'noise_level', 'has_wheelchair_access')
        }),
        ('Equipment & Amenities', {
            'fields': ('equipment_list', 'hours_of_operation'),
            'description': 'Legacy equipment list (use Equipment section below for detailed tracking)'
        }),
        ('Location', {
            'fields': ('floor_number', 'building_code')
        }),
        ('Computed Analytics', {
            'fields': ('avg_reservation_duration_display', 'equipment_count_display'),
            'description': 'Read-only values computed from reservation and equipment data'
        }),
        ('System', {
            'fields': ('created_at', 'updated_at', 'is_synthetic'),
            'classes': ('collapse',)
        }),
    )

    def equipment_truncated(self, obj):
        """Display truncated equipment list in list view."""
        if obj.equipment_list:
            text = obj.equipment_list[:50]
            if len(obj.equipment_list) > 50:
                text += '...'
            return text
        return '(none)'
    equipment_truncated.short_description = 'Equipment'

    def equipment_count(self, obj):
        """Display count of equipment records in list view."""
        try:
            count = obj.equipment_items.count()
            if count == 0:
                return '—'
            return count
        except (AttributeError, ProgrammingError):
            # AttributeError: if equipment_items related manager doesn't exist
            # ProgrammingError: if facilities_facilityequipment table doesn't exist (migration 0005 not applied)
            return '—'
    equipment_count.short_description = 'Equipment Items'

    def equipment_count_display(self, obj):
        """Display equipment count as read-only field."""
        try:
            count = obj.equipment_items.count()
            if count == 0:
                return 'No equipment records'
            items = obj.equipment_items.select_related('equipment_type')
            summary = []
            for item in items:
                summary.append(f"{item.equipment_type.name}: {item.quantity_functional}/{item.quantity_total} operational")
            return ', '.join(summary)
        except (AttributeError, ProgrammingError):
            # AttributeError: if equipment_items related manager doesn't exist
            # ProgrammingError: if facilities_facilityequipment table doesn't exist (migration 0005 not applied)
            return 'Equipment table not yet migrated'
    equipment_count_display.short_description = 'Equipment Status'

    def avg_reservation_duration_display(self, obj):
        """Display average reservation duration in admin."""
        duration = obj.avg_reservation_duration
        if duration is None:
            return '(no reservations)'
        hours = duration.total_seconds() / 3600
        minutes = (duration.total_seconds() % 3600) / 60
        if hours == 0:
            return f'{int(minutes)} minutes'
        elif minutes == 0:
            return f'{int(hours)} hours'
        else:
            return f'{int(hours)}h {int(minutes)}m'
    avg_reservation_duration_display.short_description = 'Avg Reservation Duration'
    avg_reservation_duration_display.allow_tags = True


@admin.register(FacilityMaintenance)
class FacilityMaintenanceAdmin(admin.ModelAdmin):
    """Admin configuration for facility maintenance windows."""
    list_display = (
        'pk',
        'facility',
        'title',
        'maintenance_date',
        'start_time',
        'end_time',
        'status',
        'created_by',
        'created_at',
    )
    list_filter = ('status', 'facility', 'maintenance_date')
    search_fields = ('title', 'description', 'facility__name')
    ordering = ('-maintenance_date', '-start_time')
    readonly_fields = ('created_by', 'created_at', 'updated_at')
    date_hierarchy = 'maintenance_date'

    def save_model(self, request, obj, form, change):
        """Assign created_by from the logged-in admin user on creation."""
        if not change and obj.created_by is None:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
