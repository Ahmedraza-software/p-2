import pandas as pd
from datetime import datetime
from django.utils import timezone
from .models import CallCenterData, CallCenter

def process_uploaded_file(file_path, uploaded_by, file_upload=None, from_date_str: str | None = None, to_date_str: str | None = None):
    """
    Process uploaded CSV or Excel file and save data to database
    Expected columns: Phone, Call Center, Disposition, Verifier, Date Time, Compliance Manager
    """
    try:
        # Read file based on extension
        if file_path.endswith('.csv'):
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)
        
        # Expected column mapping (display name -> model field)
        expected_columns = {
            'Phone': 'phone',
            'Call Center': 'call_center',
            'Disposition': 'disposition',
            'Verifier': 'verifier',
            'Date Time': 'date_time',
            'Compliance Manager': 'compliance_manager',
        }

        # Normalize incoming columns (strip/casefold) and try to map common variants
        normalized_cols = {str(c).strip(): str(c).strip() for c in df.columns}
        lower_map = {k.lower(): k for k in normalized_cols.keys()}

        # Common alternative names (lowercased variants)
        alternatives = {
            'phone': ['phone', 'phone number', 'phone_no', 'mobile', 'contact', 'contact number'],
            'call center': ['call center', 'callcenter', 'call centre', 'center', 'centre'],
            'disposition': ['disposition', 'status', 'result'],
            'verifier': ['verifier', 'agent', 'employee', 'staff'],
            'date time': ['date time', 'datetime', 'date', 'time', 'timestamp'],
            'compliance manager': ['compliance manager', 'manager', 'supervisor'],
        }

        resolved = {}
        for display_name in expected_columns.keys():
            target_key = None
            # Try exact, case-insensitive match
            if display_name.lower() in lower_map:
                target_key = lower_map[display_name.lower()]
            else:
                # Try alternatives
                for alt in alternatives.get(display_name.lower(), []):
                    if alt.lower() in lower_map:
                        target_key = lower_map[alt.lower()]
                        break
            if target_key is not None:
                resolved[display_name] = target_key

        # If we couldn't resolve all required headers, fail gracefully
        missing_columns = [col for col in expected_columns.keys() if col not in resolved]
        if missing_columns:
            return False, (
                "Missing required columns in header. Expected: "
                + ", ".join(expected_columns.keys())
                + ". Found: "
                + ", ".join([str(c) for c in df.columns])
            ), 0

        # Rename resolved columns to canonical display names so downstream code works
        df = df.rename(columns={resolved[k]: k for k in resolved})
        
        # Final safety: verify required columns present after normalization
        missing_columns = [col for col in expected_columns.keys() if col not in df.columns]
        if missing_columns:
            return False, f"Missing columns: {', '.join(missing_columns)}", 0
        
        # Build optional date bounds (inclusive)
        dt_from = None
        dt_to = None
        if from_date_str or to_date_str:
            try:
                if from_date_str:
                    dt_from = datetime.strptime(from_date_str, '%Y-%m-%d')
                    dt_from = timezone.make_aware(dt_from) if timezone.is_naive(dt_from) else dt_from
                if to_date_str:
                    dt_to = datetime.strptime(to_date_str, '%Y-%m-%d')
                    dt_to = dt_to.replace(hour=23, minute=59, second=59)
                    dt_to = timezone.make_aware(dt_to) if timezone.is_naive(dt_to) else dt_to
            except Exception:
                dt_from = None
                dt_to = None

        # Process and save data (only rows within [dt_from, dt_to] if provided)
        records_created = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                # Parse datetime robustly
                raw_dt = row['Date Time']
                parsed_date = None

                # 1) Pandas Timestamp or datetime
                if isinstance(raw_dt, pd.Timestamp):
                    parsed_date = raw_dt.to_pydatetime()
                elif hasattr(raw_dt, 'tzinfo') or isinstance(raw_dt, datetime):
                    parsed_date = raw_dt
                else:
                    # 2) Excel serial date (int/float)
                    if isinstance(raw_dt, (int, float)) and not pd.isna(raw_dt):
                        try:
                            # Excel serial origin (Windows): 1899-12-30
                            origin = pd.Timestamp('1899-12-30')
                            parsed_date = (origin + pd.to_timedelta(float(raw_dt), unit='D')).to_pydatetime()
                        except Exception:
                            parsed_date = None
                    
                    # 3) Try pandas to_datetime with dayfirst and inference
                    if parsed_date is None:
                        try:
                            ts = pd.to_datetime(str(raw_dt), dayfirst=True, errors='coerce', infer_datetime_format=True)
                            if pd.notna(ts):
                                parsed_date = ts.to_pydatetime()
                        except Exception:
                            parsed_date = None

                    # 4) Try explicit common formats (includes '22-Sep-2025 5:42:09 PM')
                    if parsed_date is None:
                        fmts = [
                            '%d-%b-%Y %I:%M:%S %p', '%d-%b-%Y %I:%M %p', '%d-%b-%Y',
                            '%d/%b/%Y %H:%M:%S', '%d/%b/%Y %H:%M',
                            '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d',
                            '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', '%m/%d/%Y',
                            '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y',
                        ]
                        s = str(raw_dt)
                        for fmt in fmts:
                            try:
                                parsed_date = datetime.strptime(s, fmt)
                                break
                            except Exception:
                                continue

                # 5) Fallback to now if all failed
                if parsed_date is None:
                    parsed_date = timezone.now()

                # Ensure timezone-aware
                if timezone.is_naive(parsed_date):
                    parsed_date = timezone.make_aware(parsed_date)
                
                # If date bounds provided, skip rows outside range
                if dt_from and parsed_date < dt_from:
                    continue
                if dt_to and parsed_date > dt_to:
                    continue

                # Create record
                CallCenterData.objects.create(
                    phone=str(row['Phone']).strip(),
                    call_center=str(row['Call Center']).strip(),
                    disposition=str(row['Disposition']).strip(),
                    verifier=str(row['Verifier']).strip(),
                    date_time=parsed_date,
                    compliance_manager=str(row['Compliance Manager']).strip(),
                    uploaded_by=uploaded_by,
                    file_upload=file_upload
                )
                records_created += 1
                
            except Exception as e:
                errors.append(f"Row {index + 1}: {str(e)}")
        
        # Ensure CallCenter directory has entries for all call centers found in this file
        try:
            unique_names = set(df['Call Center'].astype(str).map(lambda s: s.strip()))
            for nm in unique_names:
                if nm:
                    CallCenter.objects.get_or_create(name=nm)
        except Exception:
            # directory sync failures shouldn't block upload success
            pass

        if errors and records_created == 0:
            return False, f"No records created. Errors: {'; '.join(errors[:5])}", 0
        
        return True, f"Successfully created {records_created} records", records_created
        
    except Exception as e:
        return False, f"Error processing file: {str(e)}", 0

