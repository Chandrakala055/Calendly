# Studio Booking — Django + Calendly Integration

In-person consultation booking system for studios across India.
Uses Calendly API v2 + Scheduling API (both FREE with Personal Access Token).

---

## Quick Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set environment variables
Create a `.env` file or export:
```bash
export CALENDLY_PAT=your_personal_access_token
export CALENDLY_ORG_URI=https://api.calendly.com/organizations/YOUR_ORG_ID
```

How to get your PAT:
- Go to calendly.com/integrations/api_webhooks
- Click "Get a token now" → name it → copy it

How to get your Org URI:
```bash
curl https://api.calendly.com/users/me \
  -H "Authorization: Bearer YOUR_PAT"
# Copy the "current_organization" value from the response
```

### 3. Update studio event type URIs in settings.py
After creating event types in Calendly dashboard, get their URIs:
```bash
curl https://api.calendly.com/event_types?organization=YOUR_ORG_URI \
  -H "Authorization: Bearer YOUR_PAT"
```
Update STUDIO_EVENT_TYPES in studio_project/settings.py with the real URIs.

### 4. Run migrations
```bash
python manage.py makemigrations
python manage.py migrate
```

### 5. Create superuser (for Django admin)
```bash
python manage.py createsuperuser
```

### 6. Populate studios from settings
```bash
python manage.py shell -c "
from django.conf import settings
from calendly_app.models import Studio
for city_id, info in settings.STUDIO_EVENT_TYPES.items():
    Studio.objects.get_or_create(
        city_id=city_id,
        defaults={
            'name': info['name'],
            'address': info['address'],
            'event_type_uri': info['event_type_uri'],
        }
    )
print('Studios created!')
"
```

### 7. Run the server
```bash
python manage.py runserver
```

---

## URLs

| URL | Description |
|-----|-------------|
| http://localhost:8000/ | Frontend booking form |
| http://localhost:8000/admin/ | Django admin |
| http://localhost:8000/api/cities/ | List studio cities |
| http://localhost:8000/api/slots/?city=mumbai | Available slots |
| http://localhost:8000/api/book/ (POST) | Book a slot |
| http://localhost:8000/api/bookings/ | All bookings |

---

## Django Admin Features

- **Studios** → manage studio locations, view available slots, book slots
- **Bookings** → view all bookings, filter by studio/status/date, cancel/reschedule links
- **Sync from Calendly** → admin action to sync booking status
- **Sync All** → button to pull all recent bookings from Calendly into DB

---

## Sync Bookings (instead of Webhooks)

Since webhooks need a paid plan, poll Calendly's API periodically:

```bash
# Sync last 30 days + next 60 days
python manage.py sync_bookings

# Custom range
python manage.py sync_bookings --days 7 --future 30
```

### Automate with cron (every 15 minutes):
```bash
*/15 * * * * cd /path/to/studio_booking && python manage.py sync_bookings
```

---

## Project Structure

```
studio_booking/
├── manage.py
├── requirements.txt
├── studio_project/
│   ├── settings.py          # Config + STUDIO_EVENT_TYPES mapping
│   └── urls.py
└── calendly_app/
    ├── calendly_client.py   # All Calendly API calls
    ├── models.py            # Studio + Booking models
    ├── admin.py             # Rich Django admin views
    ├── views.py             # API endpoints for frontend
    ├── urls.py
    ├── templates/
    │   └── calendly_app/
    │       ├── index.html           # Frontend booking form
    │       ├── admin_slots.html     # Admin: view available slots
    │       └── admin_book_slot.html # Admin: book a slot
    └── management/commands/
        └── sync_bookings.py  # Polling command (replaces webhooks)
```
