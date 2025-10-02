from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.root_redirect, name='root'),
    path('login/', views.UserLoginView.as_view(), name='login'),
    path('register/', views.UserRegisterView.as_view(), name='register'),
    path('admin-login/', views.admin_login_view, name='admin_login'),
    path('logout/', views.CustomLogoutView.as_view(), name='logout'),
]
