from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import ClinicProfile, PatientProfile, User
from catalog.models import MedicalService


class AccountsAndCatalogTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin_test',
            password='Password123!',
            role=User.ROLE_ADMIN,
            is_staff=True,
        )
        self.patient_user = User.objects.create_user(
            username='pat1',
            password='Password123!',
            role=User.ROLE_PATIENT,
        )
        self.patient = PatientProfile.objects.create(
            user=self.patient_user,
            full_name='Тестов Пациент',
            phone='+996555111222',
        )
        self.clinic_user = User.objects.create_user(
            username='clin1',
            password='Password123!',
            role=User.ROLE_CLINIC,
        )
        self.clinic = ClinicProfile.objects.create(
            user=self.clinic_user,
            name='Клиника Тест',
            city='Бишкек',
            address='ул. Чуй, 1',
            phone='+996555333444',
        )
        self.service = MedicalService.objects.create(
            clinic=self.clinic,
            name='МРТ тест',
            category='Диагностика',
            price=10000,
        )

    def test_registration_rejects_privileged_roles(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'hacker',
                'email': 'hacker@example.com',
                'phone': '+996700000000',
                'role': 'admin',
                'display_name': 'Хакер',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='hacker').exists())

    def test_registration_patient_creates_profile(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'new_pat',
                'email': 'new@example.com',
                'phone': '+996700123123',
                'role': 'patient',
                'display_name': 'Алиев Али',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='new_pat')
        self.assertEqual(user.role, User.ROLE_PATIENT)
        self.assertTrue(PatientProfile.objects.filter(user=user).exists())

    def test_blocked_user_cannot_login(self):
        self.patient_user.is_blocked = True
        self.patient_user.save()
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'pat1', 'password': 'Password123!'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse('_auth_user_id' in self.client.session)

    def test_admin_can_toggle_block_and_patient_cannot_access_admin_panel(self):
        self.client.login(username='pat1', password='Password123!')
        res_forbidden = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(res_forbidden.status_code, 403)

        self.client.login(username='admin_test', password='Password123!')
        res_block = self.client.post(reverse('accounts:admin_user_toggle_block', args=[self.patient_user.pk]))
        self.assertEqual(res_block.status_code, 302)
        self.patient_user.refresh_from_db()
        self.assertTrue(self.patient_user.is_blocked)

    def test_catalog_search_and_clinic_service_crud(self):
        res_services = self.client.get(reverse('catalog:services_list'), {'q': 'МРТ'})
        self.assertEqual(res_services.status_code, 200)
        self.assertContains(res_services, 'МРТ тест')

        self.client.login(username='clin1', password='Password123!')
        res_add = self.client.post(
            reverse('catalog:clinic_service_create'),
            {
                'name': 'УЗИ сердца',
                'category': 'Диагностика',
                'price': '2500.00',
                'duration_info': '30 мин',
                'description': 'Точное УЗИ',
                'is_active': True,
            },
        )
        self.assertEqual(res_add.status_code, 302)
        self.assertTrue(MedicalService.objects.filter(name='УЗИ сердца', clinic=self.clinic).exists())
