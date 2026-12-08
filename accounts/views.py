"""
Представления для аутентификации, профилей и панели администратора.
"""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.forms import (
    AdminUserCreateForm,
    AdminUserEditForm,
    ClinicProfileForm,
    LoginForm,
    PatientProfileForm,
    RegistrationForm,
)
from accounts.models import ClinicProfile, PatientProfile, User
from credits.models import CreditApplication, Payment


class CustomLoginView(LoginView):
    """Авторизация пользователей."""

    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True


class CustomLogoutView(LogoutView):
    """Выход из системы."""

    next_page = 'home'


def register_view(request):
    """Регистрация нового пациента или медицинской организации."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Регистрация прошла успешно! Добро пожаловать в «МедКредит».')
            return redirect('accounts:dashboard_redirect')
    else:
        initial_role = request.GET.get('role', User.ROLE_PATIENT)
        if initial_role not in (User.ROLE_PATIENT, User.ROLE_CLINIC):
            initial_role = User.ROLE_PATIENT
        form = RegistrationForm(initial={'role': initial_role})

    return render(request, 'accounts/register.html', {'form': form})


@login_required
def dashboard_redirect(request):
    """Перенаправление в личный кабинет в зависимости от роли пользователя."""
    user = request.user
    if user.is_system_admin:
        return redirect('accounts:admin_dashboard')
    if user.is_bank_officer:
        return redirect('credits:bank_dashboard')
    if user.is_clinic:
        return redirect('credits:clinic_dashboard')
    return redirect('credits:patient_dashboard')


@role_required(User.ROLE_PATIENT)
def patient_profile_view(request):
    """Просмотр и редактирование профиля пациента."""
    profile, _ = PatientProfile.objects.get_or_create(
        user=request.user,
        defaults={
            'full_name': request.user.get_full_name() or request.user.username,
            'phone': request.user.phone,
        },
    )
    if request.method == 'POST':
        form = PatientProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            request.user.phone = profile.phone
            request.user.save(update_fields=['phone'])
            messages.success(request, 'Профиль пациента успешно обновлён.')
            return redirect('accounts:patient_profile')
    else:
        form = PatientProfileForm(instance=profile)

    return render(request, 'accounts/patient_profile.html', {'form': form, 'profile': profile})


@role_required(User.ROLE_CLINIC)
def clinic_profile_view(request):
    """Просмотр и редактирование профиля медицинской организации."""
    profile, _ = ClinicProfile.objects.get_or_create(
        user=request.user,
        defaults={
            'name': request.user.get_full_name() or request.user.username,
            'city': 'Бишкек',
            'address': 'г. Бишкек',
            'phone': request.user.phone or '+996 555 000 000',
            'email': request.user.email,
        },
    )
    if request.method == 'POST':
        form = ClinicProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Профиль клиники успешно сохранён.')
            return redirect('accounts:clinic_profile')
    else:
        form = ClinicProfileForm(instance=profile)

    return render(request, 'accounts/clinic_profile.html', {'form': form, 'profile': profile})


# ---------------------------------------------------------------------------
# Панель администратора
# ---------------------------------------------------------------------------

def get_system_statistics():
    """Собирает общую статистику системы для панелей администратора и банка."""
    approved_statuses = [
        CreditApplication.STATUS_APPROVED,
        CreditApplication.STATUS_CONTRACT_SIGNED,
        CreditApplication.STATUS_PAID_TO_CLINIC,
    ]
    total_users = User.objects.count()
    total_clinics = ClinicProfile.objects.count()
    total_applications = CreditApplication.objects.exclude(status=CreditApplication.STATUS_DRAFT).count()
    approved_count = CreditApplication.objects.filter(status__in=approved_statuses).count()
    rejected_count = CreditApplication.objects.filter(status=CreditApplication.STATUS_REJECTED).count()
    approved_sum = (
        CreditApplication.objects.filter(status__in=approved_statuses).aggregate(
            total=Sum('requested_amount')
        )['total']
        or 0
    )
    payments_count = Payment.objects.count()
    payments_sum = Payment.objects.aggregate(total=Sum('amount'))['total'] or 0

    status_counts_qs = (
        CreditApplication.objects.values('status')
        .annotate(count=Count('id'))
        .order_by('status')
    )
    status_label_map = dict(CreditApplication.STATUS_CHOICES)
    status_chart_labels = [status_label_map.get(row['status'], row['status']) for row in status_counts_qs]
    status_chart_values = [row['count'] for row in status_counts_qs]

    role_counts_qs = User.objects.values('role').annotate(count=Count('id')).order_by('role')
    role_label_map = dict(User.ROLE_CHOICES)
    role_chart_labels = [role_label_map.get(row['role'], row['role']) for row in role_counts_qs]
    role_chart_values = [row['count'] for row in role_counts_qs]

    return {
        'total_users': total_users,
        'total_clinics': total_clinics,
        'total_applications': total_applications,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'approved_sum': approved_sum,
        'payments_count': payments_count,
        'payments_sum': payments_sum,
        'status_chart_labels': status_chart_labels,
        'status_chart_values': status_chart_values,
        'role_chart_labels': role_chart_labels,
        'role_chart_values': role_chart_values,
    }


@role_required(User.ROLE_ADMIN)
def admin_dashboard(request):
    """Главная панель администратора со статистикой и последними событиями."""
    stats = get_system_statistics()
    recent_users = User.objects.all()[:6]
    recent_applications = CreditApplication.objects.select_related('patient', 'clinic', 'service')[:8]
    return render(
        request,
        'accounts/admin_dashboard.html',
        {
            'stats': stats,
            'recent_users': recent_users,
            'recent_applications': recent_applications,
        },
    )


@role_required(User.ROLE_ADMIN)
def admin_users_list(request):
    """Список всех пользователей с фильтрацией по роли и поиском."""
    role_filter = request.GET.get('role', '')
    status_filter = request.GET.get('status', '')
    query = request.GET.get('q', '').strip()

    users = User.objects.all()
    if role_filter:
        users = users.filter(role=role_filter)
    if status_filter == 'blocked':
        users = users.filter(is_blocked=True)
    elif status_filter == 'active':
        users = users.filter(is_blocked=False)
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(email__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
        )

    return render(
        request,
        'accounts/admin_users_list.html',
        {
            'users': users,
            'role_choices': User.ROLE_CHOICES,
            'role_filter': role_filter,
            'status_filter': status_filter,
            'query': query,
        },
    )


@role_required(User.ROLE_ADMIN)
def admin_user_detail(request, user_id):
    """Детальная карточка пользователя для администратора."""
    target_user = get_object_or_404(User, pk=user_id)
    patient_profile = getattr(target_user, 'patient_profile', None)
    clinic_profile = getattr(target_user, 'clinic_profile', None)
    return render(
        request,
        'accounts/admin_user_detail.html',
        {
            'target_user': target_user,
            'patient_profile': patient_profile,
            'clinic_profile': clinic_profile,
        },
    )


@role_required(User.ROLE_ADMIN)
def admin_user_create(request):
    """Создание пользователя администратором."""
    if request.method == 'POST':
        form = AdminUserCreateForm(request.POST)
        if form.is_valid():
            new_user = form.save()
            messages.success(request, f'Пользователь «{new_user.username}» успешно создан.')
            return redirect('accounts:admin_users_list')
    else:
        form = AdminUserCreateForm()

    return render(request, 'accounts/admin_user_form.html', {'form': form, 'is_edit': False})


@role_required(User.ROLE_ADMIN)
def admin_user_edit(request, user_id):
    """Редактирование пользователя и назначение роли администратором."""
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        form = AdminUserEditForm(request.POST, instance=target_user)
        if form.is_valid():
            form.save()
            messages.success(request, f'Данные пользователя «{target_user.username}» обновлены.')
            return redirect('accounts:admin_user_detail', user_id=target_user.pk)
    else:
        form = AdminUserEditForm(instance=target_user)

    return render(
        request,
        'accounts/admin_user_form.html',
        {'form': form, 'target_user': target_user, 'is_edit': True},
    )


@role_required(User.ROLE_ADMIN)
@require_POST
def admin_user_toggle_block(request, user_id):
    """Блокировка и разблокировка пользователя."""
    target_user = get_object_or_404(User, pk=user_id)
    if target_user.pk == request.user.pk:
        messages.error(request, 'Нельзя заблокировать собственную учётную запись.')
        return redirect('accounts:admin_users_list')

    target_user.is_blocked = not target_user.is_blocked
    target_user.save(update_fields=['is_blocked'])
    state_label = 'заблокирован' if target_user.is_blocked else 'разблокирован'
    messages.success(request, f'Пользователь «{target_user.username}» {state_label}.')
    return redirect(request.META.get('HTTP_REFERER') or 'accounts:admin_users_list')


@role_required(User.ROLE_ADMIN)
def admin_clinics_list(request):
    """Просмотр всех медицинских организаций администратором."""
    clinics = ClinicProfile.objects.select_related('user').annotate(
        services_count=Count('services', distinct=True),
        apps_count=Count('applications', distinct=True),
    )
    return render(request, 'accounts/admin_clinics_list.html', {'clinics': clinics})


@role_required(User.ROLE_ADMIN)
def admin_applications_list(request):
    """Просмотр всех кредитных заявок администратором."""
    status_filter = request.GET.get('status', '')
    apps = CreditApplication.objects.select_related('patient', 'clinic', 'service')
    if status_filter:
        apps = apps.filter(status=status_filter)

    return render(
        request,
        'accounts/admin_applications_list.html',
        {
            'applications': apps,
            'status_choices': CreditApplication.STATUS_CHOICES,
            'status_filter': status_filter,
        },
    )
