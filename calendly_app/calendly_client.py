"""
calendly_client.py
Handles all Calendly API v2 calls.
Supports both PAT (central account) and OAuth (per-executive tokens).
"""

import requests
from datetime import datetime, timedelta, timezone
from django.conf import settings


BASE_URL = 'https://api.calendly.com'
CALENDLY_AUTH_URL = 'https://auth.calendly.com/oauth/token'


def _headers(access_token=None):
    """
    Return auth headers.
    If access_token is provided, use it (OAuth / per-executive).
    Otherwise fall back to central PAT from settings.
    """
    token = access_token or settings.CALENDLY_PAT
    return {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
    }


# ── OAuth ─────────────────────────────────────────────────────────────────────

def get_oauth_token(code):
    """
    Exchange OAuth authorization code for access + refresh tokens.
    Called once after executive connects their Calendly.
    """
    response = requests.post(CALENDLY_AUTH_URL, data={
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': settings.CALENDLY_REDIRECT_URI,
        'client_id': settings.CALENDLY_CLIENT_ID,
        'client_secret': settings.CALENDLY_CLIENT_SECRET,
    })
    response.raise_for_status()
    return response.json()


def refresh_oauth_token(refresh_token):
    """
    Refresh an expired OAuth access token using the refresh token.
    """
    response = requests.post(CALENDLY_AUTH_URL, data={
        'grant_type': 'refresh_token',
        'refresh_token': refresh_token,
        'client_id': settings.CALENDLY_CLIENT_ID,
        'client_secret': settings.CALENDLY_CLIENT_SECRET,
    })
    response.raise_for_status()
    return response.json()


def get_fresh_token(executive):
    """
    Returns a valid access token for an executive.
    Refreshes automatically if expired.
    """
    from django.utils import timezone as dj_timezone

    now = dj_timezone.now()

    # Refresh if expired or expiring in next 5 minutes
    if executive.calendly_token_expiry and executive.calendly_token_expiry <= now + timedelta(minutes=5):
        token_data = refresh_oauth_token(executive.calendly_refresh_token)
        executive.calendly_access_token = token_data['access_token']
        executive.calendly_refresh_token = token_data.get('refresh_token', executive.calendly_refresh_token)
        executive.calendly_token_expiry = now + timedelta(seconds=token_data['expires_in'])
        executive.save()

    return executive.calendly_access_token


# ── User ──────────────────────────────────────────────────────────────────────

def get_current_user(access_token):
    """
    GET /users/me
    Get the Calendly user info for a given access token.
    Used after OAuth to get executive's user URI and org URI.
    """
    url = f'{BASE_URL}/users/me'
    response = requests.get(url, headers=_headers(access_token))
    response.raise_for_status()
    return response.json()['resource']


# ── Event Types ───────────────────────────────────────────────────────────────

def get_event_types_for_user(access_token, user_uri):
    """
    GET /event_types
    Get all event types for a specific executive (by their user URI).
    """
    url = f'{BASE_URL}/event_types'
    params = {'user': user_uri, 'count': 50}
    response = requests.get(url, headers=_headers(access_token), params=params)
    response.raise_for_status()
    return response.json()['collection']


# ── Available Slots ───────────────────────────────────────────────────────────

def get_available_slots(event_type_uri, start_dt=None, end_dt=None, access_token=None):
    """
    GET /event_type_available_times
    Returns available slots for an event type.
    Max 7-day window per request.
    """
    now = datetime.now(timezone.utc)
    # add buffer so start_time is strictly in the future (Calendly requires it)
    buffer = timedelta(seconds=10)
    start_dt = start_dt or (now + buffer)
    end_dt = end_dt or (now + timedelta(days=7) + buffer)

    # Enforce 7-day limit
    max_end = start_dt + timedelta(days=7)
    if end_dt > max_end:
        end_dt = max_end

    url = f'{BASE_URL}/event_type_available_times'
    params = {
        'event_type': event_type_uri,
        'start_time': start_dt.strftime('%Y-%m-%dT%H:%M:%S.000000Z'),
        'end_time': end_dt.strftime('%Y-%m-%dT%H:%M:%S.000000Z'),
    }
    response = requests.get(url, headers=_headers(access_token), params=params)
    response.raise_for_status()
    return response.json()['collection']


def get_available_slots_range(event_type_uri, days=7, access_token=None):
    """Fetch slots across multiple 7-day windows."""
    all_slots = []
    now = datetime.now(timezone.utc)
    buffer = timedelta(seconds=10)

    for week in range(0, days, 7):
        start = now + timedelta(days=week) + buffer
        end = now + timedelta(days=min(week + 7, days)) + buffer
        slots = get_available_slots(event_type_uri, start, end, access_token)
        all_slots.extend(slots)

    return all_slots


# ── Book Slot ─────────────────────────────────────────────────────────────────

def book_slot(event_type_uri, start_time_utc, name, email,
              access_token=None, timezone_str='Asia/Kolkata', location=None):
    """
    POST /invitees
    Books a slot using the Calendly Scheduling API.
    Uses executive's OAuth token if provided, else central PAT.

    The Calendly API requires a `location` object if the event type has any
    location configuration.  We accept a `location` dict and attach it when
    present, otherwise the payload remains the same as before (suitable for
    event types that don't require a location).
    """
    url = f'{BASE_URL}/invitees'
    payload = {
        'event_type': event_type_uri,
        'start_time': start_time_utc,
        'invitee': {
            'name': name,
            'email': email,
            'timezone': timezone_str,
        }
    }
    if location:
        payload['location'] = location
    response = requests.post(url, headers=_headers(access_token), json=payload)
    response.raise_for_status()
    return response.json()['resource']


# ── Event Type Helpers ───────────────────────────────────────────────────────


def get_event_type(event_type_uri, access_token=None):
    """
    Return the full event type resource for a given URI.  Used to inspect
    locations and other configuration before booking.
    """
    response = requests.get(event_type_uri, headers=_headers(access_token))
    response.raise_for_status()
    return response.json()['resource']


# ── Scheduled Events ──────────────────────────────────────────────────────────

def get_scheduled_events(min_start_time=None, max_start_time=None,
                         status='active', access_token=None, org_uri=None):
    """GET /scheduled_events — list all booked events."""
    url = f'{BASE_URL}/scheduled_events'
    params = {
        'organization': org_uri or settings.CALENDLY_ORG_URI,
        'count': 100,
        'status': status,
    }
    if min_start_time:
        params['min_start_time'] = min_start_time
    if max_start_time:
        params['max_start_time'] = max_start_time

    response = requests.get(url, headers=_headers(access_token), params=params)
    response.raise_for_status()
    return response.json()['collection']


def get_event_invitees(event_uuid, access_token=None):
    """GET /scheduled_events/{uuid}/invitees"""
    url = f'{BASE_URL}/scheduled_events/{event_uuid}/invitees'
    response = requests.get(url, headers=_headers(access_token))
    response.raise_for_status()
    return response.json()['collection']
