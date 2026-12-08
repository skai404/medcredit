from django.contrib import admin
from catalog.models import MedicalService


@admin.register(MedicalService)
class MedicalServiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'clinic', 'category', 'price', 'is_active')
    list_filter = ('clinic', 'category', 'is_active')
    search_fields = ('name', 'description', 'clinic__name')
