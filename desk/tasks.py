import logging
from datetime import timedelta

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from .imports import parse_job
from .mail import enqueue_digest, expire_jobs, submit_delivery
from .models import Delivery, Heartbeat, ImportJob, Preference

logger = logging.getLogger(__name__)


@shared_task(acks_late=True, reject_on_worker_lost=True, time_limit=600)
def parse_task(job_id):
    parse_job(job_id)


@shared_task(acks_late=True, time_limit=120)
def delivery_task(delivery_id):
    submit_delivery(delivery_id)


def trigger_delivery(id_):
    try:
        delivery_task.delay(id_)
    except Exception:
        logger.warning("Mail queue temporarily unavailable; the scheduler will retry.")


@shared_task
def tick(inline=False):
    now = timezone.now()
    expire_jobs(now)
    Heartbeat.objects.update_or_create(name="scheduler", defaults={"seen_at": now})
    for pref in Preference.objects.filter(enabled=True, verified_at__isnull=False).select_related("user"):
        enqueue_digest(pref.user, now)
    queued_imports = ImportJob.objects.filter(Q(status="queued") | Q(status="parsing", updated_at__lt=now - timedelta(minutes=12)))
    for job_id in queued_imports.order_by("id").values_list("id", flat=True)[:100]:
        if inline:
            parse_job(job_id)
        else:
            parse_task.delay(job_id)
    outstanding = Delivery.objects.filter(Q(status="queued", retry_after__isnull=True)
                                          | Q(status="failed", retry_after__lte=now))
    for delivery_id in outstanding.order_by("id").values_list("id", flat=True)[:200]:
        if inline:
            submit_delivery(delivery_id)
        else:
            trigger_delivery(delivery_id)
