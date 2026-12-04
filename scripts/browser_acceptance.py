"""Exercise the real Django UI and SMTP in an isolated, disposable local instance."""

import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import timedelta
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PASS = "local-browser-acceptance-123"


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start(args, logfile, address):
    with logfile.open("wb") as log:
        process = subprocess.Popen([sys.executable, "manage.py", *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if process.poll() is not None:
                break
            try:
                with urlopen(address, timeout=1) as result:
                    if result.status == 200:
                        return process
            except OSError:
                time.sleep(0.1)
        raise RuntimeError(logfile.read_text(encoding="utf-8", errors="replace"))
    except BaseException:
        stop(process)
        raise


def stop(process):
    if process and process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            process.terminate()
        process.wait(timeout=15)


def command(*args):
    subprocess.run([sys.executable, "manage.py", *args], cwd=ROOT, check=True)


def sign_in(page, base, name):
    page.goto(base + "/login/")
    page.locator("#id_username").fill(name)
    page.locator("#id_password").fill(PASS)
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_role("heading", name="今日学习")).to_be_visible()


class ModelFixture(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        request = json.loads(data["messages"][1]["content"])
        assert self.headers["Authorization"] == "Bearer local-contract-only"
        if request.get("test"):
            reply = {"ok": True}
        else:
            assert set(request) == {"english", "source", "recent_incorrect_answers"}
            quote = "concept" if "concept" in request["source"] else ""
            reply = {"quote": quote, "chinese": "抽象概念", "example": "Consider the concept."}
        payload = json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def health_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), page.url
    undersized = page.locator("button.button:visible, a.button:visible").evaluate_all(
        "(nodes) => nodes.filter(node => node.getBoundingClientRect().height < 44).map(node => node.textContent.trim())")
    assert not undersized, undersized


def screenshot(page, dest, name):
    health_layout(page)
    page.screenshot(path=dest / f"{name}.png", animations="disabled")


def upload(page, base, filename, body):
    page.goto(base + "/imports/")
    page.locator("input[type=file]").set_input_files({"name": filename, "mimeType": "text/markdown", "buffer": body})
    page.get_by_role("button", name="上传并解析").click()
    expect(page.get_by_role("heading", name="学习候选")).to_be_visible()


def inbox_link(page, inbox, subject, path):
    page.goto(inbox)
    page.get_by_role("link", name=subject).first.click()
    link = page.locator("ul a").filter(has_text=path).first
    expect(link).to_be_visible()
    return unescape(link.get_attribute("href"))


def post_rating(base, target, cookie, token, entry, grade):
    payload = urlencode({"action": "rate", "entry": entry, "rating": grade, "csrfmiddlewaretoken": token}).encode()
    req = Request(base + target, data=payload, headers={"Cookie": cookie, "Origin": base, "Referer": base + target})
    with urlopen(req, timeout=10) as response:
        return response.status


def exercise(browser, base, inbox, dest, width, name, user, take_screenshots):
    from django.utils import timezone
    from desk.learning import local_now, preference
    from desk.models import Delivery, Item, ReviewEvent

    size = "desktop" if width == 1440 else "mobile"
    context = browser.new_context(viewport={"width": width, "height": 900 if width == 1440 else 844},
                                  device_scale_factor=1, is_mobile=width == 390, has_touch=width == 390)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append((message.text, message.location.get("url"))) if message.type == "error" else None)
    sign_in(page, base, name)
    expect(page.get_by_role("link", name="导入我的笔记")).to_be_visible()
    expect(page.get_by_role("button", name="试用示例")).to_be_visible()
    health_layout(page)
    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="跳到主要内容")).to_be_focused()
    page.locator(".skip").evaluate("(element) => element.blur()")
    if take_screenshots:
        screenshot(page, dest, size + "-empty")
    # This test deliberately uses the sample as an uploaded note as well as the separately labeled demo.
    filename = "AI 数学英语与连续函数：合并多来源数据后的评估指标、误差分析以及模型在真实业务环境中的验证记录与测试结果.md"
    upload(page, base, filename, (ROOT / "examples" / "day-one.md").read_bytes())
    expect(page.get_by_role("heading", name=filename)).to_be_visible()
    if width == 390:
        page.get_by_role("button", name="原文", exact=True).click()
        expect(page.get_by_role("heading", name="原文片段")).to_be_visible()
        page.get_by_role("button", name="候选", exact=True).click()
    page.get_by_text("查看原文证据").first.click()
    expect(page.locator(".candidate-card").first.get_by_text("第 2 行", exact=False)).to_be_visible()
    if take_screenshots:
        page.evaluate("window.scrollTo(0, 0)")
        screenshot(page, dest, size + "-import")
    page.get_by_role("checkbox", name="选择本页").check()
    page.get_by_role("button", name="采纳选中").click()
    expect(page.get_by_text("已处理 5 项", exact=False)).to_be_visible()
    amount = Item.objects.filter(user=user).count()
    assert amount == 5, amount

    # A second file exercises long Chinese and English and must leave the original five untouched.
    upload(page, base, "长句与原文测试.md", (ROOT / "examples" / "mixed-notes.md").read_bytes())
    page.get_by_role("checkbox", name="选择本页").check()
    page.get_by_role("button", name="采纳选中").click()
    assert Item.objects.filter(user=user, draft=True).count() == 1
    page.goto(base + "/library/")
    page.get_by_role("searchbox").fill("training data")
    page.get_by_role("button", name="筛选").click()
    page.get_by_text("When the training data comes", exact=False).click()
    expect(page.get_by_text("训练数据来自多个来源时", exact=False).first).to_be_visible()
    health_layout(page)
    page.get_by_role("link", name="返回资料库").click()
    expect(page.get_by_role("searchbox")).to_have_value("training data")

    # The sampler shows real fields while retaining the dedicated demo scope.
    page.goto(base + "/")
    if take_screenshots:
        page.get_by_role("button", name="开始复习").focus()
        screenshot(page, dest, size + "-today")
    page.goto(base + "/preferences/")
    page.locator("#id_email").fill(f"qa-{size}@example.test")
    page.locator("#id_frequency").select_option("workdays")
    page.locator("#id_enabled").check()
    page.get_by_role("button", name="保存偏好").click()
    expect(page.get_by_text("学习和推送偏好已保存。")).to_be_visible()
    page.get_by_role("button", name="发送验证邮件").click()
    sent = Delivery.objects.filter(user=user, purpose="verify").first()
    assert sent and sent.status == "accepted", sent.error if sent else page.locator("main").inner_text()

    box = context.new_page()
    verify_url = inbox_link(box, inbox, "确认英语学习邮件的收件地址", "/preferences/verify/")
    page.goto(verify_url)
    assert preference(user).verified_at is None
    page.get_by_role("button", name="确认邮箱").click()
    expect(page.get_by_text("收件邮箱已验证。", exact=True)).to_be_visible()
    page.get_by_role("button", name="发送测试邮件").click()
    test_mail = inbox_link(box, inbox, "[测试] 今天的英语复习", "http://")
    assert test_mail.startswith(base)
    page.locator("#id_style").select_option("prompt")
    page.get_by_role("button", name="更新邮件预览").click()
    expect(page.locator("#email-preview").get_by_text("只看题面", exact=True)).to_be_visible()
    expect(page.locator("#email-preview").get_by_text("偏好模拟", exact=False)).to_be_visible()
    page.locator("#id_style").select_option("memory")
    page.get_by_role("button", name="更新邮件预览").click()
    expect(page.locator("#email-preview").get_by_text("背诵模式", exact=True)).to_be_visible()
    if take_screenshots:
        expect(page.locator("#email-preview .email-paper")).to_have_css("opacity", "1")
        page.locator("#integrations").evaluate("(element) => element.scrollIntoView({block:'start'})")
        screenshot(page, dest, size + "-integrations")
        page.locator("#email-preview").evaluate("(element) => element.scrollIntoView({block:'start'})")
        screenshot(page, dest, size + "-email-preview")
    assert not ReviewEvent.objects.filter(user=user).exists()

    pref = preference(user)
    day = local_now(pref).date()
    if day.weekday() >= 5:
        pref.frequency = "daily"
    pref.send_time = (local_now(pref) - timedelta(minutes=3)).time().replace(second=0, microsecond=0)
    if local_now(pref).hour == 0 and local_now(pref).minute < 3:
        pref.send_time = local_now(pref).time().replace(second=0, microsecond=0)
    pref.save()
    command("run_scheduler", "--once")
    digest = Delivery.objects.get(user=user, purpose="digest")
    assert digest.status == "accepted", digest.error
    assert len(digest.snapshot["cards"]) == 5
    url = inbox_link(box, inbox, "今天的英语复习", "/review/")
    assert url.endswith(str(digest.plan_id) + "/")
    other = browser.new_context(viewport={"width": 390, "height": 844})
    second = other.new_page()
    second.goto(url)
    assert "/login/" in second.url
    second.locator("#id_username").fill(name)
    second.locator("#id_password").fill(PASS)
    second.get_by_role("button", name="登录", exact=True).click()
    expect(second.get_by_role("heading", name="英语复习")).to_be_visible()
    second.get_by_role("button", name="揭晓答案").click()
    page.goto(url)
    expect(page.get_by_role("button", name="记住", exact=False)).to_be_visible()
    assert not ReviewEvent.objects.filter(user=user).exists()
    if take_screenshots:
        screenshot(page, dest, size + "-review")

    # Both sessions hit the same real SQLite file through separate HTTP requests.
    target = page.url.removeprefix(base)
    args = []
    for session, tab in ((context, page), (other, second)):
        cookies = "; ".join(f"{c['name']}={c['value']}" for c in session.cookies())
        token = tab.locator("form[data-review-form] input[name=csrfmiddlewaretoken]").get_attribute("value")
        entry = tab.locator("input[name=entry]").get_attribute("value")
        args.append((base, target, cookies, token, entry, "good"))
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda arg: post_rating(*arg), args)) == [200, 200]
    assert ReviewEvent.objects.filter(user=user, formal=True).count() == 1
    assert Item.objects.get(user=user, english="concept").due == day + timedelta(days=1)
    page.goto(url)
    expect(page.get_by_text("1 / 5 项")).to_be_visible()

    # Verify the wrong-answer path, ratings diverge, and historical read-only links are harmless.
    for rating in ("忘记", "轻松", "记住"):
        page.get_by_role("button", name="揭晓答案").click()
        page.get_by_role("button", name=rating, exact=False).click()
    page.get_by_role("textbox", name="你的答案").fill("under")
    page.get_by_role("button", name="提交作答").click()
    expect(page.get_by_text("答错 · 已记录忘记")).to_be_visible()
    page.get_by_role("link", name="继续", exact=True).click()
    expect(page.get_by_role("heading", name="这份计划已结束")).to_be_visible()
    assert ReviewEvent.objects.filter(user=user, formal=True).count() == 5
    assert Item.objects.get(user=user, english="depend on").due == day + timedelta(days=1)
    assert Item.objects.get(user=user, kind="sentence", english__startswith="Every differentiable").due == day + timedelta(days=2)
    page.goto(base + "/stats/")
    expect(page.get_by_role("heading", name="学习统计")).to_be_visible()
    health_layout(page)
    page.goto(base + "/preferences/pause/")
    assert preference(user).enabled
    page.get_by_role("button", name="确认暂停").click()
    assert not preference(user).enabled
    page.locator("#id_ai_enabled").check()
    page.get_by_role("button", name="保存偏好").click()
    page.get_by_role("button", name="测试 自定义兼容接口 连接").click()
    expect(page.get_by_text("模型连接和 JSON 返回已验证。")).to_be_visible()
    page.goto(base + "/library/" + str(Item.objects.get(user=user, english="concept").id) + "/")
    page.get_by_role("button", name="生成建议").click()
    expect(page.get_by_text("已生成待审核的 AI 建议。")).to_be_visible()
    page.get_by_role("button", name="采纳所选").click()
    assert Item.objects.get(user=user, english="concept").chinese == "抽象概念"
    page.get_by_role("button", name="撤回采纳").click()
    assert Item.objects.get(user=user, english="concept").chinese == "概念"
    other.close()
    assert not errors, errors
    context.close()
    return digest


