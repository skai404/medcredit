from django.urls import path
from catalog import views

app_name = 'catalog'

urlpatterns = [
    path('clinics/', views.clinics_list_view, name='clinics_list'),
    path('clinics/<int:clinic_id>/', views.clinic_detail_view, name='clinic_detail'),
    path('services/', views.services_list_view, name='services_list'),
    # Управление услугами клиники
    path('clinic/services/', views.clinic_services_manage, name='clinic_services_manage'),
    path('clinic/services/add/', views.clinic_service_create, name='clinic_service_create'),
    path('clinic/services/<int:service_id>/edit/', views.clinic_service_edit, name='clinic_service_edit'),
    path('clinic/services/<int:service_id>/delete/', views.clinic_service_delete, name='clinic_service_delete'),
]
