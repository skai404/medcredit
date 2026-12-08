"""
Формы регистрации, авторизации, профилей и управления пользователями.
"""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db import transaction

from accounts.models import ClinicProfile, PatientProfile, User


class BootstrapFormMixin:
    """Автоматически добавляет классы Bootstrap 5 к полям форм."""

    def _apply_bootstrap_classes(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-check-input')
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            elif isinstance(widget, forms.RadioSelect):
                pass
            else:
                widget.attrs.setdefault('class', 'form-control')


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    """Форма входа по логину и паролю."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Логин'
        self.fields['password'].label = 'Пароль'
        self._apply_bootstrap_classes()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if getattr(user, 'is_blocked', False):
            raise forms.ValidationError(
                'Ваша учётная запись заблокирована администратором.',
                code='blocked',
            )


class RegistrationForm(BootstrapFormMixin, UserCreationForm):
    """Регистрация нового пользователя с выбором роли (пациент или клиника)."""

    PUBLIC_ROLE_CHOICES = [
        (User.ROLE_PATIENT, 'Пациент (оформление кредита на лечение)'),
        (User.ROLE_CLINIC, 'Медицинская организация (клиника)'),
    ]

    role = forms.ChoiceField(
        label='Роль в системе',
        choices=PUBLIC_ROLE_CHOICES,
        initial=User.ROLE_PATIENT,
    )
    email = forms.EmailField(label='Электронная почта', required=True)
    phone = forms.CharField(label='Контактный телефон', max_length=30, required=True)
    display_name = forms.CharField(
        label='ФИО пациента или название клиники',
        max_length=200,
        required=True,
    )
    clinic_address = forms.CharField(
        label='Адрес клиники (для медорганизаций)',
        max_length=255,
        required=False,
    )
    clinic_city = forms.CharField(
        label='Город',
        max_length=100,
        required=False,
        initial='Бишкек',
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'phone', 'role', 'display_name', 'clinic_city', 'clinic_address')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Логин'
        self.fields['password1'].label = 'Пароль'
        self.fields['password2'].label = 'Подтверждение пароля'
        self._apply_bootstrap_classes()

    def clean_role(self):
        """Серверная защита: при самостоятельной регистрации запрещены роли bank и admin."""
        role = self.cleaned_data.get('role')
        if role not in (User.ROLE_PATIENT, User.ROLE_CLINIC):
            raise forms.ValidationError('Недопустимая роль для самостоятельной регистрации.')
        return role

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('role') == User.ROLE_CLINIC and not cleaned.get('clinic_address'):
            self.add_error('clinic_address', 'Укажите адрес медицинской организации.')
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        role = self.cleaned_data['role']
        user.role = role
        user.email = self.cleaned_data['email']
        user.phone = self.cleaned_data['phone']
        display_name = self.cleaned_data['display_name'].strip()

        if role == User.ROLE_PATIENT:
            parts = display_name.split(maxsplit=1)
            user.first_name = parts[0]
            user.last_name = parts[1] if len(parts) > 1 else ''
        else:
            user.first_name = display_name[:150]

        if commit:
            user.save()
            if role == User.ROLE_PATIENT:
                PatientProfile.objects.create(
                    user=user,
                    full_name=display_name,
                    phone=user.phone,
                )
            elif role == User.ROLE_CLINIC:
                ClinicProfile.objects.create(
                    user=user,
                    name=display_name,
                    city=self.cleaned_data.get('clinic_city') or 'Бишкек',
                    address=self.cleaned_data.get('clinic_address') or 'г. Бишкек',
                    phone=user.phone,
                    email=user.email,
                )
        return user


class PatientProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Редактирование профиля пациента."""

    class Meta:
        model = PatientProfile
        fields = (
            'full_name',
            'phone',
            'birth_date',
            'passport_number',
            'inn',
            'address',
            'monthly_income',
            'employment_place',
        )
        widgets = {
            'birth_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class ClinicProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Редактирование профиля медицинской организации."""

    class Meta:
        model = ClinicProfile
        fields = (
            'name',
            'city',
            'address',
            'phone',
            'email',
            'specialty',
            'license_number',
            'bank_account_demo',
            'description',
        )
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class AdminUserCreateForm(BootstrapFormMixin, UserCreationForm):
    """Создание пользователя администратором с назначением любой роли."""

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'phone', 'role', 'is_blocked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Логин'
        self.fields['password1'].label = 'Пароль'
        self.fields['password2'].label = 'Подтверждение пароля'
        self._apply_bootstrap_classes()

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        if user.role == User.ROLE_ADMIN:
            user.is_staff = True
        if commit:
            user.save()
            _ensure_role_profile(user)
        return user


class AdminUserEditForm(BootstrapFormMixin, forms.ModelForm):
    """Редактирование пользователя и назначение роли администратором."""

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'phone', 'role', 'is_blocked', 'is_active')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        if user.role == User.ROLE_ADMIN:
            user.is_staff = True
        if commit:
            user.save()
            _ensure_role_profile(user)
        return user


def _ensure_role_profile(user: User):
    """Гарантирует наличие профиля для ролей пациент и клиника."""
    full_name = user.get_full_name() or user.username
    if user.role == User.ROLE_PATIENT:
        PatientProfile.objects.get_or_create(
            user=user,
            defaults={'full_name': full_name, 'phone': user.phone},
        )
    elif user.role == User.ROLE_CLINIC:
        ClinicProfile.objects.get_or_create(
            user=user,
            defaults={
                'name': full_name,
                'city': 'Бишкек',
                'address': 'г. Бишкек',
                'phone': user.phone or '+996 555 000 000',
                'email': user.email,
            },
        )
