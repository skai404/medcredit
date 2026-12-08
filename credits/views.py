"""
Представления кредитного калькулятора, заявок, скоринга, договоров, платежей и выплат.
"""

from decimal import Decimal
import json
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import ClinicProfile, PatientProfile, User
from accounts.views import get_system_statistics
from catalog.models import MedicalService
from credits.forms import (
    BankApproveForm,
    BankRejectForm,
    BankRequestDocsForm,
    CreditApplicationForm,
    ExtraDocumentForm,
)
from credits.models import (
    ApplicationDocument,
    ClinicPayout,
    CreditApplication,
    CreditContract,
    Payment,
    PaymentSchedule,
)
from credits.services import (
    apply_scoring_to_application,
    create_or_update_contract,
    process_clinic_payout,
    process_schedule_payment,
    sign_contract_and_build_schedule,
)


def _get_patient_profile(user):
    profile, _ = PatientProfile.objects.get_or_create(
        user=user,
        defaults={
            'full_name': user.get_full_name() or user.username,
            'phone': user.phone,
        },
    )
    return profile


def _get_clinic_profile(user):
    profile, _ = ClinicProfile.objects.get_or_create(
        user=user,
        defaults={
            'name': user.get_full_name() or user.username,
            'city': 'Бишкек',
            'address': 'г. Бишкек',
            'phone': user.phone or '+996 555 000 000',
            'email': user.email,
        },
    )
    return profile


def _check_contract_access(user, contract: CreditContract):
    """Проверяет право доступа к кредитному договору и графику платежей."""
    if user.is_bank_officer or user.is_system_admin:
        return
    if user.is_patient and contract.application.patient.user_id == user.id:
        return
    raise PermissionDenied('У вас нет доступа к этому кредитному договору.')


def calculator_view(request):
    """Интерактивный калькулятор аннуитетных платежей."""
    service = None
    service_id = request.GET.get('service')
    if service_id and service_id.isdigit():
        service = MedicalService.objects.filter(pk=int(service_id), is_active=True).select_related('clinic').first()

    initial_amount = request.GET.get('amount')
    if not initial_amount and service:
        initial_amount = str(int(service.price))
    if not initial_amount:
        initial_amount = '50000'

    initial_rate = request.GET.get('rate', '18')
    initial_term = request.GET.get('term', '12')

    return render(
        request,
        'credits/calculator.html',
        {
            'service': service,
            'initial_amount': initial_amount,
            'initial_rate': initial_rate,
            'initial_term': initial_term,
        },
    )


# ---------------------------------------------------------------------------
# Личный кабинет пациента
# ---------------------------------------------------------------------------

@role_required(User.ROLE_PATIENT)
def patient_dashboard(request):
    """Главная панель пациента: сводка и список заявок."""
    patient = _get_patient_profile(request.user)
    applications = (
        CreditApplication.objects.filter(patient=patient)
        .select_related('clinic', 'service')
        .order_by('-created_at')
    )
    contracts = CreditContract.objects.filter(
        application__patient=patient,
        is_signed=True,
    ).prefetch_related('payments', 'schedule_items')

    total_credit_sum = sum((c.total_payment for c in contracts), Decimal('0.00'))
    total_paid_sum = sum((c.paid_amount for c in contracts), Decimal('0.00'))
    total_remaining_sum = max(total_credit_sum - total_paid_sum, Decimal('0.00'))

    return render(
        request,
        'credits/patient_dashboard.html',
        {
            'patient': patient,
            'applications': applications,
            'contracts': contracts,
            'stats': {
                'total_apps': applications.count(),
                'active_contracts': contracts.count(),
                'total_paid': total_paid_sum,
                'total_remaining': total_remaining_sum,
            },
        },
    )


def _services_catalog_json():
    """Список активных услуг в JSON для динамической фильтрации в форме заявки."""
    services = MedicalService.objects.filter(is_active=True, clinic__is_active=True).values(
        'id', 'clinic_id', 'name', 'price'
    )
    return json.dumps(
        [
            {
                'id': item['id'],
                'clinic_id': item['clinic_id'],
                'name': item['name'],
                'price': str(item['price']),
            }
            for item in services
        ]
    )


