from django.contrib import admin
from .models import CallCenterData, FileUpload

@admin.register(CallCenterData)
class CallCenterDataAdmin(admin.ModelAdmin):
    list_display = (
        'phone', 'call_center', 'disposition', 'verifier', 'date_time', 'compliance_manager', 'uploaded_by'
    )
    list_filter = ('call_center', 'disposition', 'verifier', 'compliance_manager', 'uploaded_by')
    search_fields = ('phone', 'call_center', 'disposition', 'verifier', 'compliance_manager')
    date_hierarchy = 'date_time'

@admin.register(FileUpload)
class FileUploadAdmin(admin.ModelAdmin):
    list_display = ('file', 'uploaded_by', 'uploaded_at', 'records_count', 'processed')
    list_filter = ('uploaded_by', 'processed', 'uploaded_at')
    search_fields = ('file',)
