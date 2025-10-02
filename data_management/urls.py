from django.urls import path
from . import views

app_name = 'data_management'

urlpatterns = [
    path('upload/', views.upload_file, name='upload_file'),
    path('my-data/', views.user_data_view, name='user_data'),
    path('upload/<int:pk>/preview/', views.upload_preview, name='upload_preview'),
    path('select-range/', views.select_range, name='select_range'),
]