def exercise_batch_import(page, base, user):
    from django.utils import timezone
    from desk.models import Candidate, Item

    upload(page, base, "batch-original.md", "- 短语 | focus on | 专注于".encode())
    page.get_by_role("checkbox", name="选择本页").check()
    page.get_by_role("button", name="采纳选中").click()
    item = Item.objects.get(user=user, english="focus on")
    item.stage = 2
    item.due = timezone.localdate() + timedelta(days=3)
    item.save(update_fields=["stage", "due"])
    original_due = item.due

    note = "\n".join(
        ["- 短语 | focus on | 专注于"] +
        [f"- 短语 | batch phrase {index} | 短语{index}" for index in range(66)] +
        ["- 单词 | concept | 概念", "- 句子 | It makes sense. | 这说得通。"]
    )
    upload(page, base, "cross-page-import.md", note.encode())
    page.get_by_role("checkbox", name="选择 focus on", exact=True).check()
    page.get_by_role("navigation", name="分页", exact=True).get_by_role("link", name="下一页").click()
    page.get_by_role("checkbox", name="选择 batch phrase 33", exact=True).check()
    expect(page.get_by_text("已勾选 2 项")).to_be_visible()
    page.get_by_role("button", name="采纳选中").click()
    expect(page.get_by_text("新增 1 项，合并重复 1 项", exact=False)).to_be_visible()
    item.refresh_from_db()
    assert item.stage == 2 and item.due == original_due and item.fragments.count() == 2
    page.locator(".filter-strip select[name=category]").select_option("phrase")
    page.get_by_role("button", name="筛选", exact=True).click()
    page.get_by_role("checkbox", name="全选当前筛选的 65 项").check()
    expect(page.get_by_text("已选中全部 65 项")).to_be_visible()
    skipped_phrase = page.get_by_role("checkbox", name="选择 batch phrase 0", exact=True)
    skipped_phrase.uncheck()
    expect(page.get_by_text("已勾选 64 项，已排除 1 项")).to_be_visible()
    page.get_by_role("button", name="采纳选中", exact=True).click()
    expect(page.get_by_text("新增 64 项，合并重复 0 项", exact=False)).to_be_visible()
    assert not Item.objects.filter(user=user, english="batch phrase 0").exists()
    page.get_by_role("checkbox", name="全选当前筛选的 1 项").check()
    page.get_by_role("button", name="采纳全部选中项").click()
    expect(page.get_by_text("新增 1 项，合并重复 0 项", exact=False)).to_be_visible()
    assert Item.objects.filter(user=user, kind="phrase", stage=-1, due=None).count() == 66
    assert Candidate.objects.filter(job__document__user=user, status="pending").count() == 2


