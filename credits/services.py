"""
Сервисный слой бизнес-логики ИС «МедКредит»:
- аннуитетный расчёт;
- упрощённый демонстрационный скоринг;
- формирование кредитного договора и графика платежей;
- транзакционная имитация оплаты и выплаты клинике.
"""

import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from credits.models import (
    ClinicPayout,
    CreditApplication,
    CreditContract,
    Payment,
    PaymentSchedule,
)


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def add_months(source_date: date, months: int) -> date:
    """Прибавляет заданное количество месяцев к дате с сохранением корректного дня месяца."""
    month = source_date.month - 1 + months
    year = source_date.year + month // 12
    month = month % 12 + 1
    day = min(source_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def calculate_annuity(amount: Decimal, annual_rate: Decimal, term_months: int) -> dict:
    """
    Рассчитывает аннуитетный платёж, общую сумму выплат и переплату.
    """
    amount = Decimal(amount)
    annual_rate = Decimal(annual_rate)
    term_months = int(term_months)

    if term_months <= 0 or amount <= 0:
        raise ValueError('Сумма и срок кредита должны быть положительными.')

    monthly_rate = annual_rate / Decimal('12') / Decimal('100')

    if monthly_rate == 0:
        monthly_payment = _round_money(amount / Decimal(term_months))
    else:
        factor = (Decimal('1') + monthly_rate) ** term_months
        annuity_coef = (monthly_rate * factor) / (factor - Decimal('1'))
        monthly_payment = _round_money(amount * annuity_coef)

    total_payment = _round_money(monthly_payment * Decimal(term_months))
    overpayment = _round_money(max(total_payment - amount, Decimal('0.00')))

    return {
        'monthly_payment': monthly_payment,
        'total_payment': total_payment,
        'overpayment': overpayment,
        'monthly_rate': monthly_rate,
    }


def evaluate_scoring(application: CreditApplication) -> dict:
    """
    Упрощённый демонстрационный кредитный скоринг (0–100 баллов).
    Учитывает ежемесячный доход, запрашиваемую сумму и желаемый срок кредита.
    """
    calc = calculate_annuity(
        application.requested_amount,
        application.interest_rate,
        application.term_months,
    )
    monthly_payment = calc['monthly_payment']
    income = Decimal(application.monthly_income)

    dti_ratio = (monthly_payment / income * Decimal('100')) if income > 0 else Decimal('100')

    # 1. Нагрузка на доход (макс. 50 баллов)
    if dti_ratio <= Decimal('25'):
        dti_points = 50
        dti_label = 'низкая долговая нагрузка (<= 25% дохода)'
    elif dti_ratio <= Decimal('35'):
        dti_points = 40
        dti_label = 'умеренная долговая нагрузка (<= 35% дохода)'
    elif dti_ratio <= Decimal('45'):
        dti_points = 25
        dti_label = 'повышенная долговая нагрузка (<= 45% дохода)'
    elif dti_ratio <= Decimal('55'):
        dti_points = 10
        dti_label = 'высокая долговая нагрузка (<= 55% дохода)'
    else:
        dti_points = 0
        dti_label = 'критическая долговая нагрузка (> 55% дохода)'

    # 2. Запрашиваемая сумма (макс. 25 баллов)
    req_amount = Decimal(application.requested_amount)
    if req_amount <= Decimal('100000'):
        amount_points = 25
        amount_label = 'небольшая сумма кредита (до 100 000 сом)'
    elif req_amount <= Decimal('250000'):
        amount_points = 18
        amount_label = 'средняя сумма кредита (до 250 000 сом)'
    elif req_amount <= Decimal('500000'):
        amount_points = 10
        amount_label = 'крупная сумма кредита (до 500 000 сом)'
    else:
        amount_points = 5
        amount_label = 'особо крупная сумма кредита (> 500 000 сом)'

    # 3. Срок кредитования (макс. 25 баллов)
    term = int(application.term_months)
    if term <= 12:
        term_points = 25
        term_label = 'короткий срок (до 12 мес.)'
    elif term <= 24:
        term_points = 18
        term_label = 'средний срок (13–24 мес.)'
    elif term <= 36:
        term_points = 10
        term_label = 'длительный срок (25–36 мес.)'
    else:
        term_points = 5
        term_label = 'максимальный срок (> 36 мес.)'

    total_score = dti_points + amount_points + term_points

    if total_score >= 70:
        recommendation = CreditApplication.REC_APPROVED
    elif total_score >= 45:
        recommendation = CreditApplication.REC_REVIEW
    else:
        recommendation = CreditApplication.REC_HIGH_RISK

    notes = (
        f'Плановый платёж: {monthly_payment} сом/мес (~{dti_ratio.quantize(Decimal("0.1"))}% от дохода). '
        f'Критерии: платёжеспособность {dti_points}/50 ({dti_label}); '
        f'сумма {amount_points}/25 ({amount_label}); '
        f'срок {term_points}/25 ({term_label}). '
        f'Итог: {total_score}/100 баллов.'
    )

    return {
        'score': total_score,
        'recommendation': recommendation,
        'notes': notes,
    }


def apply_scoring_to_application(application: CreditApplication, save: bool = True):
    """Рассчитывает и сохраняет результаты скоринга в заявке."""
    result = evaluate_scoring(application)
    application.scoring_score = result['score']
    application.scoring_recommendation = result['recommendation']
    application.scoring_notes = result['notes']
    if save:
        application.save(update_fields=['scoring_score', 'scoring_recommendation', 'scoring_notes'])
    return result


@transaction.atomic
def create_or_update_contract(application: CreditApplication) -> CreditContract:
    """
    Формирует кредитный договор для одобренной заявки.
    Если договор уже существует и не подписан, обновляет расчётные параметры.
    """
    calc = calculate_annuity(
        application.requested_amount,
        application.interest_rate,
        application.term_months,
    )
    existing = getattr(application, 'contract', None)
    if existing and existing.is_signed:
        return existing

    contract_number = (
        existing.contract_number
        if existing
        else f'MK-{timezone.now().year}-{application.pk:04d}'
    )

    contract, _ = CreditContract.objects.update_or_create(
        application=application,
        defaults={
            'contract_number': contract_number,
            'patient_name': application.applicant_full_name,
            'patient_passport': application.applicant_passport,
            'clinic_name': application.clinic.name,
            'service_name': application.service.name,
            'amount': application.requested_amount,
            'interest_rate': application.interest_rate,
            'term_months': application.term_months,
            'monthly_payment': calc['monthly_payment'],
            'total_payment': calc['total_payment'],
            'overpayment': calc['overpayment'],
        },
    )
    return contract


@transaction.atomic
def sign_contract_and_build_schedule(contract: CreditContract) -> CreditContract:
    """
    Подтверждает договор пациентом, переводит заявку в статус «Договор подписан»
    и формирует график ежемесячных платежей.
    """
    if contract.is_signed:
        return contract

    now = timezone.now()
    contract.is_signed = True
    contract.signed_at = now
    contract.save(update_fields=['is_signed', 'signed_at'])

    application = contract.application
    application.status = CreditApplication.STATUS_CONTRACT_SIGNED
    application.save(update_fields=['status', 'updated_at'])

    # Удаляем возможные старые неподписанные черновики графика и создаём актуальный график
    contract.schedule_items.all().delete()

    balance = Decimal(contract.amount)
    monthly_rate = Decimal(contract.interest_rate) / Decimal('12') / Decimal('100')
    monthly_payment = Decimal(contract.monthly_payment)
    start_date = now.date()

    items_to_create = []
    for idx in range(1, contract.term_months + 1):
        due_date = add_months(start_date, idx)
        interest_part = _round_money(balance * monthly_rate)

        if idx == contract.term_months:
            principal_part = balance
            payment_amount = _round_money(principal_part + interest_part)
            new_balance = Decimal('0.00')
        else:
            principal_part = _round_money(monthly_payment - interest_part)
            if principal_part > balance:
                principal_part = balance
            payment_amount = monthly_payment
            new_balance = _round_money(max(balance - principal_part, Decimal('0.00')))

        items_to_create.append(
            PaymentSchedule(
                contract=contract,
                installment_number=idx,
                due_date=due_date,
                amount=payment_amount,
                principal_part=principal_part,
                interest_part=interest_part,
                remaining_balance=new_balance,
                status=PaymentSchedule.STATUS_PENDING,
            )
        )
        balance = new_balance

    PaymentSchedule.objects.bulk_create(items_to_create)

    # Синхронизируем total_payment и overpayment по фактическому графику (учёт округления последнего платежа)
    actual_total = sum(item.amount for item in items_to_create)
    contract.total_payment = _round_money(actual_total)
    contract.overpayment = _round_money(max(contract.total_payment - contract.amount, Decimal('0.00')))
    contract.save(update_fields=['total_payment', 'overpayment'])

    return contract


@transaction.atomic
def process_schedule_payment(schedule_item: PaymentSchedule) -> Payment:
    """
    Демонстрационная оплата очередного платежа по графику.
    """
    locked_item = PaymentSchedule.objects.select_for_update().get(pk=schedule_item.pk)
    if locked_item.status == PaymentSchedule.STATUS_PAID:
        raise ValidationError('Этот платёж уже оплачен.')

    now = timezone.now()
    locked_item.status = PaymentSchedule.STATUS_PAID
    locked_item.paid_at = now
    locked_item.save(update_fields=['status', 'paid_at'])

    ref = f'PAY-{now.strftime("%Y%m%d")}-{uuid.uuid4().hex[:8].upper()}'
    payment = Payment.objects.create(
        contract=locked_item.contract,
        schedule_item=locked_item,
        amount=locked_item.amount,
        transaction_reference=ref,
        status=Payment.STATUS_PAID,
    )
    return payment


@transaction.atomic
def process_clinic_payout(application: CreditApplication, bank_user, note: str = '') -> ClinicPayout:
    """
    Демонстрационное перечисление средств клинике сотрудником банка.
    Доступно после подписания договора пациентом и подтверждения услуги клиникой.
    """
    locked_app = CreditApplication.objects.select_for_update().get(pk=application.pk)

    if locked_app.status == CreditApplication.STATUS_PAID_TO_CLINIC:
        raise ValidationError('Выплата по данной заявке уже проведена.')
    if locked_app.status != CreditApplication.STATUS_CONTRACT_SIGNED:
        raise ValidationError('Выплата возможна только после подписания кредитного договора пациентом.')
    if not locked_app.clinic_service_confirmed:
        raise ValidationError('Клиника ещё не подтвердила оказание медицинской услуги.')

    ref = f'OUT-{timezone.now().strftime("%Y%m%d")}-{uuid.uuid4().hex[:8].upper()}'
    payout = ClinicPayout.objects.create(
        application=locked_app,
        clinic=locked_app.clinic,
        amount=locked_app.requested_amount,
        payout_reference=ref,
        processed_by=bank_user,
        note=note or 'Целевое перечисление за оказанную медицинскую услугу (демо)',
    )

    locked_app.status = CreditApplication.STATUS_PAID_TO_CLINIC
    locked_app.save(update_fields=['status', 'updated_at'])

    return payout
