"""
Модели кредитных заявок, договоров, графиков платежей, платежей и выплат клиникам.
"""

from decimal import Decimal
import os
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from accounts.models import ClinicProfile, PatientProfile
from catalog.models import MedicalService


def validate_document_file(value):
    """Проверка расширения и размера прикрепляемого файла (до 10 МБ)."""
    ext = os.path.splitext(value.name)[1].lower()
    allowed_extensions = {'.pdf', '.jpg', '.jpeg', '.png'}
    if ext not in allowed_extensions:
        raise ValidationError('Допустимые форматы файлов: PDF, JPG, JPEG, PNG.')
    max_bytes = getattr(settings, 'MAX_UPLOAD_SIZE_MB', 10) * 1024 * 1024
    if value.size > max_bytes:
        raise ValidationError('Размер файла не должен превышать 10 МБ.')


class CreditApplication(models.Model):
    """Кредитная заявка пациента на оплату медицинской услуги."""

    STATUS_DRAFT = 'draft'
    STATUS_PENDING = 'pending'
    STATUS_DOCS_REQUIRED = 'docs_required'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CONTRACT_SIGNED = 'contract_signed'
    STATUS_PAID_TO_CLINIC = 'paid_to_clinic'

    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Черновик'),
        (STATUS_PENDING, 'На рассмотрении'),
        (STATUS_DOCS_REQUIRED, 'Требуются документы'),
        (STATUS_APPROVED, 'Одобрена'),
        (STATUS_REJECTED, 'Отклонена'),
        (STATUS_CONTRACT_SIGNED, 'Договор подписан'),
        (STATUS_PAID_TO_CLINIC, 'Выплачена клинике'),
    ]

    REC_APPROVED = 'recommended'
    REC_REVIEW = 'review'
    REC_HIGH_RISK = 'high_risk'

    RECOMMENDATION_CHOICES = [
        (REC_APPROVED, 'Рекомендуется одобрить'),
        (REC_REVIEW, 'Требуется дополнительная проверка'),
        (REC_HIGH_RISK, 'Высокий риск'),
    ]

    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.CASCADE,
        related_name='applications',
        verbose_name='Пациент',
    )
    clinic = models.ForeignKey(
        ClinicProfile,
        on_delete=models.PROTECT,
        related_name='applications',
        verbose_name='Клиника',
    )
    service = models.ForeignKey(
        MedicalService,
        on_delete=models.PROTECT,
        related_name='applications',
        verbose_name='Медицинская услуга',
    )

    service_price = models.DecimalField(
        'Стоимость услуги (сом)',
        max_digits=12,
        decimal_places=2,
    )
    requested_amount = models.DecimalField(
        'Запрашиваемая сумма кредита (сом)',
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('1000.00'))],
    )
    term_months = models.PositiveIntegerField(
        'Желаемый срок (мес.)',
        validators=[MinValueValidator(3), MaxValueValidator(60)],
    )
    interest_rate = models.DecimalField(
        'Годовая ставка (%)',
        max_digits=5,
        decimal_places=2,
        default=Decimal('18.00'),
        validators=[MinValueValidator(Decimal('1.00')), MaxValueValidator(Decimal('60.00'))],
    )
    monthly_income = models.DecimalField(
        'Ежемесячный доход пациента (сом)',
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('1000.00'))],
    )

    applicant_full_name = models.CharField('ФИО заявителя', max_length=200)
    applicant_phone = models.CharField('Контактный телефон', max_length=30)
    applicant_passport = models.CharField('Паспортные данные (тестовые)', max_length=50, blank=True)
    patient_comment = models.TextField('Комментарий к заявке', blank=True)
    document = models.FileField(
        'Прикреплённый документ',
        upload_to='applications/docs/%Y/%m/',
        blank=True,
        null=True,
        validators=[validate_document_file],
    )

    status = models.CharField(
        'Текущий статус',
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
    )

    scoring_score = models.IntegerField('Скоринговый балл', null=True, blank=True)
    scoring_recommendation = models.CharField(
        'Результат скоринга',
        max_length=30,
        choices=RECOMMENDATION_CHOICES,
        blank=True,
    )
    scoring_notes = models.TextField('Детали скоринга', blank=True)

    rejection_reason = models.TextField('Причина отказа', blank=True)
    bank_comment = models.TextField('Комментарий банка', blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_applications',
        verbose_name='Рассмотрел сотрудник банка',
    )

    clinic_service_confirmed = models.BooleanField(
        'Оказание услуги подтверждено клиникой',
        default=False,
    )
    clinic_confirmed_at = models.DateTimeField('Дата подтверждения услуги', null=True, blank=True)

    created_at = models.DateTimeField('Дата создания', auto_now_add=True)
    updated_at = models.DateTimeField('Дата обновления', auto_now=True)
    submitted_at = models.DateTimeField('Дата подачи', null=True, blank=True)

    class Meta:
        verbose_name = 'Кредитная заявка'
        verbose_name_plural = 'Кредитные заявки'
        ordering = ['-created_at']

    def __str__(self):
        return f'Заявка #{self.pk} — {self.applicant_full_name} ({self.get_status_display()})'

    @property
    def status_badge_class(self):
        """Bootstrap-класс цвета для бейджа статуса."""
        mapping = {
            self.STATUS_DRAFT: 'secondary',
            self.STATUS_PENDING: 'primary',
            self.STATUS_DOCS_REQUIRED: 'warning text-dark',
            self.STATUS_APPROVED: 'info text-dark',
            self.STATUS_REJECTED: 'danger',
            self.STATUS_CONTRACT_SIGNED: 'success',
            self.STATUS_PAID_TO_CLINIC: 'teal',
        }
        return mapping.get(self.status, 'secondary')

    @property
    def scoring_badge_class(self):
        mapping = {
            self.REC_APPROVED: 'success',
            self.REC_REVIEW: 'warning text-dark',
            self.REC_HIGH_RISK: 'danger',
        }
        return mapping.get(self.scoring_recommendation, 'secondary')