@role_required(User.ROLE_PATIENT)
def application_create(request):
    """Создание кредитной заявки пациентом (черновик или отправка в банк)."""
    patient = _get_patient_profile(request.user)

    selected_service = None
    service_param = request.GET.get('service')
    if service_param and service_param.isdigit():
        selected_service = MedicalService.objects.filter(
            pk=int(service_param),
            is_active=True,
            clinic__is_active=True,
        ).select_related('clinic').first()

    if request.method == 'POST':
        form = CreditApplicationForm(request.POST, request.FILES)
        if form.is_valid():
            application = form.save(commit=False)
            application.patient = patient
            application.service_price = application.service.price

            action = request.POST.get('action', 'submit')
            if action == 'draft':
                application.status = CreditApplication.STATUS_DRAFT
                application.save()
                messages.info(request, 'Заявка сохранена как черновик. Вы можете доработать и отправить её позже.')
            else:
                application.status = CreditApplication.STATUS_PENDING
                application.submitted_at = timezone.now()
                application.save()
                apply_scoring_to_application(application, save=True)
                messages.success(
                    request,
                    f'Заявка #{application.pk} отправлена на рассмотрение в банк.',
                )
            return redirect('credits:patient_application_detail', app_id=application.pk)
    else:
        initial = {
            'applicant_full_name': patient.full_name,
            'applicant_phone': patient.phone or request.user.phone,
            'applicant_passport': patient.passport_number,
            'monthly_income': patient.monthly_income if patient.monthly_income > 0 else '',
            'term_months': request.GET.get('term') or 12,
        }
        if selected_service:
            initial['clinic'] = selected_service.clinic_id
            initial['service'] = selected_service.id
            initial['requested_amount'] = request.GET.get('amount') or selected_service.price
        elif request.GET.get('amount'):
            initial['requested_amount'] = request.GET.get('amount')

        form = CreditApplicationForm(initial=initial)

    return render(
        request,
        'credits/application_form.html',
        {
            'form': form,
            'is_edit': False,
            'services_json': _services_catalog_json(),
        },
    )


@role_required(User.ROLE_PATIENT)
def application_edit(request, app_id):
    """Редактирование черновика или заявки со статусом «Требуются документы»."""
    patient = _get_patient_profile(request.user)
    application = get_object_or_404(CreditApplication, pk=app_id, patient=patient)

    if application.status not in (
        CreditApplication.STATUS_DRAFT,
        CreditApplication.STATUS_DOCS_REQUIRED,
    ):
        messages.error(request, 'Редактирование доступно только для черновиков или при запросе документов банком.')
        return redirect('credits:patient_application_detail', app_id=application.pk)

    if request.method == 'POST':
        form = CreditApplicationForm(request.POST, request.FILES, instance=application)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.service_price = updated.service.price
            action = request.POST.get('action', 'submit')
            if action == 'draft' and application.status == CreditApplication.STATUS_DRAFT:
                updated.status = CreditApplication.STATUS_DRAFT
                updated.save()
                messages.info(request, 'Черновик заявки обновлён.')
            else:
                updated.status = CreditApplication.STATUS_PENDING
                if not updated.submitted_at:
                    updated.submitted_at = timezone.now()
                updated.save()
                apply_scoring_to_application(updated, save=True)
                messages.success(request, f'Заявка #{updated.pk} отправлена в банк на рассмотрение.')
            return redirect('credits:patient_application_detail', app_id=updated.pk)
    else:
        form = CreditApplicationForm(instance=application)

    return render(
        request,
        'credits/application_form.html',
        {
            'form': form,
            'application': application,
            'is_edit': True,
            'services_json': _services_catalog_json(),
        },
    )


@role_required(User.ROLE_PATIENT)
def patient_application_detail(request, app_id):
    """Детальный просмотр кредитной заявки пациентом."""
    patient = _get_patient_profile(request.user)
    application = get_object_or_404(
        CreditApplication.objects.select_related('clinic', 'service', 'reviewed_by'),
        pk=app_id,
        patient=patient,
    )
    extra_doc_form = ExtraDocumentForm()
    contract = getattr(application, 'contract', None)

    return render(
        request,
        'credits/patient_application_detail.html',
        {
            'application': application,
            'extra_doc_form': extra_doc_form,
            'extra_documents': application.extra_documents.all(),
            'contract': contract,
        },
    )


