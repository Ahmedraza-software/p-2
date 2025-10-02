from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponseBadRequest
from django.utils import timezone
from datetime import datetime
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from data_management.models import CallCenterData, FileUpload, CallCenter
from django.db.utils import OperationalError
from django.urls import reverse
import re

User = get_user_model()

@login_required
def home(request):
    # Regular users land here
    if request.user.is_admin_user:
        return redirect('dashboard:admin_dashboard')
    return render(request, 'dashboard/home.html')

@login_required
def admin_dashboard(request):
    if not request.user.is_admin_user:
        return redirect('dashboard:home')
    # Read date range from query params; fall back to session (set on upload page)
    filter_from = (request.GET.get('from') or '').strip()
    filter_to = (request.GET.get('to') or '').strip()
    if not filter_from or not filter_to:
        sess_from = (request.session.get('global_filter_from') or '').strip()
        sess_to = (request.session.get('global_filter_to') or '').strip()
        if not filter_from:
            filter_from = sess_from
        if not filter_to:
            filter_to = sess_to

    # Optional exact sheet filter
    upload_id = (request.GET.get('upload_id') or '').strip()
    if not upload_id:
        upload_id = str(request.session.get('active_upload_id') or '').strip()

    # Parse to aware datetimes (reuse local helper like in metrics)
    def parse_date(s, end=False):
        if not s:
            return None
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    qs = CallCenterData.objects.all()
    if upload_id.isdigit():
        qs = qs.filter(file_upload_id=int(upload_id))
    latest_only = (request.GET.get('latest_only') or '0') == '1'
    if latest_only:
        latest = FileUpload.objects.filter(processed=True).order_by('-uploaded_at').first()
        if latest is not None:
            qs = qs.filter(file_upload=latest)
    dt_from = parse_date(filter_from, end=False)
    dt_to = parse_date(filter_to, end=True)
    if dt_from:
        qs = qs.filter(date_time__gte=dt_from)
    if dt_to:
        qs = qs.filter(date_time__lte=dt_to)

    call_centers = list(
        qs.values_list('call_center', flat=True).distinct().order_by('call_center')
    )

    # Compute sold totals per call center (non-empty, non-"missing" dispositions) and rank them
    from django.db.models import Q, Count
    non_empty = ~Q(disposition__isnull=True) & ~Q(disposition__regex=r'^\s*$')
    not_missing = ~Q(disposition__iexact='missing')
    sold_counts = (
        qs.filter(non_empty & not_missing)
          .values('call_center')
          .annotate(sold=Count('id'))
    )
    # Sort by sold desc
    sold_sorted = sorted(sold_counts, key=lambda x: x['sold'], reverse=True)
    rank_map = {}
    total_cc = len(sold_sorted)
    for idx, item in enumerate(sold_sorted, start=1):
        cc = item['call_center']
        sold = item['sold']
        # Simple tiering based on position
        if total_cc <= 1:
            status = 'Average'
        else:
            pct = idx / total_cc
            if pct <= 1/3:
                status = 'Top'
            elif pct <= 2/3:
                status = 'Average'
            else:
                status = 'Low'
        rank_map[cc] = { 'rank': idx, 'sold': sold, 'status': status }

    # Build cards list with rank info for template
    cards = []
    # Prefetch call center directory entries
    try:
        cc_objs = { c.name: c for c in CallCenter.objects.filter(name__in=call_centers) }
    except OperationalError:
        # Table likely missing (migrations not run yet); proceed without directory info
        cc_objs = {}
    for cc in call_centers:
        info = rank_map.get(cc, {'rank': None, 'sold': 0, 'status': '—'})
        cc_dir = cc_objs.get(cc)
        cards.append({
            'name': cc,
            'display_name': (cc_dir.display_name if cc_dir and cc_dir.display_name else cc),
            'logo_url': (cc_dir.logo.url if cc_dir and cc_dir.logo else ''),
            'rank': info.get('rank'),
            'sold': info.get('sold', 0),
            'status': info.get('status', '—'),
        })
    # sort: ranked first by ascending rank, then unranked
    cards.sort(key=lambda c: (c['rank'] is None, c['rank'] if c['rank'] is not None else 1e9))

    return render(request, 'dashboard/admin_dashboard_empty.html', {
        'cards': cards,
        'filter_from': filter_from,
        'filter_to': filter_to,
    })

