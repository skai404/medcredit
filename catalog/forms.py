"""
Формы управления каталогом медицинских услуг.
"""

from django import forms
from accounts.forms import BootstrapFormMixin
from catalog.models import MedicalService


class MedicalServiceForm(BootstrapFormMixin, forms.ModelForm):
    """Форма добавления и редактирования медицинской услуги клиникой."""

    class Meta:
        model = MedicalService
        fields = ('name', 'category', 'price', 'duration_info', 'description', 'is_active')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
