from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from facilities.models import Facility, FacilityType


User = get_user_model()


class FacilityCreateViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='facility_admin',
            email='facility_admin@example.com',
            password='testpass123',
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.admin)
        self.url = reverse('facilities:facility_create')
        self.valid_data = {
            'name': 'New Conference Room',
            'location': 'Admin Building',
            'capacity': 30,
            'status': Facility.Status.AVAILABLE,
            'facility_type_name': 'Conference Room',
        }

    def test_create_post_creates_facility_and_new_type(self):
        response = self.client.post(self.url, self.valid_data)

        self.assertRedirects(
            response,
            reverse('facilities:facility_list'),
            fetch_redirect_response=False,
        )
        facility = Facility.objects.get(name='New Conference Room')
        self.assertEqual(facility.facility_type.name, 'Conference Room')

    def test_create_post_reuses_existing_type_case_insensitively(self):
        existing_type = FacilityType.objects.create(name='Conference Room')
        data = {**self.valid_data, 'facility_type_name': 'conference room'}

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 302)
        facility = Facility.objects.get(name='New Conference Room')
        self.assertEqual(facility.facility_type_id, existing_type.pk)
        self.assertEqual(FacilityType.objects.count(), 1)

    def test_create_post_without_type_renders_validation_error(self):
        data = {**self.valid_data}
        data.pop('facility_type_name')

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 200)
        self.assertIn('facility_type_name', response.context['form'].errors)
        self.assertFalse(Facility.objects.exists())

    def test_create_post_with_whitespace_type_renders_validation_error(self):
        data = {**self.valid_data, 'facility_type_name': '   '}

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 200)
        self.assertIn('facility_type_name', response.context['form'].errors)
        self.assertFalse(Facility.objects.exists())
