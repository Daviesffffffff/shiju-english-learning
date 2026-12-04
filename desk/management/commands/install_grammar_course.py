import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from desk.grammar import install_course, install_expansion


class Command(BaseCommand):
    help = "Import validated AI grammar lessons into a learner's course and library."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--input", type=Path, required=True)
        parser.add_argument("--expanded", action="store_true", help="Update the existing chapters with detailed knowledge points.")

    def handle(self, *args, **options):
        user_model = get_user_model()
        try:
            user = user_model.objects.get(username=options["username"], is_active=True)
        except user_model.DoesNotExist as exc:
            raise CommandError("找不到指定的启用账号。") from exc
        try:
            data = json.loads(options["input"].read_text(encoding="utf-8-sig"))
            if options["expanded"]:
                count = install_expansion(user, data)
                result = f"已更新 {count} 个语法章节的详细内容。"
            else:
                count = install_course(user, data)
                result = f"已导入 {count} 节新语法课。"
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(result))
