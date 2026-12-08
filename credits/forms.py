"""
Формы для подачи кредитных заявок, загрузки документов и решений сотрудника банка.
"""

from decimal import Decimal
from django import forms

from accounts.forms import BootstrapFormMixin
from accounts.models import ClinicProfile
from catalog.models import MedicalService
from credits.models import ApplicationDocument, CreditApplication


class CreditApplicationForm(BootstrapFormMixin, forms.ModelForm):
    """Форма создания и редактирования кредитной заявки пациентом."""

    class Meta:
        model = CreditApplication
        fields = (
            'clinic',
            'service',
            'requested_amount',
            'term_months',
            'monthly_income',
            'applicant_full_name',
            'applicant_phone',
            'applicant_passport',
            'patient_comment',
            'document',
        )
        widgets = {
            'patient_comment': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['clinic'].queryset = ClinicProfile.objects.filter(is_active=True).order_by('name')
        self.fields['service'].queryset = MedicalService.objects.filter(
            is_active=True,
            clinic__is_active=True,
        ).select_related('clinic').order_by('clinic__name', 'name')
        self.fields['clinic'].empty_label = 'Выберите клинику'
        self.fields['service'].empty_label = 'Выберите медицинскую услугу'
        self.fields['requested_amount'].help_text = 'Сумма в сомах (по умолчанию подставляется стоимость услуги).'
        self.fields['term_months'].help_text = 'От 3 до 60 месяцев.'
        self.fields['document'].help_text = 'Необязательно. Форматы: PDF, JPG, PNG (до 10 МБ).'
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        clinic = cleaned.get('clinic')
        service = cleaned.get('service')
        if clinic and service and service.clinic_id != clinic.id:
            self.add_error('service', 'Выбранная услуга не относится к указанной клинике.')
        return cleaned


class ExtraDocumentForm(BootstrapFormMixin, forms.ModelForm):
    """Форма загрузки дополнительного документа по заявке."""

    class Meta:
        model = ApplicationDocument
        fields = ('title', 'file')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class BankApproveForm(BootstrapFormMixin, forms.Form):
    """Форма одобрения заявки сотрудником банка."""

    interest_rate = forms.DecimalField(
        label='Годовая процентная ставка (%)',
        min_value=Decimal('1.00'),
        max_value=Decimal('60.00'),
        decimal_places=2,
        initial=Decimal('18.00'),
    )
    bank_comment = forms.CharField(
        label='Комментарий банка (необязательно)',
        required=False,
        widget=forms.Textarea(attrs={'rows': 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class BankRejectForm(BootstrapFormMixin, forms.Form):
    """Форма отклонения заявки с обязательным указанием причины."""

    rejection_reason = forms.CharField(
        label='Причина отказа',
        required=True,
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Укажите причину отклонения заявки'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class BankRequestDocsForm(BootstrapFormMixin, forms.Form):
    """Форма запроса дополнительных документов у пациента."""

    bank_comment = forms.CharField(
        label='Какие документы необходимо прикрепить',
        required=True,
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Например: справка о доходах за последние 3 месяца'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
