from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class EquipmentType(models.Model):
    """
    Categorizes types of equipment and amenities available in facilities.
    
    Examples: AC, Electric Fan, Electrical Outlets, WiFi, Projector, etc.
    """
    name = models.CharField(
        max_length=100,
        unique=True,
        help_text='Equipment type name (e.g., Air Conditioner, Projector, WiFi Router)',
    )
    description = models.TextField(
        blank=True,
        default='',
        help_text='Description of this equipment type',
    )
    is_amenity = models.BooleanField(
        default=False,
        help_text='If True, this is an amenity (not easily quantifiable); if False, it is equipment with quantity',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when this equipment type was created',
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when this equipment type was last updated',
    )

    class Meta:
        verbose_name = 'Equipment Type'
        verbose_name_plural = 'Equipment Types'
        ordering = ['name']

    def __str__(self):
        return self.name


class FacilityEquipment(models.Model):
    """
    Tracks specific equipment instances at a facility.
    
    For each piece of equipment, tracks:
    - Quantity available (total)
    - Quantity functional
    - Quantity nonfunctional
    - Maintenance-needed quantity
    - Condition status
    - Optional remarks
    """
    
    class ConditionStatus(models.TextChoices):
        UNKNOWN = 'unknown', 'Unknown'
        OPERATIONAL = 'operational', 'Operational'
        DEGRADED = 'degraded', 'Degraded (Partially Working)'
        NONFUNCTIONAL = 'nonfunctional', 'Nonfunctional'
        MAINTENANCE_NEEDED = 'maintenance_needed', 'Requires Maintenance'

    facility = models.ForeignKey(
        'Facility',
        on_delete=models.CASCADE,
        related_name='equipment_items',
        help_text='Facility where this equipment is located',
    )
    equipment_type = models.ForeignKey(
        EquipmentType,
        on_delete=models.PROTECT,
        related_name='facility_installations',
        help_text='Type of equipment',
    )
    quantity_total = models.PositiveIntegerField(
        default=0,
        help_text='Total number of this equipment in the facility',
    )
    quantity_functional = models.PositiveIntegerField(
        default=0,
        help_text='Number of functional units',
    )
    quantity_nonfunctional = models.PositiveIntegerField(
        default=0,
        help_text='Number of nonfunctional units',
    )
    quantity_maintenance_needed = models.PositiveIntegerField(
        default=0,
        help_text='Number of units requiring maintenance',
    )
    condition_status = models.CharField(
        max_length=30,
        choices=ConditionStatus.choices,
        default=ConditionStatus.UNKNOWN,
        help_text='Overall condition status of this equipment',
    )
    remarks = models.TextField(
        blank=True,
        default='',
        help_text='Optional notes about condition, issues, or maintenance history',
    )
    last_inspection_date = models.DateField(
        null=True,
        blank=True,
        help_text='Date of last inspection or condition assessment',
    )
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this record was created by the synthetic data generator',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when this equipment record was created',
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when this equipment record was last updated',
    )

    class Meta:
        verbose_name = 'Facility Equipment'
        verbose_name_plural = 'Facility Equipment'
        ordering = ['facility', 'equipment_type__name']
        unique_together = ('facility', 'equipment_type')
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_total__gte=0),
                name='fac_equip_qty_total_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(quantity_functional__gte=0),
                name='fac_equip_qty_functional_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(quantity_nonfunctional__gte=0),
                name='fac_equip_qty_nonfunctional_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(quantity_maintenance_needed__gte=0),
                name='fac_equip_qty_maintenance_nonneg',
            ),
        ]

    def clean(self):
        """Validate that quantities are consistent."""
        errors = {}
        
        # functional + nonfunctional + maintenance_needed should not exceed total
        accounted_for = self.quantity_functional + self.quantity_nonfunctional + self.quantity_maintenance_needed
        if accounted_for > self.quantity_total:
            errors['quantity_total'] = (
                f'Functional ({self.quantity_functional}) + Nonfunctional ({self.quantity_nonfunctional}) '
                f'+ Maintenance Needed ({self.quantity_maintenance_needed}) = {accounted_for} '
                f'exceeds total ({self.quantity_total})'
            )
        
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        """Run validation before saving."""
        self.clean()
        super().save(*args, **kwargs)

    @property
    def quantity_unknown(self):
        """Return quantity not accounted for in known states."""
        return self.quantity_total - (
            self.quantity_functional + self.quantity_nonfunctional + self.quantity_maintenance_needed
        )

    @property
    def operational_percentage(self):
        """Return percentage of equipment that is functional (0-100)."""
        if self.quantity_total == 0:
            return 0
        return round((self.quantity_functional / self.quantity_total) * 100, 1)

    @property
    def has_equipment(self):
        """Return True if facility has any quantity of this equipment."""
        return self.quantity_total > 0

    def __str__(self):
        return f"{self.facility.name} - {self.equipment_type.name} ({self.quantity_functional}/{self.quantity_total} functional)"


