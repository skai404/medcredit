"""
Команда заполнения базы данных демонстрационными данными для ИС «МедКредит».
Запуск: python manage.py seed_data
"""

from decimal import Decimal
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import ClinicProfile, PatientProfile, User
from catalog.models import MedicalService
from credits.models import CreditApplication
from credits.services import (
    apply_scoring_to_application,
    create_or_update_contract,
    process_clinic_payout,
    process_schedule_payment,
    sign_contract_and_build_schedule,
)


class Command(BaseCommand):
    help = 'Заполняет базу демонстрационными клиниками, услугами, пользователями и заявками.'

    @transaction.atomic
    def handle(self, *args, **options):
        demo_password = os.environ.get('SEED_DEMO_PASSWORD', 'MedCredit2026!')

        # 1. Администратор и сотрудник банка
        admin_user, _ = User.objects.get_or_create(
            username='admin_med',
            defaults={
                'email': 'admin@medcredit.kg',
                'first_name': 'Айбек',
                'last_name': 'Жумабеков',
                'phone': '+996 555 100 001',
                'role': User.ROLE_ADMIN,
                'is_staff': True,
                'is_superuser': True,
            },
        )
        admin_user.set_password(demo_password)
        admin_user.save()

        bank_user, _ = User.objects.get_or_create(
            username='bank_officer',
            defaults={
                'email': 'credit@medcredit.kg',
                'first_name': 'Нурлан',
                'last_name': 'Беков',
                'phone': '+996 555 200 002',
                'role': User.ROLE_BANK,
            },
        )
        bank_user.set_password(demo_password)
        bank_user.save()

        # 2. Пациенты
        patients_data = [
            {
                'username': 'patient_azamat',
                'first_name': 'Азамат',
                'last_name': 'Токтосунов',
                'email': 'azamat@example.kg',
                'phone': '+996 700 112 233',
                'passport': 'ID 1234567 (тест)',
                'inn': '21505199500123',
                'address': 'г. Бишкек, мкр. Джал, д. 15, кв. 42',
                'income': Decimal('65000.00'),
                'employment': 'ОсОО «Бишкек Софт»',
            },
            {
                'username': 'patient_aigerim',
                'first_name': 'Айгерим',
                'last_name': 'Сыдыкова',
                'email': 'aigerim@example.kg',
                'phone': '+996 777 334 455',
                'passport': 'ID 7654321 (тест)',
                'inn': '12208199800456',
                'address': 'г. Бишкек, ул. Токтогула, д. 88',
                'income': Decimal('42000.00'),
                'employment': 'Средняя школа №61',
            },
        ]

        patient_profiles = []
        for pdata in patients_data:
            p_user, _ = User.objects.get_or_create(
                username=pdata['username'],
                defaults={
                    'email': pdata['email'],
                    'first_name': pdata['first_name'],
                    'last_name': pdata['last_name'],
                    'phone': pdata['phone'],
                    'role': User.ROLE_PATIENT,
                },
            )
            p_user.set_password(demo_password)
            p_user.save()

            p_profile, _ = PatientProfile.objects.update_or_create(
                user=p_user,
                defaults={
                    'full_name': f"{pdata['first_name']} {pdata['last_name']}",
                    'phone': pdata['phone'],
                    'passport_number': pdata['passport'],
                    'inn': pdata['inn'],
                    'address': pdata['address'],
                    'monthly_income': pdata['income'],
                    'employment_place': pdata['employment'],
                },
            )
            patient_profiles.append(p_profile)

        # 3. Медицинские организации (клиники Кыргызстана) и услуги
        clinics_data = [
            {
                'username': 'clinic_dentlife',
                'name': 'Стоматологическая клиника «ДентЛайф Бишкек»',
                'city': 'Бишкек',
                'address': 'ул. Киевская, 114',
                'phone': '+996 312 62-44-10',
                'email': 'info@dentlife.kg',
                'specialty': 'Стоматология и имплантология',
                'license': 'KG-MED-2026-0114',
                'account': '1090000000001234',
                'description': 'Современная стоматологическая клиника: дентальная имплантация, ортодонтия, протезирование и лечение под микроскопом.',
                'services': [
                    ('Дентальная имплантация (под ключ)', 'Стоматология', Decimal('45000.00'), '2 визита / 3 месяца', 'Установка титанового импланта с коронкой из диоксида циркония.'),
                    ('Установка металлической брекет-системы', 'Ортодонтия', Decimal('55000.00'), 'Курс 12–18 мес.', 'Комплексная диагностика, фиксация брекет-системы на две челюсти и первичная активация.'),
                    ('Комплексное протезирование металлокерамикой', 'Стоматология', Decimal('32000.00'), '7–10 дней', 'Подготовка и установка металлокерамических коронок (за 4 единицы).'),
                ],
            },
            {
                'username': 'clinic_yurfa',
                'name': 'Центр диагностики «Юрфа Мед»',
                'city': 'Бишкек',
                'address': 'ул. Логвиненко, 30',
                'phone': '+996 312 66-20-90',
                'email': 'diag@yurfamed.kg',
                'specialty': 'Лучевая и лабораторная диагностика',
                'license': 'KG-MED-2026-0208',
                'account': '1090000000005678',
                'description': 'Многопрофильный диагностический центр с высокопольным МРТ 1.5 Тл, МСКТ и экспресс-лабораторией.',
                'services': [
                    ('МРТ головного мозга и шейного отдела', 'Диагностика', Decimal('12500.00'), '60 минут', 'Комплексное магнитно-резонансное исследование с заключением врача-рентгенолога.'),
                    ('Комплексный кардио-чекап «Здоровое сердце»', 'Кардиология', Decimal('18000.00'), '1 день', 'ЭхоКГ, суточный мониторинг ЭКГ по Холтеру, липидный профиль и консультация кардиолога.'),
                    ('КТ органов грудной клетки и брюшной полости', 'Диагностика', Decimal('15000.00'), '40 минут', 'Мультиспиральная компьютерная томография с высокой детализацией.'),
                ],
            },
            {
                'username': 'clinic_cortex',
                'name': 'Многопрофильный медицинский центр «Кортекс»',
                'city': 'Бишкек',
                'address': 'проспект Чуй, 219',
                'phone': '+996 312 90-15-00',
                'email': 'care@cortex.kg',
                'specialty': 'Хирургия и офтальмология',
                'license': 'KG-MED-2026-0319',
                'account': '1090000000009012',
                'description': 'Стационар и малоинвазивная хирургия, лазерная коррекция зрения и эндоскопические операции.',
                'services': [
                    ('Лазерная коррекция зрения (оба глаза)', 'Офтальмология', Decimal('68000.00'), '1 день', 'Высокоточная коррекция близорукости и астигматизма с послеоперационным наблюдением.'),
                    ('Лапароскопическая холецистэктомия', 'Хирургия', Decimal('75000.00'), 'Стационар 3 дня', 'Малоинвазивная операция, анестезиологическое пособие и пребывание в палате.'),
                    ('Эндоскопическая ЛОР-операция (септопластика)', 'Оториноларингология', Decimal('48000.00'), 'Стационар 2 дня', 'Восстановление носового дыхания с применением современного эндоскопического оборудования.'),
                ],
            },
            {
                'username': 'clinic_alatoo',
                'name': 'Центр медицинской реабилитации «Ала-Тоо Рехаб»',
                'city': 'Бишкек',
                'address': 'ул. Ахунбаева, 96',
                'phone': '+996 312 54-33-21',
                'email': 'rehab@alatoo.kg',
                'specialty': 'Восстановительная медицина',
                'license': 'KG-MED-2026-0405',
                'account': '1090000000003456',
                'description': 'Специализированный центр реабилитации после травм, операций на суставах и неврологических заболеваний.',
                'services': [
                    ('Курс нейрореабилитации (14 дней)', 'Реабилитация', Decimal('52000.00'), '14 дней', 'Индивидуальная программа ЛФК, кинезиотерапия, массаж и физиотерапия.'),
                    ('Восстановление после эндопротезирования', 'Травматология', Decimal('38000.00'), '10 дней', 'Механотерапия, разработка сустава и наблюдение врача-реабилитолога.'),
                ],
            },
        ]

        created_services = []
        for cdata in clinics_data:
            c_user, _ = User.objects.get_or_create(
                username=cdata['username'],
                defaults={
                    'email': cdata['email'],
                    'first_name': cdata['name'][:150],
                    'phone': cdata['phone'],
                    'role': User.ROLE_CLINIC,
                },
            )
            c_user.set_password(demo_password)
            c_user.save()

            c_profile, _ = ClinicProfile.objects.update_or_create(
                user=c_user,
                defaults={
                    'name': cdata['name'],
                    'city': cdata['city'],
                    'address': cdata['address'],
                    'phone': cdata['phone'],
                    'email': cdata['email'],
                    'specialty': cdata['specialty'],
                    'license_number': cdata['license'],
                    'bank_account_demo': cdata['account'],
                    'description': cdata['description'],
                    'is_active': True,
                },
            )

            for s_name, s_cat, s_price, s_dur, s_desc in cdata['services']:
                srv, _ = MedicalService.objects.update_or_create(
                    clinic=c_profile,
                    name=s_name,
                    defaults={
                        'category': s_cat,
                        'price': s_price,
                        'duration_info': s_dur,
                        'description': s_desc,
                        'is_active': True,
                    },
                )
                created_services.append(srv)

        # 4. Демонстрационные заявки (создаём, если база заявок ещё пуста)
        if not CreditApplication.objects.exists() and created_services:
            p1, p2 = patient_profiles[0], patient_profiles[1]

            # Заявка 1: Полный цикл завершён (выплачена клинике + 1 платёж оплачен)
            srv1 = created_services[0]
            app1 = CreditApplication.objects.create(
                patient=p1,
                clinic=srv1.clinic,
                service=srv1,
                service_price=srv1.price,
                requested_amount=srv1.price,
                term_months=12,
                interest_rate=Decimal('18.00'),
                monthly_income=p1.monthly_income,
                applicant_full_name=p1.full_name,
                applicant_phone=p1.phone,
                applicant_passport=p1.passport_number,
                patient_comment='Плановая имплантация, документы готовы.',
                status=CreditApplication.STATUS_APPROVED,
                reviewed_by=bank_user,
                submitted_at=timezone.now(),
                clinic_service_confirmed=True,
                clinic_confirmed_at=timezone.now(),
            )
            apply_scoring_to_application(app1, save=True)
            contract1 = create_or_update_contract(app1)
            sign_contract_and_build_schedule(contract1)
            first_item = contract1.schedule_items.order_by('installment_number').first()
            if first_item:
                process_schedule_payment(first_item)
            process_clinic_payout(app1, bank_user, note='Целевое перечисление (демо)')

            # Заявка 2: Одобрена банком, ожидает подтверждения договора пациентом
            srv2 = created_services[6]
            app2 = CreditApplication.objects.create(
                patient=p1,
                clinic=srv2.clinic,
                service=srv2,
                service_price=srv2.price,
                requested_amount=srv2.price,
                term_months=18,
                interest_rate=Decimal('18.00'),
                monthly_income=p1.monthly_income,
                applicant_full_name=p1.full_name,
                applicant_phone=p1.phone,
                applicant_passport=p1.passport_number,
                status=CreditApplication.STATUS_APPROVED,
                reviewed_by=bank_user,
                bank_comment='Кредит одобрен на стандартных условиях.',
                submitted_at=timezone.now(),
            )
            apply_scoring_to_application(app2, save=True)
            create_or_update_contract(app2)

            # Заявка 3: На рассмотрении у сотрудника банка
            srv3 = created_services[3]
            app3 = CreditApplication.objects.create(
                patient=p2,
                clinic=srv3.clinic,
                service=srv3,
                service_price=srv3.price,
                requested_amount=srv3.price,
                term_months=6,
                interest_rate=Decimal('18.00'),
                monthly_income=p2.monthly_income,
                applicant_full_name=p2.full_name,
                applicant_phone=p2.phone,
                applicant_passport=p2.passport_number,
                patient_comment='Диагностика по направлению терапевта.',
                status=CreditApplication.STATUS_PENDING,
                submitted_at=timezone.now(),
            )
            apply_scoring_to_application(app3, save=True)

            # Заявка 4: Отклонена банком
            srv4 = created_services[7]
            app4 = CreditApplication.objects.create(
                patient=p2,
                clinic=srv4.clinic,
                service=srv4,
                service_price=srv4.price,
                requested_amount=Decimal('120000.00'),
                term_months=6,
                interest_rate=Decimal('18.00'),
                monthly_income=Decimal('18000.00'),
                applicant_full_name=p2.full_name,
                applicant_phone=p2.phone,
                applicant_passport=p2.passport_number,
                status=CreditApplication.STATUS_REJECTED,
                rejection_reason='Высокая долговая нагрузка: ежемесячный платёж превышает допустимую долю дохода.',
                reviewed_by=bank_user,
                submitted_at=timezone.now(),
            )
            apply_scoring_to_application(app4, save=True)

        self.stdout.write(self.style.SUCCESS('Демонстрационные данные ИС «МедКредит» успешно загружены!'))