@role_required(User.ROLE_PATIENT)
@require_POST
def patient_upload_document(request, app_id):
    """Дозагрузка документа по заявке и повторная отправка при статусе «Требуются документы»."""
    patient = _get_patient_profile(request.user)
    application = get_object_or_404(CreditApplication, pk=app_id, patient=patient)

    if application.status not in (
        CreditApplication.STATUS_DRAFT,
        CreditApplication.STATUS_PENDING,
        CreditApplication.STATUS_DOCS_REQUIRED,
    ):
        messages.error(request, 'Загрузка документов недоступна для текущего статуса заявки.')
        return redirect('credits:patient_application_detail', app_id=application.pk)

    form = ExtraDocumentForm(request.POST, request.FILES)
    if form.is_valid():
        doc = form.save(commit=False)
        doc.application = application
        doc.save()

        if application.status == CreditApplication.STATUS_DOCS_REQUIRED:
            application.status = CreditApplication.STATUS_PENDING
            application.save(update_fields=['status', 'updated_at'])
            messages.success(request, 'Документ загружен. Заявка повторно направлена на рассмотрение в банк.')
        else:
            messages.success(request, 'Дополнительный документ успешно прикреплён.')
    else:
        for error_list in form.errors.values():
            for err in error_list:
                messages.error(request, err)

    return redirect('credits:patient_application_detail', app_id=application.pk)


@login_required
def contract_detail(request, contract_id):
    """Просмотр и печать кредитного договора."""
    contract = get_object_or_404(
        CreditContract.objects.select_related('application', 'application__patient', 'application__clinic', 'application__service'),
        pk=contract_id,
    )
    _check_contract_access(request.user, contract)

    can_sign = (
        request.user.is_patient
        and contract.application.patient.user_id == request.user.id
        and not contract.is_signed
        and contract.application.status == CreditApplication.STATUS_APPROVED
    )
    return render(
        request,
        'credits/contract_detail.html',
        {
            'contract': contract,
            'application': contract.application,
            'can_sign': can_sign,
        },
    )


@role_required(User.ROLE_PATIENT)
@require_POST
def contract_sign(request, contract_id):
    """Подтверждение кредитного договора пациентом (вместо SMS-подписи)."""
    patient = _get_patient_profile(request.user)
    contract = get_object_or_404(
        CreditContract.objects.select_related('application'),
        pk=contract_id,
        application__patient=patient,
    )
    if contract.is_signed:
        messages.info(request, 'Кредитный договор уже подтверждён.')
        return redirect('credits:payment_schedule', contract_id=contract.pk)

    if contract.application.status != CreditApplication.STATUS_APPROVED:
        messages.error(request, 'Подтверждение возможно только для одобренной заявки.')
        return redirect('credits:contract_detail', contract_id=contract.pk)

    sign_contract_and_build_schedule(contract)
    messages.success(
        request,
        f'Договор № {contract.contract_number} подтверждён! График ежемесячных платежей сформирован.',
    )
    return redirect('credits:payment_schedule', contract_id=contract.pk)


@login_required
def payment_schedule_view(request, contract_id):
    """График платежей, остаток задолженности и история платежей по договору."""
    contract = get_object_or_404(
        CreditContract.objects.select_related('application', 'application__patient'),
        pk=contract_id,
    )
    _check_contract_access(request.user, contract)

    schedule_items = contract.schedule_items.all().order_by('installment_number')
    payments = contract.payments.select_related('schedule_item').order_by('-payment_date')
    next_item = contract.next_schedule_item

    can_pay = (
        request.user.is_patient
        and contract.application.patient.user_id == request.user.id
        and contract.is_signed
    )

    return render(
        request,
        'credits/payment_schedule.html',
        {
            'contract': contract,
            'schedule_items': schedule_items,
            'payments': payments,
            'next_item': next_item,
            'paid_amount': contract.paid_amount,
            'remaining_debt': contract.remaining_debt,
            'can_pay': can_pay,
        },
    )


@role_required(User.ROLE_PATIENT)
@require_POST
def pay_installment(request, contract_id, schedule_id):
    """Демонстрационная оплата ежемесячного платежа пациентом."""
    patient = _get_patient_profile(request.user)
    contract = get_object_or_404(
        CreditContract.objects.select_related('application'),
        pk=contract_id,
        application__patient=patient,
    )
    if not contract.is_signed:
        messages.error(request, 'Сначала необходимо подтвердить кредитный договор.')
        return redirect('credits:contract_detail', contract_id=contract.pk)

    schedule_item = get_object_or_404(PaymentSchedule, pk=schedule_id, contract=contract)

    try:
        payment = process_schedule_payment(schedule_item)
        messages.success(
            request,
            f'Платёж №{schedule_item.installment_number} на сумму {payment.amount} сом успешно оплачен (демо, № {payment.transaction_reference}).',
        )
    except ValidationError as exc:
        messages.warning(request, str(exc))

    return redirect('credits:payment_schedule', contract_id=contract.pk)