@login_required
def call_centers_admin(request):
    """Simple management page for call centers: rename display name and upload logo."""
    if not request.user.is_admin_user:
        return redirect('dashboard:home')

    from django.contrib import messages

    # Optional range filter to show only centers currently on the dashboard
    filter_from = (request.GET.get('from') or '').strip()
    filter_to = (request.GET.get('to') or '').strip()
    def parse_date(s, end=False):
        if not s:
            return None
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    if request.method == 'POST':
        cc_id = request.POST.get('id')
        display_name = (request.POST.get('display_name') or '').strip()
        logo_file = request.FILES.get('logo')
        try:
            cc = CallCenter.objects.get(id=cc_id)
            cc.display_name = display_name
            if logo_file:
                cc.logo = logo_file
            cc.save()
            messages.success(request, f"Updated {cc.name}.")
        except CallCenter.DoesNotExist:
            messages.error(request, "Call center not found.")
        # Preserve range params on redirect
        url = reverse('dashboard:call_centers')
        if filter_from or filter_to:
            sep = '?' if '?' not in url else '&'
            url = f"{url}{sep}from={filter_from}&to={filter_to}"
        return redirect(url)

    # GET: list all
    try:
        # If range provided, restrict to centers present in that range
        centers_qs = CallCenter.objects.all()
        dt_from = parse_date(filter_from, end=False)
        dt_to = parse_date(filter_to, end=True)
        if filter_from or filter_to:
            data_qs = CallCenterData.objects.all()
            if dt_from:
                data_qs = data_qs.filter(date_time__gte=dt_from)
            if dt_to:
                data_qs = data_qs.filter(date_time__lte=dt_to)
            names = list(data_qs.values_list('call_center', flat=True).distinct())
            centers_qs = centers_qs.filter(name__in=names)
        centers = centers_qs.order_by('name')
    except OperationalError:
        centers = []
        from django.contrib import messages
        messages.warning(request, 'CallCenter table not created yet. Please run migrations.')
    return render(request, 'dashboard/call_centers.html', {
        'centers': centers,
        'filter_from': filter_from,
        'filter_to': filter_to,
    })

@login_required
def call_center_metrics(request):
    """Return metrics for a specific call center within a date range.
    Response JSON: { sold: int, dispositions: [{name, count}], from, to }
    Missing and avg are computed on the client using provided "sent".
    """
    if not request.user.is_admin_user:
        return HttpResponseBadRequest("Not allowed")

    call_center = (request.GET.get('call_center') or '').strip()
    from_str = (request.GET.get('from') or '').strip()
    to_str = (request.GET.get('to') or '').strip()
    upload_id = (request.GET.get('upload_id') or '').strip()
    if not from_str or not to_str:
        sess_from = (request.session.get('global_filter_from') or '').strip()
        sess_to = (request.session.get('global_filter_to') or '').strip()
        if not from_str:
            from_str = sess_from
        if not to_str:
            to_str = sess_to
    latest_only = (request.GET.get('latest_only') or '0') == '1'

    if not call_center:
        return HttpResponseBadRequest("call_center is required")

    # Base queryset
    qs = CallCenterData.objects.filter(call_center=call_center)
    if upload_id.isdigit():
        qs = qs.filter(file_upload_id=int(upload_id))

    # Filter to latest processed upload if requested
    if latest_only:
        latest = FileUpload.objects.filter(processed=True).order_by('-uploaded_at').first()
        if latest is not None:
            qs = qs.filter(file_upload=latest)

    # Date parsing
    def parse_date(s, end=False):
        if not s:
            return None
        try:
            # Accept YYYY-MM-DD
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                # Set to end of day local time
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    dt_from = parse_date(from_str, end=False)
    dt_to = parse_date(to_str, end=True)

    if dt_from:
        qs = qs.filter(date_time__gte=dt_from)
    if dt_to:
        qs = qs.filter(date_time__lte=dt_to)

    # Total dispositions = all records with a non-empty disposition excluding 'missing'
    from django.db.models import Q
    non_empty = ~Q(disposition__isnull=True) & ~Q(disposition__regex=r'^\s*$')
    not_missing = ~Q(disposition__iexact='missing')
    total = qs.filter(non_empty & not_missing).count()
    # Per requirement: every written disposition counts as sold (except empty/missing)
    sold = total

    # Dispositions breakdown
    from django.db.models import Count
    disp = list(
        qs.values('disposition').annotate(count=Count('id')).order_by('-count')
    )
    dispositions = [{ 'name': d['disposition'], 'count': d['count'] } for d in disp]

    return JsonResponse({
        'call_center': call_center,
        'sold': sold,
        'total': total,
        'dispositions': dispositions,
        'from': from_str,
        'to': to_str,
    })

