"""
Management command: sync_bookings
Usage: python manage.py sync_bookings [--days 30]

Polls GET /scheduled_events and GET /scheduled_events/{uuid}/invitees
to sync all Calendly bookings into the local Django database.

Run this:
  - Manually from Django admin
  - Via cron job (e.g., every 15 minutes)
  - Via celery beat for scheduled tasks
"""

from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
import pytz

from calendly_app.models import Studio, Booking
from calendly_app import calendly_client as calendly


class Command(BaseCommand):
    help = 'Sync bookings from Calendly into Django DB by polling scheduled_events'

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=30,
            help='How many days back to sync (default: 30)'
        )
        parser.add_argument(
            '--future',
            type=int,
            default=60,
            help='How many days ahead to sync (default: 60)'
        )

    def handle(self, *args, **options):
        days_back = options['days']
        days_ahead = options['future']

        now = datetime.now(pytz.utc)
        min_time = (now - timedelta(days=days_back)).strftime('%Y-%m-%dT%H:%M:%S.000000Z')
        max_time = (now + timedelta(days=days_ahead)).strftime('%Y-%m-%dT%H:%M:%S.000000Z')

        self.stdout.write(f'Syncing Calendly bookings from last {days_back} days...')

        try:
            # Fetch active events
            events = calendly.get_scheduled_events(
                min_start_time=min_time,
                max_start_time=max_time,
                status='active'
            )
            self.stdout.write(f'Found {len(events)} active events from Calendly.')

            # Also fetch canceled events
            canceled_events = calendly.get_scheduled_events(
                min_start_time=min_time,
                max_start_time=max_time,
                status='canceled'
            )
            self.stdout.write(f'Found {len(canceled_events)} canceled events from Calendly.')

            all_events = events + canceled_events
            created_count = 0
            updated_count = 0

            for event in all_events:
                event_uri = event.get('uri', '')
                if not event_uri:
                    continue

                # Get invitees for this event
                try:
                    uuid = event_uri.split('/')[-1]
                    invitees = calendly.get_event_invitees(uuid)
                except Exception as e:
                    self.stdout.write(
                        self.style.WARNING(f'  Could not fetch invitees for {uuid}: {e}')
                    )
                    invitees = []

                # Match studio by event_type URI
                event_type_uri = event.get('event_type', '')
                studio = None
                try:
                    studio = Studio.objects.get(event_type_uri=event_type_uri)
                except Studio.DoesNotExist:
                    self.stdout.write(
                        self.style.WARNING(f'  No studio found for event_type: {event_type_uri}')
                    )

                # Parse times
                start_time_str = event.get('start_time', '')
                end_time_str = event.get('end_time', '')
                dt_start = datetime.fromisoformat(start_time_str.replace('Z', '+00:00')) if start_time_str else None
                dt_end = datetime.fromisoformat(end_time_str.replace('Z', '+00:00')) if end_time_str else None

                for invitee in invitees:
                    booking, created = Booking.objects.update_or_create(
                        calendly_event_uri=event_uri,
                        defaults={
                            'studio': studio,
                            'invitee_name': invitee.get('name', 'Unknown'),
                            'invitee_email': invitee.get('email', ''),
                            'start_time': dt_start,
                            'end_time': dt_end,
                            'status': event.get('status', 'active'),
                            'cancel_url': invitee.get('cancel_url', ''),
                            'reschedule_url': invitee.get('reschedule_url', ''),
                            'calendly_invitee_uri': invitee.get('uri', ''),
                            'synced_at': timezone.now(),
                        }
                    )
                    if created:
                        created_count += 1
                        self.stdout.write(
                            self.style.SUCCESS(
                                f'  ✅ Created: {booking.invitee_name} @ {studio} — {dt_start}'
                            )
                        )
                    else:
                        updated_count += 1
                        self.stdout.write(
                            f'  🔄 Updated: {booking.invitee_name} (status: {event.get("status")})'
                        )

            self.stdout.write(
                self.style.SUCCESS(
                    f'\nSync complete: {created_count} created, {updated_count} updated.'
                )
            )

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Sync failed: {e}'))
            raise
