from django.contrib import admin
from credits.models import (
    ApplicationDocument,
    ClinicPayout,
    CreditApplication,
    CreditContract,
    Payment,
    PaymentSchedule,
)


@admin.register(CreditApplication)
class CreditApplicationAdmin(admin.ModelAdmin):
    list_display = ('id', 'applicant_full_name', 'clinic', 'service', 'requested_amount', 'status', 'scoring_score', 'created_at')
    list_filter = ('status', 'scoring_recommendation', 'clinic')
    search_fields = ('applicant_full_name', 'service__name', 'clinic__name')


@admin.register(ApplicationDocument)
class ApplicationDocumentAdmin(admin.ModelAdmin):
    list_display = ('id', 'application', 'title', 'uploaded_at')


@admin.register(CreditContract)
class CreditContractAdmin(admin.ModelAdmin):
    list_display = ('contract_number', 'patient_name', 'clinic_name', 'amount', 'monthly_payment', 'is_signed')
    list_filter = ('is_signed',)


@admin.register(PaymentSchedule)
class PaymentScheduleAdmin(admin.ModelAdmin):
    list_display = ('contract', 'installment_number', 'due_date', 'amount', 'status')
    list_filter = ('status',)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('transaction_reference', 'contract', 'amount', 'payment_date', 'status')


@admin.register(ClinicPayout)
class ClinicPayoutAdmin(admin.ModelAdmin):
    list_display = ('payout_reference', 'clinic', 'amount', 'created_at')
