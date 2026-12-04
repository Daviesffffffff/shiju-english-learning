import html
import re
import threading
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiosmtpd.controller import Controller
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Inbox:
    def __init__(self):
        self.messages = []
        self.lock = threading.Lock()

    async def handle_DATA(self, server, session, envelope):
        message = BytesParser(policy=policy.default).parsebytes(envelope.original_content)
        with self.lock:
            self.messages.insert(0, message)
            del self.messages[200:]
        return "250 Message accepted"


def web_handler(inbox):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with inbox.lock:
                messages = list(inbox.messages)
            selected = re.fullmatch(r"/([0-9]{1,4})", self.path)
            if self.path == "/":
                contents = "<h1>本地开发收件箱</h1><ol>" + "".join(
                    f'<li><a href="/{index}">{html.escape(str(message["Subject"]))}</a> · '
                    f'{html.escape(str(message["To"]))}</li>' for index, message in enumerate(messages)
                ) + "</ol>"
            elif selected and int(selected[1]) < len(messages):
                message = messages[int(selected[1])]
                plain = message.get_body(preferencelist=("plain",))
                rich = message.get_body(preferencelist=("html",))
                text = plain.get_content() if plain else ""
                links = re.findall(r"https?://[^\s<>\"]+", text)
                contents = ('<a href="/">返回收件箱</a><h1>' + html.escape(str(message["Subject"])) + "</h1>"
                            "<pre>" + html.escape(text) + "</pre>" + "<ul>" + "".join(
                                f'<li><a href="{html.escape(link, quote=True)}">{html.escape(link)}</a></li>'
                                for link in dict.fromkeys(links)) + "</ul>")
                if rich:
                    contents += '<iframe title="HTML 邮件" sandbox srcdoc="' + html.escape(rich.get_content(), quote=True) + '"></iframe>'
            else:
                self.send_error(404)
                return
            document = (
                '<!doctype html><html lang="zh-Hans"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>本地开发收件箱</title><style>body{margin:2rem auto;padding:0 1rem;max-width:750px;color:#24332a;'
                'font:16px/1.6 system-ui}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f4ed;padding:1rem}'
                'iframe{width:100%;height:700px;border:1px solid #ddd}a{overflow-wrap:anywhere;color:#195c49}</style>'
                + contents + "</html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; base-uri 'none'")
            self.send_header("Content-Length", str(len(document)))
            self.end_headers()
            self.wfile.write(document)

        def log_message(self, *args):
            pass

    return Handler


class Command(BaseCommand):
    help = "Run a development-only SMTP receiver and inbox on 127.0.0.1."

    def add_arguments(self, parser):
        parser.add_argument("--smtp-port", type=int, default=1025)
        parser.add_argument("--web-port", type=int, default=8025)

    def handle(self, smtp_port, web_port, **options):
        if not settings.DEBUG:
            raise CommandError("开发收件箱只能在开发环境使用。")
        inbox = Inbox()
        receiver = Controller(inbox, hostname="127.0.0.1", port=smtp_port, data_size_limit=16 * 1024**2)
        receiver.start()
        try:
            with HTTPServer(("127.0.0.1", web_port), web_handler(inbox)) as server:
                self.stdout.write(f"开发收件箱 http://127.0.0.1:{web_port}/")
                server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            receiver.stop()
