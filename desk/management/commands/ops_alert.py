import os
from types import SimpleNamespace
from email.utils import make_msgid

from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from desk.mail import SMTPFailure, smtp_submit


class Command(BaseCommand):
    help = "Send an operator alert using the configured SMTP submission service."

    def add_arguments(self, parser):
        parser.add_argument("reason", choices=["certificate"])

    def handle(self, reason, **options):
        recipient = os.environ.get("OPS_ALERT_EMAIL", "")
        if not recipient:
            raise CommandError("OPS_ALERT_EMAIL 未配置，检查 systemd 日志。")
        validate_email(recipient)
        try:
            smtp_submit(SimpleNamespace(recipient=recipient, message_id=make_msgid(domain="study-ops.invalid"), snapshot={
                "subject": "[拾句运维] 公网证书检查失败",
                "text": "HTTPS 当前对外证书不可用，或少于 48 小时到期。请查看 Certbot 续期日志和 Nginx 配置。",
            }))
        except SMTPFailure as exc:
            raise CommandError(str(exc)) from exc
