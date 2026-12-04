"""Add one clearly labeled example account to the local Windows deployment."""

import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "study.settings")

import django

django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse

from desk.imports import create_import, parse_job
from desk.learning import daily_plan, preference
from desk.mail import create_aux, submit_delivery, verification_token
from desk.models import Delivery, Item, ReviewEvent


def send(delivery):
    submit_delivery(delivery.pk)
    delivery.refresh_from_db()
    if delivery.status != Delivery.Status.ACCEPTED:
        raise RuntimeError(delivery.error or delivery.get_status_display())


def main():
    if not settings.DEBUG or settings.SMTP_HOST != "127.0.0.1" or settings.SMTP_MODE != "plain":
        raise RuntimeError("Example setup requires the loopback development inbox.")
    model = get_user_model()
    if model.objects.filter(username="reader").exists():
        print("The reader account already exists. Its password and data were kept.")
        return
    password = secrets.token_urlsafe(16)
    user = model.objects.create_user("reader", password=password)
    print(f"Example username: {user.username}\nExample password: {password}", flush=True)

    sample = ROOT / "examples" / "day-one.md"
    job, _ = create_import(user, ContentFile(sample.read_bytes(), name=sample.name), auto_import=True, demo=True)
    parse_job(job.pk)
    if Item.objects.filter(user=user, demo=True).count() != 5:
        raise RuntimeError("The example import did not produce five items.")

    pref = preference(user)
    pref.email = "reader@example.test"
    pref.save(update_fields=["email"])
    send(create_aux(pref, "verify"))

    client = Client()
    if not client.login(username=user.username, password=password):
        raise RuntimeError("Example login failed.")
    verify = reverse("verify", kwargs={"token": verification_token(pref)})
    client.post(verify)
    pref.refresh_from_db()
    if not pref.verified_at:
        raise RuntimeError("The example inbox verification did not complete.")

    plan = daily_plan(user)
    send(create_aux(pref, "test", plan=plan))
    response = client.get(reverse("plan", kwargs={"plan_id": plan.pk}))
    if response.status_code != 200 or ReviewEvent.objects.filter(user=user).exists():
        raise RuntimeError("The example plan could not be opened without recording progress.")
    client.logout()
    print("Five labeled example items and a test message are ready.")


if __name__ == "__main__":
    main()
