"""
Представления каталога клиник, медицинских услуг и управления услугами клиники.
"""

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import ClinicProfile, User
from catalog.forms import MedicalServiceForm
from catalog.models import MedicalService


def home_view(request):
    """Главная страница информационной системы «МедКредит»."""
    clinics = ClinicProfile.objects.filter(is_active=True).annotate(
        active_services_count=Count('services', filter=Q(services__is_active=True))
    )[:4]
    services = MedicalService.objects.filter(is_active=True, clinic__is_active=True).select_related('clinic')[:6]
    return render(
        request,
        'catalog/home.html',
        {
            'clinics': clinics,
            'services': services,
            'total_clinics': ClinicProfile.objects.filter(is_active=True).count(),
            'total_services': MedicalService.objects.filter(is_active=True).count(),
        },
    )


def clinics_list_view(request):
    """Каталог медицинских организаций с поиском."""
    query = request.GET.get('q', '').strip()
    city = request.GET.get('city', '').strip()

    clinics = ClinicProfile.objects.filter(is_active=True).annotate(
        active_services_count=Count('services', filter=Q(services__is_active=True))
    )
    if query:
        clinics = clinics.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(specialty__icontains=query)
            | Q(address__icontains=query)
        )
    if city:
        clinics = clinics.filter(city__iexact=city)

    cities = (
        ClinicProfile.objects.filter(is_active=True)
        .values_list('city', flat=True)
        .distinct()
        .order_by('city')
    )

    return render(
        request,
        'catalog/clinics_list.html',
        {
            'clinics': clinics,
            'cities': cities,
            'query': query,
            'selected_city': city,
        },
    )


def clinic_detail_view(request, clinic_id):
    """Карточка клиники и список её медицинских услуг."""
    clinic = get_object_or_404(ClinicProfile, pk=clinic_id, is_active=True)
    services = clinic.services.filter(is_active=True)
    return render(
        request,
        'catalog/clinic_detail.html',
        {'clinic': clinic, 'services': services},
    )


def services_list_view(request):
    """Каталог медицинских услуг с поиском по названию и фильтрацией по клинике."""
    query = request.GET.get('q', '').strip()
    clinic_id = request.GET.get('clinic', '').strip()
    category = request.GET.get('category', '').strip()

    services = MedicalService.objects.filter(
        is_active=True,
        clinic__is_active=True,
    ).select_related('clinic')

    if query:
        services = services.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(category__icontains=query)
        )
    if clinic_id.isdigit():
        services = services.filter(clinic_id=int(clinic_id))
    if category:
        services = services.filter(category__iexact=category)

    clinics = ClinicProfile.objects.filter(is_active=True).order_by('name')
    categories = (
        MedicalService.objects.filter(is_active=True)
        .exclude(category='')
        .values_list('category', flat=True)
        .distinct()
        .order_by('category')
    )

    return render(
        request,
        'catalog/services_list.html',
        {
            'services': services,
            'clinics': clinics,
            'categories': categories,
            'query': query,
            'selected_clinic': clinic_id,
            'selected_category': category,
        },
    )


# ---------------------------------------------------------------------------
# Управление услугами медицинской организации
# ---------------------------------------------------------------------------

def _get_current_clinic(user):
    clinic, _ = ClinicProfile.objects.get_or_create(
        user=user,
        defaults={
            'name': user.get_full_name() or user.username,
            'city': 'Бишкек',
            'address': 'г. Бишкек',
            'phone': user.phone or '+996 555 000 000',
            'email': user.email,
        },
    )
    return clinic


@role_required(User.ROLE_CLINIC)
def clinic_services_manage(request):
    """Список услуг текущей клиники."""
    clinic = _get_current_clinic(request.user)
    services = clinic.services.all().order_by('-created_at')
    return render(
        request,
        'catalog/clinic_services_manage.html',
        {'clinic': clinic, 'services': services},
    )


@role_required(User.ROLE_CLINIC)
def clinic_service_create(request):
    """Добавление новой медицинской услуги клиникой."""
    clinic = _get_current_clinic(request.user)
    if request.method == 'POST':
        form = MedicalServiceForm(request.POST)
        if form.is_valid():
            service = form.save(commit=False)
            service.clinic = clinic
            service.save()
            messages.success(request, f'Услуга «{service.name}» добавлена в каталог.')
            return redirect('catalog:clinic_services_manage')
    else:
        form = MedicalServiceForm()

    return render(
        request,
        'catalog/clinic_service_form.html',
        {'form': form, 'clinic': clinic, 'is_edit': False},
    )


@role_required(User.ROLE_CLINIC)
def clinic_service_edit(request, service_id):
    """Редактирование услуги своей клиники."""
    clinic = _get_current_clinic(request.user)
    service = get_object_or_404(MedicalService, pk=service_id, clinic=clinic)

    if request.method == 'POST':
        form = MedicalServiceForm(request.POST, instance=service)
        if form.is_valid():
            form.save()
            messages.success(request, f'Услуга «{service.name}» обновлена.')
            return redirect('catalog:clinic_services_manage')
    else:
        form = MedicalServiceForm(instance=service)

    return render(
        request,
        'catalog/clinic_service_form.html',
        {'form': form, 'clinic': clinic, 'service': service, 'is_edit': True},
    )


@role_required(User.ROLE_CLINIC)
@require_POST
def clinic_service_delete(request, service_id):
    """Удаление (или архивация при наличии заявок) услуги своей клиники."""
    clinic = _get_current_clinic(request.user)
    service = get_object_or_404(MedicalService, pk=service_id, clinic=clinic)

    if service.applications.exists():
        service.is_active = False
        service.save(update_fields=['is_active'])
        messages.warning(
            request,
            f'Услуга «{service.name}» скрыта из каталога, так как по ней уже оформлены заявки.',
        )
    else:
        name = service.name
        service.delete()
        messages.success(request, f'Услуга «{name}» удалена.')

    return redirect('catalog:clinic_services_manage')