@login_required
def top_verifiers_metrics(request):
    """Return top verifiers within a date range.
    Response JSON:
    {
      verifiers: [
        { verifier, call_center, sold, types_count, dispositions: [{name,count}] }
      ],
      from, to
    }
    """
    if not request.user.is_admin_user:
        return HttpResponseBadRequest("Not allowed")

    from_str = (request.GET.get('from') or '').strip()
    to_str = (request.GET.get('to') or '').strip()
    upload_id = (request.GET.get('upload_id') or '').strip()
    if not from_str or not to_str:
        sess_from = (request.session.get('global_filter_from') or '').strip()
        sess_to = (request.session.get('global_filter_to') or '').strip()
        if not from_str:
            from_str = sess_from
        if not to_str:
            to_str = sess_to
    limit = int((request.GET.get('limit') or '10').strip() or 10)

    # Base queryset
    qs = CallCenterData.objects.all()
    latest_only = (request.GET.get('latest_only') or '0') == '1'
    if latest_only:
        latest = FileUpload.objects.filter(processed=True).order_by('-uploaded_at').first()
        if latest is not None:
            qs = qs.filter(file_upload=latest)

    # Date parsing
    def parse_date(s, end=False):
        if not s:
            return None
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    dt_from = parse_date(from_str, end=False)
    dt_to = parse_date(to_str, end=True)
    if dt_from:
        qs = qs.filter(date_time__gte=dt_from)
    if dt_to:
        qs = qs.filter(date_time__lte=dt_to)

    # Sold = non-empty, not 'missing'
    from django.db.models import Q
    non_empty = ~Q(disposition__isnull=True) & ~Q(disposition__regex=r'^\s*$')
    not_missing = ~Q(disposition__iexact='missing')
    base = qs.filter(non_empty & not_missing)

    # Helper: normalize verifier name (strip trailing placeholders like vr/cl/self)
    def normalize_verifier(name: str) -> str:
        s = (name or '').strip()
        if not s:
            return ''
        # Remove trailing markers like ' self', ' vr', ' cl' and anything after
        s2 = re.sub(r"\s+(?:self|vr|cl)\b.*$", '', s, flags=re.IGNORECASE).strip()
        return s2 or s

    # Pull minimal rows and aggregate in Python by cleaned verifier
    rows = list(base.values('verifier', 'call_center', 'disposition', 'compliance_manager'))
    agg = {}
    for r in rows:
        key = normalize_verifier(r.get('verifier') or '')
        if key == '':
            key = r.get('verifier') or ''
        a = agg.setdefault(key, { 'sold': 0, 'cc': {}, 'disp': {}, 'mgr': {} })
        a['sold'] += 1
        cc = r.get('call_center') or ''
        a['cc'][cc] = a['cc'].get(cc, 0) + 1
        d = r.get('disposition') or ''
        a['disp'][d] = a['disp'].get(d, 0) + 1
        m = (r.get('compliance_manager') or '').strip()
        if m:
            a['mgr'][m] = a['mgr'].get(m, 0) + 1

    # Build sorted list
    ranked = sorted(({'verifier': k, **v} for k, v in agg.items()), key=lambda x: x['sold'], reverse=True)
    verifiers = []
    for item in ranked[:limit]:
        # primary call center = mode
        primary_cc = ''
        if item['cc']:
            primary_cc = max(item['cc'].items(), key=lambda kv: kv[1])[0]
        disp_out = [ { 'name': n, 'count': c } for n, c in sorted(item['disp'].items(), key=lambda kv: kv[1], reverse=True) ]
        mgr_out = [ { 'name': n, 'count': c } for n, c in sorted(item['mgr'].items(), key=lambda kv: kv[1], reverse=True) ]
        verifiers.append({
            'verifier': item['verifier'],
            'call_center': primary_cc,
            'sold': item['sold'],
            'types_count': len(disp_out),
            'dispositions': disp_out,
            'compliance_managers': mgr_out,
        })

    return JsonResponse({
        'verifiers': verifiers,
        'from': from_str,
        'to': to_str,
        'limit': limit,
    })

