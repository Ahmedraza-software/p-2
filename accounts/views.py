from django.shortcuts import render, redirect
from django.contrib.auth import login, authenticate
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib import messages
from django.urls import reverse_lazy
from django.views.generic import CreateView
from .forms import CustomUserCreationForm, CustomAuthenticationForm, AdminLoginForm
from .models import CustomUser

def root_redirect(request):
    """Smart landing:
    - Authenticated admin -> admin dashboard
    - Authenticated user  -> user dashboard
    - Anonymous           -> admin login (or change to accounts:login if you prefer)
    """
    if request.user.is_authenticated:
        if getattr(request.user, 'is_admin_user', False):
            return redirect('dashboard:admin_dashboard')
        return redirect('dashboard:home')
    return redirect('accounts:admin_login')

class UserRegisterView(CreateView):
    model = CustomUser
    form_class = CustomUserCreationForm
    template_name = 'accounts/register.html'
    success_url = reverse_lazy('accounts:login')
    
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, 'Registration successful! You can now login.')
        return response
    
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('dashboard:home')
        return super().dispatch(request, *args, **kwargs)

class UserLoginView(LoginView):
    form_class = CustomAuthenticationForm
    template_name = 'accounts/login.html'
    
    def form_valid(self, form):
        user = form.get_user()
        if user.is_admin_user:
            messages.error(self.request, 'Admin users cannot login through user portal.')
            return self.form_invalid(form)
        return super().form_valid(form)
    
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('dashboard:home')
        return super().dispatch(request, *args, **kwargs)

def admin_login_view(request):
    if request.user.is_authenticated and request.user.is_admin_user:
        return redirect('dashboard:admin_dashboard')
    
    if request.method == 'POST':
        form = AdminLoginForm(request.POST)
        if form.is_valid():
            user = form.user
            login(request, user)
            return redirect('dashboard:admin_dashboard')
    else:
        form = AdminLoginForm()
    
    return render(request, 'accounts/admin_login.html', {'form': form})

class CustomLogoutView(LogoutView):
    next_page = 'accounts:login'