class ApplicationDocument(models.Model):
    """Дополнительные документы, прикреплённые к заявке."""

    application = models.ForeignKey(
        CreditApplication,
        on_delete=models.CASCADE,
        related_name='extra_documents',
        verbose_name='Заявка',
    )
    title = models.CharField('Название документа', max_length=150, default='Дополнительный документ')
    file = models.FileField(
        'Файл',
        upload_to='applications/extra_docs/%Y/%m/',
        validators=[validate_document_file],
    )
    uploaded_at = models.DateTimeField('Дата загрузки', auto_now_add=True)

    class Meta:
        verbose_name = 'Документ заявки'
        verbose_name_plural = 'Документы заявок'
        ordering = ['-uploaded_at']

    def __str__(self):
        return f'{self.title} (Заявка #{self.application_id})'


class CreditContract(models.Model):
    """Кредитный договор, формируемый после одобрения заявки."""

    application = models.OneToOneField(
        CreditApplication,
        on_delete=models.CASCADE,
        related_name='contract',
        verbose_name='Кредитная заявка',
    )
    contract_number = models.CharField('Номер договора', max_length=50, unique=True)
    patient_name = models.CharField('ФИО пациента', max_length=200)
    patient_passport = models.CharField('Паспорт пациента (тестовый)', max_length=50, blank=True)
    clinic_name = models.CharField('Медицинская организация', max_length=200)
    service_name = models.CharField('Медицинская услуга', max_length=200)
    amount = models.DecimalField('Сумма кредита (сом)', max_digits=12, decimal_places=2)
    interest_rate = models.DecimalField('Годовая ставка (%)', max_digits=5, decimal_places=2)
    term_months = models.PositiveIntegerField('Срок кредита (мес.)')
    monthly_payment = models.DecimalField('Ежемесячный платёж (сом)', max_digits=12, decimal_places=2)
    total_payment = models.DecimalField('Общая сумма выплат (сом)', max_digits=12, decimal_places=2)
    overpayment = models.DecimalField('Переплата (сом)', max_digits=12, decimal_places=2)
    is_signed = models.BooleanField('Договор подтверждён пациентом', default=False)
    signed_at = models.DateTimeField('Дата подтверждения', null=True, blank=True)
    created_at = models.DateTimeField('Дата оформления', auto_now_add=True)

    class Meta:
        verbose_name = 'Кредитный договор'
        verbose_name_plural = 'Кредитные договоры'
        ordering = ['-created_at']

    def __str__(self):
        return f'Договор № {self.contract_number}'

    @property
    def paid_amount(self):
        total = self.payments.aggregate(total=models.Sum('amount'))['total']
        return total or Decimal('0.00')

    @property
    def remaining_debt(self):
        remaining = self.total_payment - self.paid_amount
        return max(remaining, Decimal('0.00'))

    @property
    def next_schedule_item(self):
        return self.schedule_items.filter(status=PaymentSchedule.STATUS_PENDING).order_by('installment_number').first()