@role_required(User.ROLE_PATIENT)
def patient_payments_history(request):
    """Общая история платежей и активные договоры пациента."""
    patient = _get_patient_profile(request.user)
    contracts = CreditContract.objects.filter(
        application__patient=patient,
        is_signed=True,
    ).select_related('application', 'application__clinic', 'application__service')
    payments = (
        Payment.objects.filter(contract__application__patient=patient)
        .select_related('contract', 'schedule_item')
        .order_by('-payment_date')
    )
    return render(
        request,
        'credits/patient_payments_history.html',
        {
            'contracts': contracts,
            'payments': payments,
        },
    )


# ---------------------------------------------------------------------------
# Личный кабинет медицинской организации (клиники)
# ---------------------------------------------------------------------------

@role_required(User.ROLE_CLINIC)
def clinic_dashboard(request):
    """Главная панель медицинской организации."""
    clinic = _get_clinic_profile(request.user)
    status_filter = request.GET.get('status', '')

    applications = (
        CreditApplication.objects.filter(clinic=clinic)
        .exclude(status=CreditApplication.STATUS_DRAFT)
        .select_related('patient', 'service')
        .order_by('-created_at')
    )
    if status_filter:
        applications = applications.filter(status=status_filter)

    payouts = ClinicPayout.objects.filter(clinic=clinic)
    total_payout_sum = payouts.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    return render(
        request,
        'credits/clinic_dashboard.html',
        {
            'clinic': clinic,
            'applications': applications,
            'status_filter': status_filter,
            'status_choices': [
                c for c in CreditApplication.STATUS_CHOICES if c[0] != CreditApplication.STATUS_DRAFT
            ],
            'stats': {
                'services_count': clinic.services.filter(is_active=True).count(),
                'apps_count': CreditApplication.objects.filter(clinic=clinic).exclude(status=CreditApplication.STATUS_DRAFT).count(),
                'confirmed_count': CreditApplication.objects.filter(clinic=clinic, clinic_service_confirmed=True).count(),
                'total_payout_sum': total_payout_sum,
            },
        },
    )


@role_required(User.ROLE_CLINIC)
def clinic_application_detail(request, app_id):
    """Просмотр заявки пациента, относящейся к данной клинике."""
    clinic = _get_clinic_profile(request.user)
    application = get_object_or_404(
        CreditApplication.objects.select_related('patient', 'service'),
        pk=app_id,
        clinic=clinic,
    )
    if application.status == CreditApplication.STATUS_DRAFT:
        raise Http404('Черновик пациента недоступен для просмотра клиникой.')

    can_confirm_service = (
        application.status == CreditApplication.STATUS_CONTRACT_SIGNED
        and not application.clinic_service_confirmed
    )
    payout = getattr(application, 'payout', None)

    return render(
        request,
        'credits/clinic_application_detail.html',
        {
            'clinic': clinic,
            'application': application,
            'can_confirm_service': can_confirm_service,
            'payout': payout,
        },
    )


@role_required(User.ROLE_CLINIC)
@require_POST
def clinic_confirm_service(request, app_id):
    """Подтверждение клиникой факта оказания медицинской услуги."""
    clinic = _get_clinic_profile(request.user)
    application = get_object_or_404(CreditApplication, pk=app_id, clinic=clinic)

    if application.status != CreditApplication.STATUS_CONTRACT_SIGNED:
        messages.error(request, 'Подтвердить оказание услуги можно только после подписания договора пациентом.')
        return redirect('credits:clinic_application_detail', app_id=application.pk)

    if application.clinic_service_confirmed:
        messages.info(request, 'Оказание услуги уже подтверждено ранее.')
        return redirect('credits:clinic_application_detail', app_id=application.pk)

    application.clinic_service_confirmed = True
    application.clinic_confirmed_at = timezone.now()
    application.save(update_fields=['clinic_service_confirmed', 'clinic_confirmed_at', 'updated_at'])
    messages.success(request, 'Факт оказания медицинской услуги подтверждён. Ожидается перечисление от банка.')
    return redirect('credits:clinic_application_detail', app_id=application.pk)


@role_required(User.ROLE_CLINIC)
def clinic_payouts_list(request):
    """Список полученных клиникой демонстрационных выплат от банка."""
    clinic = _get_clinic_profile(request.user)
    payouts = ClinicPayout.objects.filter(clinic=clinic).select_related(
        'application', 'application__service', 'application__patient'
    )
    total_amount = payouts.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return render(
        request,
        'credits/clinic_payouts_list.html',
        {'clinic': clinic, 'payouts': payouts, 'total_amount': total_amount},
    )


