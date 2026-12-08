"""
Модели пользователей и профилей системы «МедКредит».
"""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Пользователь системы с разграничением по ролям."""

    ROLE_PATIENT = 'patient'
    ROLE_CLINIC = 'clinic'
    ROLE_BANK = 'bank'
    ROLE_ADMIN = 'admin'

    ROLE_CHOICES = [
        (ROLE_PATIENT, 'Пациент'),
        (ROLE_CLINIC, 'Медицинская организация'),
        (ROLE_BANK, 'Сотрудник банка'),
        (ROLE_ADMIN, 'Администратор'),
    ]

    role = models.CharField(
        'Роль',
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_PATIENT,
    )
    phone = models.CharField('Телефон', max_length=30, blank=True)
    is_blocked = models.BooleanField('Заблокирован', default=False)

    class Meta:
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'
        ordering = ['-date_joined']

    def __str__(self):
        display_name = self.get_full_name() or self.username
        return f'{display_name} ({self.get_role_display()})'

    @property
    def is_patient(self):
        return self.role == self.ROLE_PATIENT

    @property
    def is_clinic(self):
        return self.role == self.ROLE_CLINIC

    @property
    def is_bank_officer(self):
        return self.role == self.ROLE_BANK

    @property
    def is_system_admin(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser


class PatientProfile(models.Model):
    """Профиль пациента."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='patient_profile',
        verbose_name='Пользователь',
    )
    full_name = models.CharField('ФИО', max_length=200)
    phone = models.CharField('Телефон', max_length=30, blank=True)
    birth_date = models.DateField('Дата рождения', null=True, blank=True)
    passport_number = models.CharField('Номер паспорта (тестовый)', max_length=50, blank=True)
    inn = models.CharField('ИНН (тестовый)', max_length=20, blank=True)
    address = models.CharField('Адрес проживания', max_length=255, blank=True)
    monthly_income = models.DecimalField(
        'Ежемесячный доход (сом)',
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    employment_place = models.CharField('Место работы / занятость', max_length=200, blank=True)
    created_at = models.DateTimeField('Дата создания', auto_now_add=True)
    updated_at = models.DateTimeField('Дата обновления', auto_now=True)

    class Meta:
        verbose_name = 'Профиль пациента'
        verbose_name_plural = 'Профили пациентов'
        ordering = ['full_name']

    def __str__(self):
        return self.full_name or self.user.username


class ClinicProfile(models.Model):
    """Профиль медицинской организации (клиники)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='clinic_profile',
        verbose_name='Пользователь',
    )
    name = models.CharField('Название клиники', max_length=200)
    city = models.CharField('Город', max_length=100, default='Бишкек')
    address = models.CharField('Адрес', max_length=255)
    phone = models.CharField('Контактный телефон', max_length=50)
    email = models.EmailField('Контактный Email', blank=True)
    specialty = models.CharField('Основное направление', max_length=150, blank=True)
    license_number = models.CharField('Номер лицензии (тестовый)', max_length=100, blank=True)
    bank_account_demo = models.CharField('Расчётный счёт (демо)', max_length=64, blank=True)
    description = models.TextField('Краткое описание', blank=True)
    is_active = models.BooleanField('Активна в каталоге', default=True)
    created_at = models.DateTimeField('Дата создания', auto_now_add=True)
    updated_at = models.DateTimeField('Дата обновления', auto_now=True)

    class Meta:
        verbose_name = 'Профиль клиники'
        verbose_name_plural = 'Профили клиник'
        ordering = ['name']

    def __str__(self):
        return self.name
