import json
import pytz
from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.http import JsonResponse, HttpResponseRedirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone as dj_timezone
from django.conf import settings

from .models import Studio, Executive, Booking
from . import calendly_client as calendly


# ── Frontend ──────────────────────────────────────────────────────────────────

def index(request):
    return render(request, 'calendly_app/index.html')


# ── GET /api/cities/ ──────────────────────────────────────────────────────────

def api_cities(request):
    """
    Returns active studio cities that have at least one active executive.

    RESPONSE:
    {
        "cities": [
            { "id": "mumbai", "name": "Mumbai Studio", "address": "..." },
            ...
        ]
    }
    """
    studios = Studio.objects.filter(
        is_active=True,
        executives__status='active'
    ).distinct()

    data = [
        {'id': s.city_id, 'name': s.name, 'address': s.address}
        for s in studios
    ]
    return JsonResponse({'cities': data})


# ── GET /api/slots/?city=mumbai&days=7 ────────────────────────────────────────

def api_slots(request):
    """
    Returns merged available slots from ALL active executives in a city.
    Filters out already-booked slots from Django DB.
    Deduplicates slots by start_time across executives.

    QUERY PARAMS:
        city  (required)
        days  (optional, default 7, max 14)

    RESPONSE:
    {
        "studio": { "name": "...", "address": "..." },
        "slots": [
            {
                "start_time": "2026-03-15T09:00:00Z",        // UTC
                "end_time": "2026-03-15T09:30:00Z",
                "start_time_ist": "15 Mar 2026, 02:30 PM IST" // display label
            }
        ]
    }
    """
    city_id = request.GET.get('city', '').strip().lower()
    days = min(int(request.GET.get('days', 7)), 14)

    if not city_id:
        return JsonResponse({'error': 'city parameter is required.'}, status=400)

    try:
        studio = Studio.objects.get(city_id=city_id, is_active=True)
    except Studio.DoesNotExist:
        return JsonResponse({'error': f'Studio not found: {city_id}'}, status=404)

    # Get all active executives in this city
    executives = Executive.objects.filter(
        studio=studio,
        status='active',
        calendly_event_type_uri__isnull=False,
    ).exclude(calendly_event_type_uri='').exclude(calendly_access_token='')

    if not executives.exists():
        return JsonResponse({'error': 'No active executives found for this city.'}, status=404)

    # Fetch slots from ALL executives and merge
    ist = pytz.timezone('Asia/Kolkata')
    seen_times = set()  # deduplicate by start_time
    all_slots = []
    errors = []

    for executive in executives:
        try:
            token = calendly.get_fresh_token(executive)
            slots = calendly.get_available_slots_range(
                executive.calendly_event_type_uri,
                days=days,
                access_token=token,
            )
            for slot in slots:
                start_time = slot['start_time']
                if start_time not in seen_times:
                    seen_times.add(start_time)
                    all_slots.append(slot)
        except Exception as e:
            errors.append(f'{executive.name}: {str(e)}')
            continue  # skip this executive if their token fails, try next

    # Sort by start time
    all_slots.sort(key=lambda x: x['start_time'])

    # Filter out already-booked slots from Django DB
    now = dj_timezone.now()
    end = now + timedelta(days=days)

    booked_start_times = list(
        Booking.objects.filter(
            studio=studio,
            status='active',
            start_time__gte=now,
            start_time__lte=end,
        ).values_list('start_time', flat=True)
    )

    # Convert naive booked datetimes to timezone-aware for comparison
    utc = pytz.UTC
    booked_start_times_aware = [
        booked_dt.replace(tzinfo=utc) if booked_dt.tzinfo is None else booked_dt
        for booked_dt in booked_start_times
    ]

    available = []
    for slot in all_slots:
        slot_dt = datetime.fromisoformat(slot['start_time'].replace('Z', '+00:00'))
        is_booked = any(
            abs((slot_dt - booked_dt).total_seconds()) < 60
            for booked_dt in booked_start_times_aware
        )
        if not is_booked:
            slot_ist = slot_dt.astimezone(ist)
            available.append({
                'start_time': slot['start_time'],
                'end_time': slot.get('end_time', ''),
                'start_time_ist': slot_ist.strftime('%d %b %Y, %I:%M %p IST'),
            })

    return JsonResponse({
        'studio': {'name': studio.name, 'address': studio.address},
        'slots': available,
        'debug': {
            'total_executives': len(executives),
            'errors': errors,
        } if errors else None,
    })


