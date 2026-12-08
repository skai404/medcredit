from django.urls import path
from credits import views

app_name = 'credits'

urlpatterns = [
    path('calculator/', views.calculator_view, name='calculator'),
    # Пациент
    path('patient/', views.patient_dashboard, name='patient_dashboard'),
    path('patient/applications/create/', views.application_create, name='application_create'),
    path('patient/applications/<int:app_id>/', views.patient_application_detail, name='patient_application_detail'),
    path('patient/applications/<int:app_id>/edit/', views.application_edit, name='application_edit'),
    path('patient/applications/<int:app_id>/upload-doc/', views.patient_upload_document, name='patient_upload_document'),
    path('patient/payments/', views.patient_payments_history, name='patient_payments_history'),
    # Договор и график платежей
    path('contracts/<int:contract_id>/', views.contract_detail, name='contract_detail'),
    path('contracts/<int:contract_id>/sign/', views.contract_sign, name='contract_sign'),
    path('contracts/<int:contract_id>/schedule/', views.payment_schedule_view, name='payment_schedule'),
    path('contracts/<int:contract_id>/schedule/<int:schedule_id>/pay/', views.pay_installment, name='pay_installment'),
    # Клиника
    path('clinic/', views.clinic_dashboard, name='clinic_dashboard'),
    path('clinic/applications/<int:app_id>/', views.clinic_application_detail, name='clinic_application_detail'),
    path('clinic/applications/<int:app_id>/confirm/', views.clinic_confirm_service, name='clinic_confirm_service'),
    path('clinic/payouts/', views.clinic_payouts_list, name='clinic_payouts_list'),
    # Сотрудник банка
    path('bank/', views.bank_dashboard, name='bank_dashboard'),
    path('bank/applications/<int:app_id>/', views.bank_application_detail, name='bank_application_detail'),
    path('bank/applications/<int:app_id>/approve/', views.bank_approve_application, name='bank_approve_application'),
    path('bank/applications/<int:app_id>/reject/', views.bank_reject_application, name='bank_reject_application'),
    path('bank/applications/<int:app_id>/request-docs/', views.bank_request_documents, name='bank_request_documents'),
    path('bank/applications/<int:app_id>/generate-contract/', views.bank_generate_contract, name='bank_generate_contract'),
    path('bank/applications/<int:app_id>/payout/', views.bank_confirm_payout, name='bank_confirm_payout'),
    path('bank/statistics/', views.bank_statistics_view, name='bank_statistics'),
    # Документы
    path('applications/<int:app_id>/docs/main/', views.download_application_document, {'doc_type': 'main'}, name='download_main_doc'),
    path('applications/<int:app_id>/docs/extra/<int:doc_id>/', views.download_application_document, {'doc_type': 'extra'}, name='download_extra_doc'),
]