def get_analytics_data(latest_only=True, from_date_str: str | None = None, to_date_str: str | None = None):
    """
    Get analytics data for dashboard.
    If from/to are provided (YYYY-MM-DD), apply date filters and ignore latest_only.
    """
    from django.db.models import Count
    from .models import FileUpload
    from django.utils import timezone
    
    base_qs = CallCenterData.objects.all()

    # If date filters provided, they take precedence over latest_only
    dt_from = None
    dt_to = None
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

    if from_date_str or to_date_str:
        dt_from = parse_date(from_date_str, end=False)
        dt_to = parse_date(to_date_str, end=True)
        if dt_from:
            base_qs = base_qs.filter(date_time__gte=dt_from)
        if dt_to:
            base_qs = base_qs.filter(date_time__lte=dt_to)
    else:
        # Fallback: restrict to most recent processed upload
        if latest_only:
            latest = FileUpload.objects.filter(processed=True).order_by('-uploaded_at').first()
            if latest is not None:
                base_qs = base_qs.filter(file_upload=latest)
    
    # Top Call Centers by phone sales
    top_call_centers = base_qs.values('call_center').annotate(
        phone_count=Count('phone')
    ).order_by('-phone_count')[:10]
    
    # Top Verifiers by phone sales
    top_verifiers = base_qs.values('verifier', 'compliance_manager').annotate(
        phone_count=Count('phone')
    ).order_by('-phone_count')[:10]
    
    # Top Dispositions
    top_dispositions = base_qs.values('disposition').annotate(
        count=Count('id')
    ).order_by('-count')[:10]
    
    return {
        'top_call_centers': top_call_centers,
        'top_verifiers': top_verifiers,
        'top_dispositions': top_dispositions
    }
