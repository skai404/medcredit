from django.urls import path
from accounts import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', views.CustomLogoutView.as_view(), name='logout'),
    path('register/', views.register_view, name='register'),
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('profile/patient/', views.patient_profile_view, name='patient_profile'),
    path('profile/clinic/', views.clinic_profile_view, name='clinic_profile'),
    # Панель администратора
    path('admin-panel/', views.admin_dashboard, name='admin_dashboard'),
    path('admin-panel/users/', views.admin_users_list, name='admin_users_list'),
    path('admin-panel/users/create/', views.admin_user_create, name='admin_user_create'),
    path('admin-panel/users/<int:user_id>/', views.admin_user_detail, name='admin_user_detail'),
    path('admin-panel/users/<int:user_id>/edit/', views.admin_user_edit, name='admin_user_edit'),
    path('admin-panel/users/<int:user_id>/toggle-block/', views.admin_user_toggle_block, name='admin_user_toggle_block'),
    path('admin-panel/clinics/', views.admin_clinics_list, name='admin_clinics_list'),
    path('admin-panel/applications/', views.admin_applications_list, name='admin_applications_list'),
]