class FacilityType(models.Model):
    """
    Categorizes campus facilities (e.g., Classroom, Laboratory, Auditorium, Conference Room).
    Normalizes facility classification across DSSC campus.
    """
    name = models.CharField(
        max_length=100,
        unique=True,
        help_text='Unique name of the facility category (e.g., Computer Laboratory, Auditorium).',
    )
    description = models.TextField(
        blank=True,
        default='',
        help_text='Optional summary of what this category encompasses.',
    )
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this record was created by the synthetic data generator.',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when this facility type was created.',
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when this facility type was last updated.',
    )

    class Meta:
        verbose_name = 'Facility Type'
        verbose_name_plural = 'Facility Types'
        ordering = ['name']

    def __str__(self):
        return self.name


class Facility(models.Model):
    """
    Represents a specific physical facility or venue at DSSC that can be reserved.
    """

    class Status(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        UNAVAILABLE = 'UNAVAILABLE', 'Unavailable'
        MAINTENANCE = 'MAINTENANCE', 'Under Maintenance'

    class NoiseLevel(models.TextChoices):
        SILENT = 'silent', 'Silent'
        LOW = 'low', 'Low'
        MEDIUM = 'medium', 'Medium'
        HIGH = 'high', 'High'

    facility_type = models.ForeignKey(
        FacilityType,
        on_delete=models.PROTECT,
        related_name='facilities',
        help_text='Category of this facility. Protected from deletion if facilities exist.',
    )
    name = models.CharField(
        max_length=150,
        unique=True,
        help_text='Unique facility name or room identifier (e.g., IT ComLab 1, DSSC Gymnasium).',
    )
    location = models.CharField(
        max_length=200,
        help_text='Physical campus location (e.g., Admin Building 2nd Floor, Main Campus Ground).',
    )
    capacity = models.PositiveIntegerField(
        validators=[MinValueValidator(1, message='Capacity must be at least 1 person.')],
        help_text='Maximum seating or occupant capacity. Must be at least 1.',
    )
    description = models.TextField(
        blank=True,
        default='',
        help_text='Details on amenities, equipment, projectors, or special usage policies.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        help_text='Current physical operational status (AVAILABLE, UNAVAILABLE, MAINTENANCE).',
    )
    # Enhanced facility details for analytics
    equipment_list = models.TextField(
        blank=True,
        default='',
        help_text='Comma-separated list of equipment (e.g., "Projector, Whiteboard, A/C")',
    )
    hours_of_operation = models.CharField(
        max_length=200,
        blank=True,
        default='8am-6pm',
        help_text='Operating hours (e.g., "8am-6pm weekdays, 9am-5pm weekends")',
    )
    noise_level = models.CharField(
        max_length=20,
        choices=NoiseLevel.choices,
        blank=True,
        default=NoiseLevel.LOW,
        help_text='Noise level classification for amenity filtering',
    )
    floor_number = models.IntegerField(
        blank=True,
        null=True,
        help_text='Building floor number (e.g., 2 for 2nd floor)',
    )
    building_code = models.CharField(
        max_length=10,
        blank=True,
        default='',
        help_text='Building identifier (e.g., "ADMIN", "SCI")',
    )
    has_wheelchair_access = models.BooleanField(
        default=True,
        help_text='Indicates wheelchair accessibility',
    )
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this record was created by the synthetic data generator.',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when this facility was registered.',
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when this facility details were last updated.',
    )

    class Meta:
        verbose_name = 'Facility'
        verbose_name_plural = 'Facilities'
        ordering = ['name']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gt=0),
                name='facility_capacity_gt_zero',
            ),
        ]
        indexes = [
            models.Index(fields=['noise_level', 'capacity'], name='fac_noise_capacity_idx'),
            models.Index(fields=['building_code', 'floor_number'], name='fac_building_floor_idx'),
        ]

    def __str__(self):
        return f"{self.name} ({self.location}) - Cap: {self.capacity}"

    @property
    def is_operational(self):
        """Returns True if the facility is physically available for reservations."""
        return self.status == self.Status.AVAILABLE

    @property
    def avg_reservation_duration(self):
        """
        Compute the average duration of completed/approved reservations.
        Returns a timedelta object representing the average duration.
        Returns None if no reservations exist.
        """
        from django.db.models import Avg, F, ExpressionWrapper, DurationField
        from reservations.models import Reservation
        from datetime import timedelta

        reservations = Reservation.objects.filter(
            facility=self,
            status__in=['APPROVED', 'COMPLETED'],
        )

        if not reservations.exists():
            return None

        # Calculate average duration using ExpressionWrapper
        result = reservations.aggregate(
            avg_duration=Avg(
                ExpressionWrapper(
                    F('end_time') - F('start_time'),
                    output_field=DurationField(),
                )
            )
        )

        return result['avg_duration']


