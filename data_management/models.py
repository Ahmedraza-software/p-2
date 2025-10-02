from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()

class FileUpload(models.Model):
    file = models.FileField(upload_to='uploads/')
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    records_count = models.IntegerField(default=0)
    processed = models.BooleanField(default=False)
    
    class Meta:
        ordering = ['-uploaded_at']
    
    def __str__(self):
        return f"Upload by {self.uploaded_by.username} at {self.uploaded_at}"

class CallCenterData(models.Model):
    phone = models.CharField(max_length=20)
    call_center = models.CharField(max_length=100)
    disposition = models.CharField(max_length=100)
    verifier = models.CharField(max_length=100)
    date_time = models.DateTimeField()
    compliance_manager = models.CharField(max_length=100)
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE)
    # link each record to the specific uploaded file it came from
    file_upload = models.ForeignKey('FileUpload', on_delete=models.CASCADE, related_name='records', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'call_center_data'
        ordering = ['-date_time']
    
    def __str__(self):
        return f"{self.phone} - {self.call_center} - {self.verifier}"


class CallCenter(models.Model):
    """Directory of known call centers with admin-managed display name and logo."""
    name = models.CharField(max_length=100, unique=True)  # raw name from uploads
    display_name = models.CharField(max_length=150, blank=True, default='')  # admin override
    logo = models.ImageField(upload_to='callcenter_logos/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'call_centers'
        ordering = ['name']

    def __str__(self):
        return self.display_name or self.name
