from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.home, name='home'),
    path('admin/', views.admin_dashboard, name='admin_dashboard'),
    path('filter/', views.date_filter, name='date_filter'),
    path('metrics/call-center/', views.call_center_metrics, name='call_center_metrics'),
    path('metrics/top-verifiers/', views.top_verifiers_metrics, name='top_verifiers_metrics'),
    path('metrics/top-compliance/', views.top_compliance_metrics, name='top_compliance_metrics'),
    path('metrics/top-dispositions/', views.top_dispositions_metrics, name='top_dispositions_metrics'),
    path('callcenters/', views.call_centers_admin, name='call_centers'),
]
