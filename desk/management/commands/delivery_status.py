from django.core.management.base import BaseCommand
from desk.models import Delivery, Heartbeat


class Command(BaseCommand):
    help = "List redacted delivery outcomes and the last scheduler heartbeat."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=20)

    def handle(self, limit, **options):
        heartbeat = Heartbeat.objects.filter(name="scheduler").first()
        self.stdout.write("scheduler " + (heartbeat.seen_at.isoformat() if heartbeat else "no heartbeat"))
        for row in Delivery.objects.all()[:max(1, min(limit, 100))]:
            self.stdout.write(f"{row.day} #{row.pk} user={row.user_id} {row.purpose} "
                              f"{row.get_status_display()} attempts={row.attempts} {row.message_id} {row.error}")