# ---------------------------------------------------------------------------
# Панель сотрудника банка
# ---------------------------------------------------------------------------

@role_required(User.ROLE_BANK)
def bank_dashboard(request):
    """Главная панель сотрудника банка: очередь заявок и фильтрация."""
    status_filter = request.GET.get('status', '')
    query = request.GET.get('q', '').strip()

    applications = (
        CreditApplication.objects.exclude(status=CreditApplication.STATUS_DRAFT)
        .select_related('patient', 'clinic', 'service')
        .order_by('-created_at')
    )
    if status_filter:
        applications = applications.filter(status=status_filter)
    if query:
        applications = applications.filter(
            Q(applicant_full_name__icontains=query)
            | Q(clinic__name__icontains=query)
            | Q(service__name__icontains=query)
        )

    base_qs = CreditApplication.objects.exclude(status=CreditApplication.STATUS_DRAFT)
    summary = {
        'pending_count': base_qs.filter(status=CreditApplication.STATUS_PENDING).count(),
        'docs_required_count': base_qs.filter(status=CreditApplication.STATUS_DOCS_REQUIRED).count(),
        'ready_for_payout_count': base_qs.filter(
            status=CreditApplication.STATUS_CONTRACT_SIGNED,
            clinic_service_confirmed=True,
        ).count(),
        'total_count': base_qs.count(),
    }

    return render(
        request,
        'credits/bank_dashboard.html',
        {
            'applications': applications,
            'status_filter': status_filter,
            'query': query,
            'status_choices': [
                c for c in CreditApplication.STATUS_CHOICES if c[0] != CreditApplication.STATUS_DRAFT
            ],
            'summary': summary,
        },
    )


@role_required(User.ROLE_BANK)
def bank_application_detail(request, app_id):
    """Подробное рассмотрение заявки сотрудником банка."""
    application = get_object_or_404(
        CreditApplication.objects.select_related('patient', 'patient__user', 'clinic', 'service', 'reviewed_by'),
        pk=app_id,
    )
    if application.status == CreditApplication.STATUS_DRAFT:
        raise Http404('Черновик пациента ещё не отправлен в банк.')

    if application.scoring_score is None:
        apply_scoring_to_application(application, save=True)

    approve_form = BankApproveForm(initial={'interest_rate': application.interest_rate})
    reject_form = BankRejectForm()
    docs_form = BankRequestDocsForm()
    contract = getattr(application, 'contract', None)
    payout = getattr(application, 'payout', None)

    can_decide = application.status in (
        CreditApplication.STATUS_PENDING,
        CreditApplication.STATUS_DOCS_REQUIRED,
    )
    can_payout = (
        application.status == CreditApplication.STATUS_CONTRACT_SIGNED
        and application.clinic_service_confirmed
        and payout is None
    )

    return render(
        request,
        'credits/bank_application_detail.html',
        {
            'application': application,
            'extra_documents': application.extra_documents.all(),
            'approve_form': approve_form,
            'reject_form': reject_form,
            'docs_form': docs_form,
            'contract': contract,
            'payout': payout,
            'can_decide': can_decide,
            'can_payout': can_payout,
        },
    )


@role_required(User.ROLE_BANK)
@require_POST
def bank_approve_application(request, app_id):
    """Одобрение заявки сотрудником банка и формирование договора."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    if application.status not in (
        CreditApplication.STATUS_PENDING,
        CreditApplication.STATUS_DOCS_REQUIRED,
    ):
        messages.error(request, 'Данная заявка уже обработана.')
        return redirect('credits:bank_application_detail', app_id=application.pk)

    form = BankApproveForm(request.POST)
    if form.is_valid():
        application.interest_rate = form.cleaned_data['interest_rate']
        application.bank_comment = form.cleaned_data['bank_comment']
        application.rejection_reason = ''
        application.status = CreditApplication.STATUS_APPROVED
        application.reviewed_by = request.user
        application.save()
        apply_scoring_to_application(application, save=True)
        contract = create_or_update_contract(application)
        messages.success(
            request,
            f'Заявка #{application.pk} одобрена. Сформирован кредитный договор № {contract.contract_number}.',
        )
    else:
        messages.error(request, 'Проверьте корректность указанной процентной ставки.')

    return redirect('credits:bank_application_detail', app_id=application.pk)


@role_required(User.ROLE_BANK)
@require_POST
def bank_reject_application(request, app_id):
    """Отклонение заявки сотрудником банка с указанием причины."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    if application.status not in (
        CreditApplication.STATUS_PENDING,
        CreditApplication.STATUS_DOCS_REQUIRED,
    ):
        messages.error(request, 'Данная заявка уже обработана.')
        return redirect('credits:bank_application_detail', app_id=application.pk)

    form = BankRejectForm(request.POST)
    if form.is_valid():
        application.status = CreditApplication.STATUS_REJECTED
        application.rejection_reason = form.cleaned_data['rejection_reason']
        application.reviewed_by = request.user
        application.save()
        messages.warning(request, f'Заявка #{application.pk} отклонена.')
    else:
        messages.error(request, 'Необходимо указать причину отклонения заявки.')

    return redirect('credits:bank_application_detail', app_id=application.pk)