# ── POST /api/book/ ───────────────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['POST'])
def api_book(request):
    """
    Books a slot using round robin — assigns the least-booked executive.

    REQUEST BODY:
    {
        "name":       "Priya Sharma",
        "email":      "priya@example.com",
        "phone":      "9876543210",
        "pin_code":   "560034",
        "city":       "mumbai",
        "start_time": "2026-03-15T09:00:00Z"  // from GET /api/slots/
    }

    SUCCESS RESPONSE:
    {
        "success": true,
        "booking": {
            "id": 42,
            "studio": "Mumbai Studio",
            "start_time": "...",
            "start_time_ist": "15 Mar 2026, 02:30 PM IST",
            "cancel_url": "...",
            "reschedule_url": "..."
        }
    }
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON.'}, status=400)

    name = data.get('name', '').strip()
    email = data.get('email', '').strip()
    phone = data.get('phone', '').strip()
    pin_code = data.get('pin_code', '').strip()
    city = data.get('city', '').strip().lower()
    start_time = data.get('start_time', '').strip()

    if not name:
        return JsonResponse({'success': False, 'error': 'Name is required.'}, status=400)
    if not email or '@' not in email:
        return JsonResponse({'success': False, 'error': 'Valid email is required.'}, status=400)
    if not city:
        return JsonResponse({'success': False, 'error': 'City is required.'}, status=400)
    if not start_time:
        return JsonResponse({'success': False, 'error': 'Please select a time slot.'}, status=400)

    try:
        studio = Studio.objects.get(city_id=city, is_active=True)
    except Studio.DoesNotExist:
        return JsonResponse({'success': False, 'error': f'Studio not found: {city}'}, status=404)

    try:
        dt_utc = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Invalid start_time format.'}, status=400)

    # SQLite hates timezone-aware datetimes when USE_TZ=False.
    from django.conf import settings
    if not getattr(settings, 'USE_TZ', False) and dt_utc.tzinfo is not None:
        dt_utc = dt_utc.replace(tzinfo=None)

    # Race condition check
    if Booking.objects.filter(studio=studio, status='active', start_time=dt_utc).exists():
        return JsonResponse({
            'success': False,
            'error': 'This slot was just booked. Please choose another.',
        }, status=409)

    # Round robin — pick least-booked active executive
    executive = Executive.objects.filter(
        studio=studio,
        status='active',
    ).exclude(calendly_access_token='').exclude(
        calendly_event_type_uri=''
    ).order_by('booking_count', 'id').first()

    if not executive:
        return JsonResponse({'success': False, 'error': 'No available executives.'}, status=404)

    # Book via executive's Calendly token.
    # determine the correct location value from the event type itself; the
    # stored studio address may not match what Calendly expects.  We fetch
    # the event type resource and use its first configured location, if any.
    location = None
    token = calendly.get_fresh_token(executive)
    try:
        et = calendly.get_event_type(executive.calendly_event_type_uri, access_token=token)
        locs = et.get('locations') or []
        if locs:
            # pick the first location object as-is
            location = {
                'kind': locs[0].get('kind'),
                'location': locs[0].get('location'),
            }
    except Exception:
        # if the lookup fails, we'll proceed without a location and let the
        # later booking call surface an error.
        location = None

    try:
        booking_data = calendly.book_slot(
            event_type_uri=executive.calendly_event_type_uri,
            start_time_utc=start_time,
            name=name,
            email=email,
            access_token=token,
            location=location,
        )
    except Exception as e:
        # include response body if available (helps diagnose API errors)
        err_msg = str(e)
        status_code = 500
        details = None
        if hasattr(e, 'response'):
            try:
                err_msg += ' ' + e.response.text
                details = e.response.json()
            except Exception:
                pass
        # if Calendly tells us the slot is already filled, return 409
        if details and isinstance(details, dict):
            for d in details.get('details', []):
                if d.get('code') == 'already_filled':
                    return JsonResponse(
                        {'success': False, 'error': 'That time slot was just taken. Please select another.'},
                        status=409)
        return JsonResponse({'success': False, 'error': f'Booking failed: {err_msg}'}, status=status_code)

    # Save to DB
    ist = pytz.timezone('Asia/Kolkata')
    dt_ist = dt_utc.astimezone(ist)

    booking = Booking.objects.create(
        studio=studio,
        executive=executive,
        invitee_name=name,
        invitee_email=email,
        invitee_phone=phone,
        invitee_pin_code=pin_code,
        start_time=dt_utc,
        calendly_event_uri=booking_data.get('event', ''),
        calendly_invitee_uri=booking_data.get('uri', ''),
        cancel_url=booking_data.get('cancel_url', ''),
        reschedule_url=booking_data.get('reschedule_url', ''),
        status='active',
        synced_at=dj_timezone.now(),
    )

    # Increment executive's booking count (round robin tracking)
    executive.booking_count += 1
    executive.save()

    return JsonResponse({
        'success': True,
        'booking': {
            'id': booking.id,
            'studio': studio.name,
            'address': studio.address,
            'start_time': start_time,
            'start_time_ist': dt_ist.strftime('%d %b %Y, %I:%M %p IST'),
            'cancel_url': booking.cancel_url,
            'reschedule_url': booking.reschedule_url,
        }
    })


# ── Executive Registration ────────────────────────────────────────────────────

def executive_register(request):
    """
    Self-registration page for executives.
    Step 1: Fill in name, email, phone, select city.
    Step 2: Connect Calendly via OAuth.
    """
    studios = Studio.objects.filter(is_active=True)
    error = None

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        city_id = request.POST.get('city_id', '').strip()

        if not all([name, email, city_id]):
            error = 'Name, email and city are required.'
        elif Executive.objects.filter(email=email).exists():
            error = 'An executive with this email already exists.'
        else:
            try:
                studio = Studio.objects.get(city_id=city_id, is_active=True)
                executive = Executive.objects.create(
                    name=name,
                    email=email,
                    phone=phone,
                    studio=studio,
                    status='pending',
                )
                # Store executive ID in session for OAuth callback
                request.session['registering_executive_id'] = executive.id
                # Redirect to Calendly OAuth
                return redirect(build_calendly_oauth_url())
            except Studio.DoesNotExist:
                error = 'Selected studio not found.'
            except Exception as e:
                error = str(e)

    return render(request, 'calendly_app/executive_register.html', {
        'studios': studios,
        'error': error,
    })


def build_calendly_oauth_url():
    """Build the Calendly OAuth authorization URL."""
    params = {
        'client_id': settings.CALENDLY_CLIENT_ID,
        'response_type': 'code',
        'redirect_uri': settings.CALENDLY_REDIRECT_URI,
    }
    return f'https://auth.calendly.com/oauth/authorize?{urlencode(params)}'


# ── OAuth Callback ────────────────────────────────────────────────────────────

def oauth_callback(request):
    """
    Calendly redirects here after executive connects their account.
    Exchanges auth code for tokens and saves to executive profile.
    """
    code = request.GET.get('code')
    error = request.GET.get('error')

    if error or not code:
        return render(request, 'calendly_app/oauth_error.html', {
            'error': error or 'No authorization code received.'
        })

    executive_id = request.session.get('registering_executive_id')
    if not executive_id:
        return render(request, 'calendly_app/oauth_error.html', {
            'error': 'Session expired. Please register again.'
        })

    try:
        executive = Executive.objects.get(id=executive_id)

        # Exchange code for tokens
        token_data = calendly.get_oauth_token(code)
        access_token = token_data['access_token']
        refresh_token = token_data.get('refresh_token', '')
        expires_in = token_data.get('expires_in', 3600)

        # Get executive's Calendly user info
        user_info = calendly.get_current_user(access_token)

        # Get their event types — use first One-on-One type found
        event_types = calendly.get_event_types_for_user(
            access_token, user_info['uri']
        )
        event_type_uri = ''
        for et in event_types:
            if et.get('kind') == 'solo' and et.get('active'):
                event_type_uri = et['uri']
                break

        # Save everything to executive profile
        executive.calendly_access_token = access_token
        executive.calendly_refresh_token = refresh_token
        executive.calendly_token_expiry = dj_timezone.now() + timedelta(seconds=expires_in)
        executive.calendly_user_uri = user_info['uri']
        executive.calendly_org_uri = user_info.get('current_organization', '')
        executive.calendly_event_type_uri = event_type_uri
        executive.status = 'active'
        executive.save()

        # Clear session
        del request.session['registering_executive_id']

        return render(request, 'calendly_app/oauth_success.html', {
            'executive': executive,
            'event_type_uri': event_type_uri,
        })

    except Executive.DoesNotExist:
        return render(request, 'calendly_app/oauth_error.html', {
            'error': 'Executive profile not found.'
        })
    except Exception as e:
        return render(request, 'calendly_app/oauth_error.html', {'error': str(e)})
