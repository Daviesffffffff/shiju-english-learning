"""Rehearse pg_dump/pg_restore and private-file restore on a test PostgreSQL server."""

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
SEED = """
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.conf import settings
from desk.imports import create_import, parse_job, accept_candidate
from desk.learning import daily_plan, act

user = get_user_model().objects.create_user("restore-fixture", password="fixture-password-only-2026")
body = (settings.BASE_DIR / "examples" / "day-one.md").read_bytes()
job, _ = create_import(user, ContentFile(body, name="restore-fixture.md"))
parse_job(job.pk)
for candidate in job.candidates.all():
    accept_candidate(candidate)
plan = daily_plan(user)
entry = plan.entries.first()
act(user, plan.pk, entry.pk, "reveal")
act(user, plan.pk, entry.pk, "rate", "good")
"""
VERIFY = """
from django.contrib.auth import authenticate, get_user_model
from desk.models import Document, Item, Plan, ReviewEvent

user = authenticate(username="restore-fixture", password="fixture-password-only-2026")
assert user and get_user_model().objects.count() == 1
assert Document.objects.get(user=user).fragments.count() == 6
assert Item.objects.filter(user=user).count() == 5
item = Item.objects.get(user=user, english="concept")
assert item.fragments.count() == 1 and item.stage == 0 and item.due
event = ReviewEvent.objects.get(user=user, item=item)
assert event.rating == "good" and event.next_due == item.due
assert Plan.objects.get(user=user).entries.count() == 5
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--port", type=int, default=55473)
    parser.add_argument("--user", default="postgres")
    args = parser.parse_args()
    pg_bin = args.pg_bin.resolve()
    suffix = ".exe" if os.name == "nt" else ""
    binaries = {command: pg_bin / (command + suffix) for command in ("pg_dump", "pg_restore")}
    if not all(path.is_file() for path in binaries.values()):
        parser.error("Point --pg-bin to a directory containing pg_dump and pg_restore")
    suffix = uuid4().hex[:12]
    original, restored = (f"shiju_drill_{name}_{suffix}" for name in ("original", "restored"))
    auth = {"host": "127.0.0.1", "port": args.port, "user": args.user}
    if os.getenv("PGPASSWORD"):
        auth["password"] = os.environ["PGPASSWORD"]
    temp = ROOT / ".local"
    temp.mkdir(exist_ok=True)

    def manage(env, *command):
        subprocess.run([sys.executable, "manage.py", *command], cwd=ROOT, env=env, check=True)

    with psycopg.connect(dbname="postgres", autocommit=True, **auth) as admin:
        created = []
        try:
            for database in (original, restored):
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
                created.append(database)
            with tempfile.TemporaryDirectory(prefix="restore-", dir=temp) as tmp:
                root = Path(tmp)
                source_files, restored_files = root / "original-files", root / "restored-files"
                dump, packed = root / "database.dump", root / "private.tar.gz"
                common = os.environ | {
                    "POSTGRES_HOST": auth["host"], "POSTGRES_PORT": str(args.port), "POSTGRES_USER": args.user,
                    "POSTGRES_PASSWORD": auth.get("password", ""), "APP_MODE": "development",
                    "PUBLIC_BASE_URL": "http://127.0.0.1:8000", "LOCAL_DATA_ROOT": str(root),
                }
                src = common | {"POSTGRES_DB": original, "PRIVATE_MEDIA_ROOT": str(source_files)}
                dst = common | {"POSTGRES_DB": restored, "PRIVATE_MEDIA_ROOT": str(restored_files)}
                manage(src, "migrate", "--noinput")
                manage(src, "shell", "-c", SEED)
                flags = ["--host", auth["host"], "--port", str(args.port), "--username", args.user, "--no-password"]
                subprocess.run([binaries["pg_dump"], *flags, "--format=custom", "--file", dump, "--dbname", original], check=True)
                with tarfile.open(packed, "w:gz") as archive:
                    archive.add(source_files, arcname=".")
                # Restore into a separate, empty database and directory.
                subprocess.run([binaries["pg_restore"], *flags, "--exit-on-error", "--no-owner", "--dbname", restored, dump],
                               check=True)
                restored_files.mkdir()
                with tarfile.open(packed) as archive:
                    archive.extractall(restored_files, filter="data")
                manage(dst, "verify_restore")
                manage(dst, "shell", "-c", VERIFY)
        finally:
            for database in created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
    print("Verified: PostgreSQL database archive, private files, user login, sources, review stage and next date.")


if __name__ == "__main__":
    main()
