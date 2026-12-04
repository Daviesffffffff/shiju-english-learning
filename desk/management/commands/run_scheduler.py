import time
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from desk.tasks import tick


class Command(BaseCommand):
    help = "Run the local development scheduler using the regular dispatch services."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, once, **options):
        if not settings.DEBUG:
            raise CommandError("生产环境请使用 Compose 中的 scheduler 和 worker。")
        while True:
            tick(inline=True)
            if once:
                self.stdout.write("本地调度已检查。")
                return
            try:
                time.sleep(30)
            except KeyboardInterrupt:
                return
