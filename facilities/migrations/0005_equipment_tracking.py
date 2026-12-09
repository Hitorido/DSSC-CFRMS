# Generated migration for equipment and amenity tracking

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('facilities', '0004_add_facility_details'),
    ]

    operations = [
        # Create EquipmentType model
        migrations.CreateModel(
            name='EquipmentType',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text='Equipment type name (e.g., Air Conditioner, Projector, WiFi Router)', max_length=100, unique=True)),
                ('description', models.TextField(blank=True, default='', help_text='Description of this equipment type')),
                ('is_amenity', models.BooleanField(default=False, help_text='If True, this is an amenity (not easily quantifiable); if False, it is equipment with quantity')),
                ('created_at', models.DateTimeField(auto_now_add=True, help_text='Timestamp when this equipment type was created')),
                ('updated_at', models.DateTimeField(auto_now=True, help_text='Timestamp when this equipment type was last updated')),
            ],
            options={
                'verbose_name': 'Equipment Type',
                'verbose_name_plural': 'Equipment Types',
                'ordering': ['name'],
            },
        ),
        # Create FacilityEquipment model
        migrations.CreateModel(
            name='FacilityEquipment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('quantity_total', models.PositiveIntegerField(default=0, help_text='Total number of this equipment in the facility')),
                ('quantity_functional', models.PositiveIntegerField(default=0, help_text='Number of functional units')),
                ('quantity_nonfunctional', models.PositiveIntegerField(default=0, help_text='Number of nonfunctional units')),
                ('quantity_maintenance_needed', models.PositiveIntegerField(default=0, help_text='Number of units requiring maintenance')),
                ('condition_status', models.CharField(choices=[('unknown', 'Unknown'), ('operational', 'Operational'), ('degraded', 'Degraded (Partially Working)'), ('nonfunctional', 'Nonfunctional'), ('maintenance_needed', 'Requires Maintenance')], default='unknown', help_text='Overall condition status of this equipment', max_length=30)),
                ('remarks', models.TextField(blank=True, default='', help_text='Optional notes about condition, issues, or maintenance history')),
                ('last_inspection_date', models.DateField(blank=True, help_text='Date of last inspection or condition assessment', null=True)),
                ('is_synthetic', models.BooleanField(default=False, help_text='True if this record was created by the synthetic data generator')),
                ('created_at', models.DateTimeField(auto_now_add=True, help_text='Timestamp when this equipment record was created')),
                ('updated_at', models.DateTimeField(auto_now=True, help_text='Timestamp when this equipment record was last updated')),
                ('equipment_type', models.ForeignKey(help_text='Type of equipment', on_delete=django.db.models.deletion.PROTECT, related_name='facility_installations', to='facilities.equipmenttype')),
                ('facility', models.ForeignKey(help_text='Facility where this equipment is located', on_delete=django.db.models.deletion.CASCADE, related_name='equipment_items', to='facilities.facility')),
            ],
            options={
                'verbose_name': 'Facility Equipment',
                'verbose_name_plural': 'Facility Equipment',
                'ordering': ['facility', 'equipment_type__name'],
            },
        ),
        # Add constraints
        migrations.AddConstraint(
            model_name='facilityequipment',
            constraint=models.CheckConstraint(condition=models.Q(('quantity_total__gte', 0)), name='fac_equip_qty_total_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='facilityequipment',
            constraint=models.CheckConstraint(condition=models.Q(('quantity_functional__gte', 0)), name='fac_equip_qty_functional_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='facilityequipment',
            constraint=models.CheckConstraint(condition=models.Q(('quantity_nonfunctional__gte', 0)), name='fac_equip_qty_nonfunctional_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='facilityequipment',
            constraint=models.CheckConstraint(condition=models.Q(('quantity_maintenance_needed__gte', 0)), name='fac_equip_qty_maintenance_nonneg'),
        ),
        # Add unique constraint
        migrations.AlterUniqueTogether(
            name='facilityequipment',
            unique_together={('facility', 'equipment_type')},
        ),
    ]