class PaymentSchedule(models.Model):
    """График ежемесячных платежей по кредитному договору."""

    STATUS_PENDING = 'pending'
    STATUS_PAID = 'paid'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Ожидает оплаты'),
        (STATUS_PAID, 'Оплачен'),
    ]

    contract = models.ForeignKey(
        CreditContract,
        on_delete=models.CASCADE,
        related_name='schedule_items',
        verbose_name='Кредитный договор',
    )
    installment_number = models.PositiveIntegerField('№ платежа')
    due_date = models.DateField('Дата платежа')
    amount = models.DecimalField('Сумма платежа (сом)', max_digits=12, decimal_places=2)
    principal_part = models.DecimalField('Основной долг (сом)', max_digits=12, decimal_places=2)
    interest_part = models.DecimalField('Проценты (сом)', max_digits=12, decimal_places=2)
    remaining_balance = models.DecimalField('Остаток основного долга (сом)', max_digits=12, decimal_places=2)
    status = models.CharField('Статус', max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    paid_at = models.DateTimeField('Дата оплаты', null=True, blank=True)

    class Meta:
        verbose_name = 'Платёж по графику'
        verbose_name_plural = 'График платежей'
        ordering = ['contract', 'installment_number']
        unique_together = [('contract', 'installment_number')]

    def __str__(self):
        return f'{self.contract.contract_number} — платёж №{self.installment_number}'


class Payment(models.Model):
    """Демонстрационная запись об оплате ежемесячного платежа."""

    STATUS_PAID = 'paid'

    contract = models.ForeignKey(
        CreditContract,
        on_delete=models.CASCADE,
        related_name='payments',
        verbose_name='Кредитный договор',
    )
    schedule_item = models.OneToOneField(
        PaymentSchedule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='payment_record',
        verbose_name='Пункт графика',
    )
    amount = models.DecimalField('Сумма (сом)', max_digits=12, decimal_places=2)
    payment_date = models.DateTimeField('Дата и время оплаты', auto_now_add=True)
    transaction_reference = models.CharField('Номер операции (демо)', max_length=64, unique=True)
    status = models.CharField('Статус', max_length=20, default=STATUS_PAID, choices=[(STATUS_PAID, 'Оплачен')])

    class Meta:
        verbose_name = 'Платёж'
        verbose_name_plural = 'Платежи'
        ordering = ['-payment_date']

    def __str__(self):
        return f'{self.transaction_reference} — {self.amount} сом'


class ClinicPayout(models.Model):
    """Демонстрационная выплата средств медицинской организации."""

    application = models.OneToOneField(
        CreditApplication,
        on_delete=models.CASCADE,
        related_name='payout',
        verbose_name='Заявка',
    )
    clinic = models.ForeignKey(
        ClinicProfile,
        on_delete=models.PROTECT,
        related_name='payouts',
        verbose_name='Клиника',
    )
    amount = models.DecimalField('Сумма выплаты (сом)', max_digits=12, decimal_places=2)
    payout_reference = models.CharField('Номер платёжного поручения (демо)', max_length=64, unique=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='processed_payouts',
        verbose_name='Сотрудник банка',
    )
    note = models.CharField('Примечание', max_length=255, blank=True)
    created_at = models.DateTimeField('Дата выплаты', auto_now_add=True)

    class Meta:
        verbose_name = 'Выплата клинике'
        verbose_name_plural = 'Выплаты клиникам'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.payout_reference} — {self.clinic.name} ({self.amount} сом)'