@role_required(User.ROLE_BANK)
@require_POST
def bank_request_documents(request, app_id):
    """Запрос дополнительных документов у пациента."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    if application.status not in (
        CreditApplication.STATUS_PENDING,
        CreditApplication.STATUS_DOCS_REQUIRED,
    ):
        messages.error(request, 'Запрос документов недоступен для текущего статуса заявки.')
        return redirect('credits:bank_application_detail', app_id=application.pk)

    form = BankRequestDocsForm(request.POST)
    if form.is_valid():
        application.status = CreditApplication.STATUS_DOCS_REQUIRED
        application.bank_comment = form.cleaned_data['bank_comment']
        application.reviewed_by = request.user
        application.save()
        messages.info(request, f'По заявке #{application.pk} запрошены дополнительные документы.')
    else:
        messages.error(request, 'Укажите список необходимых документов.')

    return redirect('credits:bank_application_detail', app_id=application.pk)


@role_required(User.ROLE_BANK)
@require_POST
def bank_generate_contract(request, app_id):
    """Ручное формирование / обновление договора по одобренной заявке."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    if application.status != CreditApplication.STATUS_APPROVED:
        messages.error(request, 'Формирование договора доступно только для одобренных заявок.')
        return redirect('credits:bank_application_detail', app_id=application.pk)

    contract = create_or_update_contract(application)
    messages.success(request, f'Кредитный договор № {contract.contract_number} сформирован.')
    return redirect('credits:bank_application_detail', app_id=application.pk)


@role_required(User.ROLE_BANK)
@require_POST
def bank_confirm_payout(request, app_id):
    """Подтверждение демонстрационной выплаты средств медицинской организации."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    note = request.POST.get('note', '').strip()
    try:
        payout = process_clinic_payout(application, request.user, note=note)
        messages.success(
            request,
            f'Выплата клинике «{payout.clinic.name}» на сумму {payout.amount} сом подтверждена (№ {payout.payout_reference}).',
        )
    except ValidationError as exc:
        messages.error(request, str(exc))

    return redirect('credits:bank_application_detail', app_id=application.pk)


@role_required(User.ROLE_BANK)
def bank_statistics_view(request):
    """Статистическая панель сотрудника банка."""
    stats = get_system_statistics()
    recent_payouts = ClinicPayout.objects.select_related('clinic', 'application')[:8]
    return render(
        request,
        'credits/bank_statistics.html',
        {'stats': stats, 'recent_payouts': recent_payouts},
    )


# ---------------------------------------------------------------------------
# Безопасное скачивание прикреплённых документов
# ---------------------------------------------------------------------------

@login_required
def download_application_document(request, app_id, doc_type, doc_id=None):
    """Скачивание прикреплённого документа с проверкой прав доступа."""
    application = get_object_or_404(CreditApplication, pk=app_id)
    user = request.user

    has_access = (
        user.is_bank_officer
        or user.is_system_admin
        or (user.is_patient and application.patient.user_id == user.id)
    )
    if not has_access:
        raise PermissionDenied('Нет прав на просмотр документа.')

    if doc_type == 'main':
        if not application.document:
            raise Http404('Файл не найден.')
        file_field = application.document
    elif doc_type == 'extra':
        extra = get_object_or_404(ApplicationDocument, pk=doc_id, application=application)
        file_field = extra.file
    else:
        raise Http404('Неизвестный тип документа.')

    if not file_field or not os.path.exists(file_field.path):
        raise Http404('Файл не найден на сервере.')

    return FileResponse(open(file_field.path, 'rb'), as_attachment=False, filename=os.path.basename(file_field.name))
