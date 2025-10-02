from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from .models import CallCenterData, FileUpload
from .forms import FileUploadForm
from .utils import process_uploaded_file
import os

@login_required
def upload_file(request):
    if not request.user.is_admin_user:
        messages.error(request, 'You do not have permission to upload files.')
        return redirect('dashboard:home')
    # In-page date selection gate: show range picker first on the upload page
    sel_from = (request.session.get('global_filter_from') or '').strip()
    sel_to = (request.session.get('global_filter_to') or '').strip()

    # If this is a date selection submit, set session and refresh the page
    if request.method == 'POST' and request.POST.get('op') == 'set_range':
        from_val = (request.POST.get('from') or '').strip()
        to_val = (request.POST.get('to') or '').strip()
        if not from_val or not to_val:
            messages.error(request, 'Please select both From and To dates.')
        else:
            request.session['global_filter_from'] = from_val
            request.session['global_filter_to'] = to_val
            # After selecting range, show analytics immediately
            return redirect(f"/dashboard/admin/?from={from_val}&to={to_val}")
    
    if request.method == 'POST' and request.POST.get('op') != 'set_range':
        form = FileUploadForm(request.POST, request.FILES)
        if form.is_valid():
            file_upload = form.save(commit=False)
            file_upload.uploaded_by = request.user
            file_upload.save()

            # Process the file (restrict to selected date range)
            file_path = file_upload.file.path
            g_from = (request.session.get('global_filter_from') or '').strip()
            g_to = (request.session.get('global_filter_to') or '').strip()
            success, message, created_count = process_uploaded_file(
                file_path,
                request.user,
                file_upload=file_upload,
                from_date_str=g_from or None,
                to_date_str=g_to or None,
            )

            if success:
                file_upload.processed = True
                file_upload.records_count = created_count
                file_upload.save()
                messages.success(request, message)
                # Flag success for a dashboard toast
                request.session['upload_success'] = {
                    'filename': os.path.basename(file_upload.file.name),
                    'count': created_count,
                }
                # Remember this upload id for exact-sheet analytics
                request.session['active_upload_id'] = file_upload.id
                # Redirect to admin dashboard with the pre-selected date range
                g_from = request.session.get('global_filter_from') or ''
                g_to = request.session.get('global_filter_to') or ''
                # Build URL with query params
                return redirect(f"/dashboard/admin/?from={g_from}&to={g_to}&upload_id={file_upload.id}")
            else:
                # Build a clearer, user-friendly message
                friendly = (
                    "File is not accurate. Please re-upload a file with the correct header row: "
                    "Phone, Call Center, Disposition, Verifier, Date Time, Compliance Manager."
                )
                # If utils provided details, append them
                if isinstance(message, str) and message:
                    friendly = f"{friendly} Details: {message}"
                messages.error(request, friendly)
                # Also persist to session so the error is guaranteed to be visible after redirect
                request.session['upload_error'] = friendly
                # Delete the file upload record if processing failed
                file_upload.delete()

            return redirect('data_management:upload_file')
    else:
        form = FileUploadForm()
    
    recent_uploads = FileUpload.objects.filter(uploaded_by=request.user).order_by('-uploaded_at')[:10]
    # One-time success info for upload page toast
    upload_success = request.session.pop('upload_success', None)
    # One-time error message persisted in session to ensure visibility
    upload_error = request.session.pop('upload_error', None)
    
    has_range = bool((request.session.get('global_filter_from') or '').strip() and (request.session.get('global_filter_to') or '').strip())
    return render(request, 'data_management/upload.html', {
        'form': form,
        'recent_uploads': recent_uploads,
        'upload_success': upload_success,
        'upload_error': upload_error,
        'has_range': has_range,
        'initial_from': request.session.get('global_filter_from', ''),
        'initial_to': request.session.get('global_filter_to', ''),
    })

@login_required
def select_range(request):
    """Pre-upload screen to select a required date range. Stores selection in session."""
    if not request.user.is_admin_user:
        messages.error(request, 'You do not have permission to select range.')
        return redirect('dashboard:home')

    if request.method == 'POST':
        from_val = (request.POST.get('from') or '').strip()
        to_val = (request.POST.get('to') or '').strip()
        if not from_val or not to_val:
            messages.error(request, 'Please select both From and To dates.')
        else:
            request.session['global_filter_from'] = from_val
            request.session['global_filter_to'] = to_val
            return redirect('data_management:upload_file')

    # Defaults: today
    from datetime import date
    today = date.today().strftime('%Y-%m-%d')
    ctx = {
        'initial_from': request.session.get('global_filter_from') or today,
        'initial_to': request.session.get('global_filter_to') or today,
    }
    return render(request, 'data_management/select_range.html', ctx)

@login_required
def upload_preview(request, pk: int):
    """Return a small preview of records for a specific uploaded file.
    Admin only. Shows first 50 rows in a compact table suitable for a modal.
    """
    if not request.user.is_admin_user:
        raise Http404()

    try:
        file_upload = FileUpload.objects.get(pk=pk)
    except FileUpload.DoesNotExist:
        raise Http404()

    # Fetch up to 50 records linked to this upload
    records = CallCenterData.objects.filter(file_upload=file_upload).order_by('-date_time')[:50]

    return render(request, 'data_management/preview.html', {
        'file_upload': file_upload,
        'records': records,
        'total_count': CallCenterData.objects.filter(file_upload=file_upload).count(),
    })

@login_required
def user_data_view(request):
    """View for regular users to see their own data"""
    if request.user.is_admin_user:
        return redirect('dashboard:admin_dashboard')
    
    # Filter data by the user's verifier identity using exact, case-insensitive match
    # Build a set of candidate verifier names derived from the user's profile
    candidates = set()
    if request.user.username:
        candidates.add(request.user.username.strip())
        candidates.add(request.user.username.replace('_', ' ').replace('.', ' ').strip())
    full_name = f"{request.user.first_name} {request.user.last_name}".strip()
    if full_name:
        candidates.add(full_name)
    if request.user.first_name and not request.user.last_name:
        candidates.add(request.user.first_name.strip())
    if request.user.last_name and not request.user.first_name:
        candidates.add(request.user.last_name.strip())

    # Create an OR query for exact, case-insensitive match on any candidate
    name_filter = Q()
    for cand in candidates:
        if cand:
            name_filter |= Q(verifier__iexact=cand)

    # As a final fallback (if no candidates), show nothing
    base_qs = CallCenterData.objects.none() if not name_filter else CallCenterData.objects.filter(name_filter)

    # Limit to the most recent processed upload, so user sees latest sheet only
    from .models import FileUpload
    latest = FileUpload.objects.filter(processed=True).order_by('-uploaded_at').first()
    user_data = base_qs.filter(file_upload=latest) if latest else base_qs
    
    # Search functionality
    search_query = request.GET.get('search', '')
    if search_query:
        user_data = user_data.filter(
            Q(phone__icontains=search_query) |
            Q(call_center__icontains=search_query) |
            Q(disposition__icontains=search_query)
        )
    
    # Pagination
    paginator = Paginator(user_data, 25)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'search_query': search_query,
        'total_records': user_data.count()
    }
    
    return render(request, 'data_management/user_data.html', context)
