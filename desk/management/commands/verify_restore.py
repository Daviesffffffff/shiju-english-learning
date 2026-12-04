from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from desk.models import Delivery, Document, Fragment, Item, Plan, ReviewEvent


class Command(BaseCommand):
    help = "Check restored private files and display aggregate row counts."

    def handle(self, **options):
        damaged = 0
        for doc in Document.objects.iterator():
            try:
                with doc.file.open("rb") as source:
                    damaged += hashlib.file_digest(source, "sha256").hexdigest() != doc.checksum
            except FileNotFoundError:
                damaged += 1
        if damaged:
            raise CommandError(f"恢复后有 {damaged} 个原始文件丢失或校验失败。")
        for model in (get_user_model(), Document, Fragment, Item, Plan, ReviewEvent, Delivery):
            self.stdout.write(f"{model.__name__}: {model.objects.count()}")
import hashlib

