"""
Модели каталога медицинских услуг.
"""

from django.core.validators import MinValueValidator
from django.db import models
from decimal import Decimal
from accounts.models import ClinicProfile


class MedicalService(models.Model):
    """Медицинская услуга, предоставляемая клиникой."""

    clinic = models.ForeignKey(
        ClinicProfile,
        on_delete=models.CASCADE,
        related_name='services',
        verbose_name='Клиника',
    )
    name = models.CharField('Название услуги', max_length=200)
    category = models.CharField('Категория', max_length=120, blank=True)
    description = models.TextField('Описание услуги', blank=True)
    price = models.DecimalField(
        'Стоимость (сом)',
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('100.00'))],
    )
    duration_info = models.CharField('Длительность / курс', max_length=100, blank=True)
    is_active = models.BooleanField('Доступна для оформления', default=True)
    created_at = models.DateTimeField('Дата создания', auto_now_add=True)
    updated_at = models.DateTimeField('Дата обновления', auto_now=True)

    class Meta:
        verbose_name = 'Медицинская услуга'
        verbose_name_plural = 'Медицинские услуги'
        ordering = ['clinic__name', 'name']

    def __str__(self):
        return f'{self.name} — {self.clinic.name} ({self.price} сом)'
