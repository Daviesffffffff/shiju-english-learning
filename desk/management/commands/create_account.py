import getpass

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from desk.learning import preference


class Command(BaseCommand):
    help = "Create a private account. The password is entered interactively."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        users = get_user_model()
        if users.objects.filter(username=username).exists():
            raise CommandError("这个账号已存在。")
        user = users(username=username)
        password = getpass.getpass("密码：")
        if not password or password != getpass.getpass("再次输入："):
            raise CommandError("两次密码不一致。")
        try:
            user.full_clean(exclude=["password"])
            password_validation.validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        with transaction.atomic():
            user.set_password(password)
            user.save()
            preference(user)
        self.stdout.write(self.style.SUCCESS("私人账号已创建。"))