@login_required
def top_compliance_metrics(request):
    """Return top compliance managers within a date range.
    Response JSON:
    {
      managers: [
        { manager, sold, verifiers: [{name,count}], dispositions: [{name,count}], call_centers: [{name,count}] }
      ], from, to, limit
    }
    """
    if not request.user.is_admin_user:
        return HttpResponseBadRequest("Not allowed")

    from_str = (request.GET.get('from') or '').strip()
    to_str = (request.GET.get('to') or '').strip()
    upload_id = (request.GET.get('upload_id') or '').strip()
    limit = int((request.GET.get('limit') or '10').strip() or 10)

    qs = CallCenterData.objects.all()

    def parse_date(s, end=False):
        if not s:
            return None
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    dt_from = parse_date(from_str, end=False)
    dt_to = parse_date(to_str, end=True)
    if dt_from:
        qs = qs.filter(date_time__gte=dt_from)
    if dt_to:
        qs = qs.filter(date_time__lte=dt_to)

    from django.db.models import Q, Count
    non_empty = ~Q(disposition__isnull=True) & ~Q(disposition__regex=r'^\s*$')
    not_missing = ~Q(disposition__iexact='missing')
    base = qs.filter(non_empty & not_missing)

    # Aggregate sold per compliance_manager
    sold_per_mgr = list(
        base.values('compliance_manager').annotate(sold=Count('id')).order_by('-sold')
    )

    managers = []
    # Helper to normalize verifier names as above
    def normalize_verifier(name: str) -> str:
        s = (name or '').strip()
        if not s:
            return ''
        return re.sub(r"\s+(?:self|vr|cl)\b.*$", '', s, flags=re.IGNORECASE).strip() or s

    for item in sold_per_mgr[:limit]:
        m = item['compliance_manager'] or ''
        m_qs = base.filter(compliance_manager=m)
        # Aggregate verifiers by cleaned name
        _ver_rows = list(m_qs.values('verifier'))
        v_map = {}
        for r in _ver_rows:
            key = normalize_verifier(r.get('verifier') or '') or (r.get('verifier') or '')
            v_map[key] = v_map.get(key, 0) + 1
        ver_counts = [ { 'verifier': k, 'count': c } for k, c in sorted(v_map.items(), key=lambda kv: kv[1], reverse=True) ]
        disp_counts = list(m_qs.values('disposition').annotate(count=Count('id')).order_by('-count'))
        cc_counts = list(m_qs.values('call_center').annotate(count=Count('id')).order_by('-count'))
        managers.append({
            'manager': m,
            'sold': item['sold'],
            'verifiers': [{ 'name': v['verifier'], 'count': v['count'] } for v in ver_counts],
            'dispositions': [{ 'name': d['disposition'], 'count': d['count'] } for d in disp_counts],
            'call_centers': [{ 'name': c['call_center'], 'count': c['count'] } for c in cc_counts],
        })

    return JsonResponse({
        'managers': managers,
        'from': from_str,
        'to': to_str,
        'limit': limit,
    })