class FacilityMaintenance(models.Model):
    """
    Represents a scheduled maintenance window for a specific facility.

    Distinct from Facility.status (permanent operational gate):
    - Facility.status = MAINTENANCE  → facility is globally unavailable indefinitely
    - FacilityMaintenance (SCHEDULED) → facility is blocked only during a specific
      date/time window; the facility may still be reservable outside that window

    Both mechanisms coexist and are enforced independently:
    - Facility.status is checked in Reservation.clean() step 4
    - FacilityMaintenance is checked in Reservation.clean() step 6

    Lifecycle: SCHEDULED → COMPLETED or CANCELLED (both terminal)
    Only SCHEDULED records actively block reservation slots.
    """

    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    # Only SCHEDULED records block reservation time slots.
    # COMPLETED and CANCELLED are historical records only.
    BLOCKING_STATUSES = [Status.SCHEDULED]

    facility = models.ForeignKey(
        Facility,
        on_delete=models.PROTECT,
        related_name='maintenance_records',
        help_text=(
            'Facility this maintenance window applies to. '
            'PROTECT: a facility cannot be deleted while maintenance records exist.'
        ),
    )
    title = models.CharField(
        max_length=200,
        help_text='Short description of the maintenance work (e.g. "Annual electrical inspection").',
    )
    description = models.TextField(
        blank=True,
        default='',
        help_text='Optional details about the maintenance scope, technicians, or notes.',
    )
    maintenance_date = models.DateField(
        help_text='Date on which the maintenance window occurs.',
    )
    start_time = models.TimeField(
        help_text='Start time of the maintenance window.',
    )
    end_time = models.TimeField(
        help_text='End time of the maintenance window (must be later than start time).',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        help_text='Current lifecycle status of this maintenance record.',
    )
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this record was created by the synthetic data generator.',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_maintenance_records',
        help_text=(
            'Staff or Admin who scheduled this maintenance. '
            'Retained as null if the user account is later deleted.'
        ),
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when this maintenance record was created.',
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when this maintenance record was last updated.',
    )

    class Meta:
        verbose_name = 'Facility Maintenance'
        verbose_name_plural = 'Facility Maintenance Records'
        ordering = ['-maintenance_date', '-start_time']
        constraints = [
            # Database-level guard: end_time must always be strictly after start_time.
            # Mirrors the equivalent constraint on the Reservation model.
            # Even if clean() is bypassed, the DB refuses the write.
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F('start_time')),
                name='maintenance_end_after_start',
            ),
        ]
        indexes = [
            # Composite index mirroring res_fac_date_status_idx on Reservation.
            # Supports the overlap query: facility_id = X AND maintenance_date = Y AND status = SCHEDULED
            models.Index(
                fields=['facility', 'maintenance_date', 'status'],
                name='maint_fac_date_status_idx',
            ),
        ]

    def __str__(self):
        return (
            f"Maintenance: {self.facility.name} on {self.maintenance_date} "
            f"({self.start_time.strftime('%H:%M')} \u2013 {self.end_time.strftime('%H:%M')}) "
            f"[{self.get_status_display()}]"
        )

    # ------------------------------------------------------------------
    # Status check convenience properties
    # ------------------------------------------------------------------

    @property
    def is_scheduled(self):
        """Returns True if this maintenance window is still scheduled (active)."""
        return self.status == self.Status.SCHEDULED

    @property
    def is_completed(self):
        """Returns True if this maintenance has been marked completed."""
        return self.status == self.Status.COMPLETED

    @property
    def is_cancelled(self):
        """Returns True if this maintenance window was cancelled."""
        return self.status == self.Status.CANCELLED

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def clean(self):
        """
        Validate maintenance record business rules before every save.

        Rules:
        1. Title must not be blank.
        2. end_time must be strictly after start_time.
        3. (Only when SCHEDULED) Must not overlap another SCHEDULED maintenance
           on the same facility and date.
        4. (Only when SCHEDULED) Must not conflict with an existing blocking
           reservation (PENDING or APPROVED) on the same facility and date.
           Policy: reject the maintenance creation; do NOT cancel the reservation.

        Deferred imports inside this method avoid a circular import:
        facilities.models is imported by reservations.models at module level,
        so facilities.models must NOT import from reservations.models at the
        top of the file — only inside a function body at call time.
        """
        super().clean()
        errors = {}

        # 1. Title validation
        if not self.title or not self.title.strip():
            errors['title'] = 'A title describing the maintenance work is required.'

        # 2. Time range: end_time must be strictly after start_time
        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                errors['end_time'] = 'End time must be later than start time.'

        # 3 & 4. Scheduling conflicts — only relevant when status is SCHEDULED
        if self.status in self.BLOCKING_STATUSES:
            if self.facility_id and self.maintenance_date and self.start_time and self.end_time:

                # 3. Overlapping SCHEDULED maintenance on same facility/date
                overlapping_maintenance = FacilityMaintenance.objects.filter(
                    facility_id=self.facility_id,
                    maintenance_date=self.maintenance_date,
                    status=self.Status.SCHEDULED,
                    start_time__lt=self.end_time,
                    end_time__gt=self.start_time,
                )
                if self.pk:
                    overlapping_maintenance = overlapping_maintenance.exclude(pk=self.pk)

                if overlapping_maintenance.exists():
                    conflict = overlapping_maintenance.first()
                    errors['__all__'] = (
                        f'Overlaps with an existing scheduled maintenance window '
                        f'({conflict.start_time.strftime("%H:%M")} \u2013 '
                        f'{conflict.end_time.strftime("%H:%M")}).'
                    )

                # 4. Conflict with existing blocking reservations
                if '__all__' not in errors:
                    from reservations.models import Reservation
                    blocking_reservations = Reservation.objects.filter(
                        facility_id=self.facility_id,
                        reservation_date=self.maintenance_date,
                        status__in=Reservation.BLOCKING_STATUSES,
                        start_time__lt=self.end_time,
                        end_time__gt=self.start_time,
                    )
                    if blocking_reservations.exists():
                        conflict = blocking_reservations.first()
                        errors['__all__'] = (
                            f'Cannot schedule maintenance. An existing '
                            f'{conflict.get_status_display().lower()} reservation '
                            f'({conflict.start_time.strftime("%H:%M")} \u2013 '
                            f'{conflict.end_time.strftime("%H:%M")}) '
                            f'conflicts with this window.'
                        )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        """
        Always run full_clean() before saving to the database.

        full_clean() calls:
          1. clean_fields()     — per-field validation (max_length, blank, etc.)
          2. clean()            — our custom business rules above
          3. validate_unique()  — uniqueness constraints
          4. validate_constraints() — model-level Meta constraints (CheckConstraint etc.)

        Mirrors the identical pattern on Reservation.save().
        """
        self.full_clean()
        super().save(*args, **kwargs)

    # ------------------------------------------------------------------
    # Lifecycle methods
    # ------------------------------------------------------------------

    def complete(self):
        """
        Mark this maintenance window as completed.
        Only valid when current status is SCHEDULED.
        """
        if self.status != self.Status.SCHEDULED:
            raise ValidationError('Only scheduled maintenance can be marked as completed.')
        self.status = self.Status.COMPLETED
        self.save()

    def cancel(self):
        """
        Cancel this scheduled maintenance window.
        Only valid when current status is SCHEDULED.
        """
        if self.status != self.Status.SCHEDULED:
            raise ValidationError('Only scheduled maintenance can be cancelled.')
        self.status = self.Status.CANCELLED
        self.save()
