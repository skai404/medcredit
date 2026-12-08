from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import ClinicProfile, PatientProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_blocked', 'is_active')
    list_filter = ('role', 'is_blocked', 'is_active', 'is_staff')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Роль и статус в МедКредит', {'fields': ('role', 'phone', 'is_blocked')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Роль в МедКредит', {'fields': ('role', 'phone', 'email', 'first_name', 'last_name')}),
    )


@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'user', 'phone', 'monthly_income')
    search_fields = ('full_name', 'user__username', 'phone')


@admin.register(ClinicProfile)
class ClinicProfileAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'phone', 'specialty', 'is_active')
    list_filter = ('city', 'is_active')
    search_fields = ('name', 'address', 'specialty')