@login_required
def top_dispositions_metrics(request):
    """Return top dispositions within a date range with breakdowns.
    Response JSON:
    {
      dispositions: [
        { name, sold, call_centers: [{name,count}], verifiers: [{name,count}] }
      ], from, to, limit
    }
    """
    if not request.user.is_admin_user:
        return HttpResponseBadRequest("Not allowed")

    from_str = (request.GET.get('from') or '').strip()
    to_str = (request.GET.get('to') or '').strip()
    limit = int((request.GET.get('limit') or '10').strip() or 10)

    qs = CallCenterData.objects.all()

    def parse_date(s, end=False):
        if not s:
            return None
        try:
            dt = datetime.strptime(s, '%Y-%m-%d')
            if end:
                dt = dt.replace(hour=23, minute=59, second=59)
            return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
        except Exception:
            return None

    dt_from = parse_date(from_str, end=False)
    dt_to = parse_date(to_str, end=True)
    if dt_from:
        qs = qs.filter(date_time__gte=dt_from)
    if dt_to:
        qs = qs.filter(date_time__lte=dt_to)

    from django.db.models import Q, Count
    non_empty = ~Q(disposition__isnull=True) & ~Q(disposition__regex=r'^\s*$')
    not_missing = ~Q(disposition__iexact='missing')
    base = qs.filter(non_empty & not_missing)

    # Aggregate sold per disposition
    sold_per_disp = list(
        base.values('disposition').annotate(sold=Count('id')).order_by('-sold')
    )

    out = []
    # Helper to normalize verifier names as above
    def normalize_verifier(name: str) -> str:
        s = (name or '').strip()
        if not s:
            return ''
        return re.sub(r"\s+(?:self|vr|cl)\b.*$", '', s, flags=re.IGNORECASE).strip() or s

    for item in sold_per_disp[:limit]:
        name = item['disposition'] or ''
        d_qs = base.filter(disposition=name)
        cc_counts = list(d_qs.values('call_center').annotate(count=Count('id')).order_by('-count'))
        # Aggregate verifiers by cleaned name
        _ver_rows = list(d_qs.values('verifier'))
        v_map = {}
        for r in _ver_rows:
            key = normalize_verifier(r.get('verifier') or '') or (r.get('verifier') or '')
            v_map[key] = v_map.get(key, 0) + 1
        ver_counts = [ { 'verifier': k, 'count': c } for k, c in sorted(v_map.items(), key=lambda kv: kv[1], reverse=True) ]
        out.append({
            'name': name,
            'sold': item['sold'],
            'call_centers': [{ 'name': c['call_center'], 'count': c['count'] } for c in cc_counts],
            'verifiers': [{ 'name': v['verifier'], 'count': v['count'] } for v in ver_counts],
        })

    return JsonResponse({
        'dispositions': out,
        'from': from_str,
        'to': to_str,
        'limit': limit,
    })

@login_required
def date_filter(request):
    """Lightweight screen to choose a global date range before entering the admin dashboard."""
    if not request.user.is_admin_user:
        return redirect('dashboard:home')

    # Defaults: today
    from datetime import date
    today = date.today().strftime('%Y-%m-%d')
    initial_from = request.GET.get('from') or today
    initial_to = request.GET.get('to') or today

    return render(request, 'dashboard/date_filter.html', {
        'initial_from': initial_from,
        'initial_to': initial_to,
    })
