from decimal import Decimal
import tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import ClinicProfile, PatientProfile, User
from catalog.models import MedicalService
from credits.models import ClinicPayout, CreditApplication, CreditContract, Payment, PaymentSchedule
from credits.services import calculate_annuity


@override_settings(MEDIA_ROOT=tempfile.gettempdir())
class CreditWorkflowTests(TestCase):
    def setUp(self):
        self.patient1_user = User.objects.create_user(
            username='patient1',
            password='Password123!',
            role=User.ROLE_PATIENT,
        )
        self.patient1 = PatientProfile.objects.create(
            user=self.patient1_user,
            full_name='Азамат Тестов',
            phone='+996700111111',
            monthly_income=Decimal('70000.00'),
        )

        self.patient2_user = User.objects.create_user(
            username='patient2',
            password='Password123!',
            role=User.ROLE_PATIENT,
        )
        self.patient2 = PatientProfile.objects.create(
            user=self.patient2_user,
            full_name='Другой Пациент',
            phone='+996700222222',
            monthly_income=Decimal('30000.00'),
        )

        self.clinic_user = User.objects.create_user(
            username='clinic1',
            password='Password123!',
            role=User.ROLE_CLINIC,
        )
        self.clinic = ClinicProfile.objects.create(
            user=self.clinic_user,
            name='ДентЛайф Тест',
            city='Бишкек',
            address='ул. Киевская, 10',
            phone='+996312000111',
        )
        self.service = MedicalService.objects.create(
            clinic=self.clinic,
            name='Имплантация',
            category='Стоматология',
            price=Decimal('45000.00'),
        )

        self.bank_user = User.objects.create_user(
            username='bank1',
            password='Password123!',
            role=User.ROLE_BANK,
        )
        self.admin_user = User.objects.create_user(
            username='admin1',
            password='Password123!',
            role=User.ROLE_ADMIN,
            is_staff=True,
        )

    def test_annuity_calculation_accuracy(self):
        res = calculate_annuity(Decimal('12000.00'), Decimal('18.00'), 12)
        self.assertEqual(res['monthly_payment'], Decimal('1100.16'))
        self.assertGreater(res['total_payment'], Decimal('12000.00'))
        self.assertEqual(res['overpayment'], res['total_payment'] - Decimal('12000.00'))

    def test_end_to_end_credit_lifecycle_and_isolation(self):
        # 1. Пациент создаёт и отправляет заявку
        self.client.login(username='patient1', password='Password123!')
        res = self.client.post(
            reverse('credits:application_create'),
            {
                'clinic': self.clinic.pk,
                'service': self.service.pk,
                'requested_amount': '45000.00',
                'term_months': '12',
                'monthly_income': '70000.00',
                'applicant_full_name': 'Азамат Тестов',
                'applicant_phone': '+996700111111',
                'applicant_passport': 'ID 111222',
                'action': 'submit',
            },
        )
        self.assertEqual(res.status_code, 302)
        app = CreditApplication.objects.get()
        self.assertEqual(app.status, CreditApplication.STATUS_PENDING)
        self.assertIsNotNone(app.scoring_score)
        self.assertEqual(app.scoring_recommendation, CreditApplication.REC_APPROVED)

        # 2. Второй пациент не имеет доступа к чужой заявке
        self.client.login(username='patient2', password='Password123!')
        res_other = self.client.get(reverse('credits:patient_application_detail', args=[app.pk]))
        self.assertEqual(res_other.status_code, 404)

        # 3. Сотрудник банка запрашивает дополнительные документы
        self.client.login(username='bank1', password='Password123!')
        res_req = self.client.post(
            reverse('credits:bank_request_documents', args=[app.pk]),
            {'bank_comment': 'Нужна справка о доходах'},
        )
        self.assertEqual(res_req.status_code, 302)
        app.refresh_from_db()
        self.assertEqual(app.status, CreditApplication.STATUS_DOCS_REQUIRED)

        # 4. Пациент загружает документ -> заявка возвращается на рассмотрение
        self.client.login(username='patient1', password='Password123!')
        dummy_pdf = SimpleUploadedFile('income.pdf', b'%PDF-1.4 test content', content_type='application/pdf')
        res_upload = self.client.post(
            reverse('credits:patient_upload_document', args=[app.pk]),
            {'title': 'Справка о доходах', 'file': dummy_pdf},
        )
        self.assertEqual(res_upload.status_code, 302)
        app.refresh_from_db()
        self.assertEqual(app.status, CreditApplication.STATUS_PENDING)

        # 5. Банк одобряет заявку -> договор формируется
        self.client.login(username='bank1', password='Password123!')
        res_approve = self.client.post(
            reverse('credits:bank_approve_application', args=[app.pk]),
            {'interest_rate': '18.00', 'bank_comment': 'Одобрено'},
        )
        self.assertEqual(res_approve.status_code, 302)
        app.refresh_from_db()
        self.assertEqual(app.status, CreditApplication.STATUS_APPROVED)
        contract = CreditContract.objects.get(application=app)
        self.assertFalse(contract.is_signed)

        # 6. Пациент подтверждает договор -> формируется график из 12 платежей
        self.client.login(username='patient1', password='Password123!')
        res_sign = self.client.post(reverse('credits:contract_sign', args=[contract.pk]))
        self.assertEqual(res_sign.status_code, 302)
        app.refresh_from_db()
        contract.refresh_from_db()
        self.assertTrue(contract.is_signed)
        self.assertEqual(app.status, CreditApplication.STATUS_CONTRACT_SIGNED)
        self.assertEqual(contract.schedule_items.count(), 12)

        # 7. Пациент оплачивает первый платёж -> остаток уменьшается
        first_item = contract.schedule_items.order_by('installment_number').first()
        res_pay = self.client.post(reverse('credits:pay_installment', args=[contract.pk, first_item.pk]))
        self.assertEqual(res_pay.status_code, 302)
        first_item.refresh_from_db()
        self.assertEqual(first_item.status, PaymentSchedule.STATUS_PAID)
        self.assertEqual(Payment.objects.filter(contract=contract).count(), 1)
        self.assertLess(contract.remaining_debt, contract.total_payment)

        # 8. Клиника подтверждает оказание услуги
        self.client.login(username='clinic1', password='Password123!')
        res_confirm = self.client.post(reverse('credits:clinic_confirm_service', args=[app.pk]))
        self.assertEqual(res_confirm.status_code, 302)
        app.refresh_from_db()
        self.assertTrue(app.clinic_service_confirmed)

        # 9. Банк подтверждает выплату клинике
        self.client.login(username='bank1', password='Password123!')
        res_payout = self.client.post(
            reverse('credits:bank_confirm_payout', args=[app.pk]),
            {'note': 'Перевод выполнен'},
        )
        self.assertEqual(res_payout.status_code, 302)
        app.refresh_from_db()
        self.assertEqual(app.status, CreditApplication.STATUS_PAID_TO_CLINIC)
        self.assertTrue(ClinicPayout.objects.filter(application=app, clinic=self.clinic).exists())

    def test_all_role_pages_render_without_errors(self):
        # Публичные страницы
        for url in [
            reverse('home'),
            reverse('catalog:clinics_list'),
            reverse('catalog:clinic_detail', args=[self.clinic.pk]),
            reverse('catalog:services_list'),
            reverse('credits:calculator'),
            reverse('accounts:login'),
            reverse('accounts:register'),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, msg=f'Failed on {url}')

        # Пациент
        self.client.login(username='patient1', password='Password123!')
        for url in [
            reverse('credits:patient_dashboard'),
            reverse('credits:application_create'),
            reverse('credits:patient_payments_history'),
            reverse('accounts:patient_profile'),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, msg=f'Failed on {url}')

        # Клиника
        self.client.login(username='clinic1', password='Password123!')
        for url in [
            reverse('credits:clinic_dashboard'),
            reverse('credits:clinic_payouts_list'),
            reverse('catalog:clinic_services_manage'),
            reverse('accounts:clinic_profile'),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, msg=f'Failed on {url}')

        # Банк
        self.client.login(username='bank1', password='Password123!')
        for url in [
            reverse('credits:bank_dashboard'),
            reverse('credits:bank_statistics'),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, msg=f'Failed on {url}')

        # Администратор
        self.client.login(username='admin1', password='Password123!')
        for url in [
            reverse('accounts:admin_dashboard'),
            reverse('accounts:admin_users_list'),
            reverse('accounts:admin_user_create'),
            reverse('accounts:admin_clinics_list'),
            reverse('accounts:admin_applications_list'),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, msg=f'Failed on {url}')