def main():
    shots = "--no-screenshots" not in sys.argv
    dest = ROOT / "docs" / "screenshots"
    dest.mkdir(parents=True, exist_ok=True)
    temp = ROOT / ".local"
    temp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="browser-", dir=temp, ignore_cleanup_errors=True) as directory:
        staging = Path(directory)
        app, smtp, web, ai = (free_port() for _ in range(4))
        base, inbox = f"http://127.0.0.1:{app}", f"http://127.0.0.1:{web}/"
        os.environ.update(APP_MODE="development", PUBLIC_BASE_URL=base, LOCAL_DATA_ROOT=directory, SMTP_HOST="127.0.0.1",
                          SHIJU_DOTENV=str(staging / "fixture.env"), SHIJU_WINDOWS_LOCAL="0", MAIL_PROFILE="local",
                          DEEPSEEK_API_KEY="", KIMI_API_KEY="", OPENAI_API_KEY="",
                          DEEPSEEK_API_KEY_FILE="", KIMI_API_KEY_FILE="", OPENAI_API_KEY_FILE="", AI_KEY_FILE="",
                          SMTP_PORT=str(smtp), SMTP_MODE="plain", SMTP_USER="", SMTP_PASSWORD="", MAIL_FROM="desk@example.test",
                          AI_ENDPOINT=f"http://127.0.0.1:{ai}/v1/chat/completions", AI_KEY="local-contract-only", AI_MODEL="exercise-fixture",
                          POSTGRES_HOST="", REDIS_URL="memory://", DJANGO_SETTINGS_MODULE="study.settings",
                          PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from desk.imports import create_import
        from desk.models import Delivery, Document, Item, ReviewEvent
        command("migrate", "--noinput")
        server, spool = None, None
        model = ThreadingHTTPServer(("127.0.0.1", ai), ModelFixture)
        model_thread = threading.Thread(target=model.serve_forever, daemon=True)
        model_thread.start()
        try:
            spool = start(["dev_inbox", "--smtp-port", str(smtp), "--web-port", str(web)], staging / "mail.log", inbox)
            server = start(["runserver", f"127.0.0.1:{app}", "--noreload"], staging / "server.log", base + "/health/")
            # Playwright's synchronous API runs an event loop in this single-threaded harness.
            os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL", "chrome"))
                for width, alias in ((1440, "desktop"), (390, "mobile")):
                    name = "学习账号" + ("桌面" if width == 1440 else "手机")
                    user = get_user_model().objects.create_user(name, password=PASS)
                    exercise(browser, base, inbox, dest, width, name, user, shots)
                context = browser.new_context()
                demo_user = get_user_model().objects.create_user("示例账号", password=PASS)
                demo = context.new_page()
                sign_in(demo, base, demo_user.username)
                demo.get_by_role("button", name="试用示例").click()
                expect(demo.get_by_text("示例资料 · 导入核对")).to_be_visible()
                demo.get_by_role("checkbox", name="选择本页").check()
                demo.get_by_role("button", name="采纳选中").click()
                assert Item.objects.filter(user=demo_user, demo=True).count() == 5
                demo.goto(base + "/imports/")
                demo.get_by_text("移除示例", exact=True).click()
                demo.get_by_role("button", name="确认移除示例").click()
                assert not Item.objects.filter(user=demo_user).exists()
                queued, _ = create_import(demo_user, SimpleUploadedFile("空文件.txt", b""))
                demo.goto(base + f"/imports/{queued.pk}/")
                expect(demo.get_by_role("heading", name="正在处理文件")).to_be_visible()
                command("run_scheduler", "--once")
                expect(demo.get_by_text("文件为空，请补充内容后重新上传。")).to_be_visible()
                demo.get_by_text("编码与重试", exact=True).click()
                demo.get_by_role("button", name="重新解析").click()
                expect(demo.get_by_text("文件为空，请补充内容后重新上传。")).to_be_visible()
                exercise_batch_import(demo, base, demo_user)
                context.close()
                stop(server)
                server = start(["runserver", f"127.0.0.1:{app}", "--noreload"], staging / "server.log", base + "/health/")
                assert ReviewEvent.objects.filter(formal=True).count() == 10
                assert Delivery.objects.filter(purpose="digest", status="accepted").count() == 2
                context = browser.new_context()
                page = context.new_page()
                sign_in(page, base, "学习账号手机")
                expect(page.get_by_role("heading", name="今日计划已完成")).to_be_visible()
                assert Document.objects.filter(demo=False).exclude(user=demo_user).count() == 4
                context.close()
                browser.close()
        finally:
            os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
            stop(server)
            stop(spool)
            model.shutdown()
            model.server_close()
            model_thread.join(timeout=5)
            from django.db import connections
            connections.close_all()
    print("Verified: 1440 px and 390 px, filtered and manual cross-page imports, real local SMTP, "
          "cross-session idempotency, restart persistence.")


if __name__ == "__main__":
    main()
