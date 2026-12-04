import re
import smtplib
import ssl
from collections import OrderedDict
from contextlib import contextmanager
from datetime import timedelta
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .learning import available_entries, daily_plan, local_now, locked_preference, scheduled_weekdays, select_items, snapshot
from .models import Delivery, Kind

STATE = Delivery.Status
VERIFY_SALT = "desk.recipient.v1"


def url(name, **kwargs):
    return settings.PUBLIC_BASE_URL + reverse(name, kwargs=kwargs)


def verification_token(pref):
    return signing.dumps([pref.user_id, pref.email, str(pref.verification_nonce), settings.MAIL_PROFILE], salt=VERIFY_SALT)


def verification_valid(pref, token):
    try:
        actual = signing.loads(token, salt=VERIFY_SALT, max_age=86400)
        legacy = [pref.user_id, pref.email, str(pref.verification_nonce)]
        return bool(pref.email) and (
            actual == [*legacy, settings.MAIL_PROFILE] or (settings.MAIL_PROFILE == "local" and actual == legacy)
        )
    except signing.BadSignature:
        return False


def plan_cards(pref, day, plan=None):
    if plan:
        return [entry.snapshot | {"new": entry.is_new} for entry in plan.entries.all()]
    items, _, _, _ = select_items(pref, day)
    return [snapshot(item) | {"new": item.stage < 0} for item in items]


def email_context(cards, plan, style):
    counts = {"new": sum(card["new"] for card in cards)}
    counts["review"] = len(cards) - counts["new"]
    groups = OrderedDict()
    answers = []
    for card in cards:
        question = card["kind"] == Kind.QUESTION
        knowledge = card["kind"] == Kind.KNOWLEDGE
        show = card["new"] and style == "memory" and not question
        label = ("新学" if card["new"] else "复习") + " · " + card["kind_label"]
        groups.setdefault(label, [])
        prompt = card["english"] if show or question or knowledge else (card["chinese"] or "回想这个英语表达的含义")
        hint = card["example"] if show else ""
        if not (show or question or knowledge):
            hint = recall_hint(card)
        group_card = card | {"prompt": prompt, "hint": hint, "show": show, "question": question,
                             "options": card["options"] if card["question_type"] == "choice" else []}
        # Keep English in a prompt-only digest even when every card is a Chinese-to-English recall card.
        if not (show or question) and not re.search(r"[A-Za-z]{2}", hint):
            group_card["english_cue"] = "Recall the English expression."
        groups[label].append(group_card)
        if style == "memory" and (question or not show):
            solution = card["answer"] if question else card["chinese"] if knowledge else card["english"]
            if solution:
                detail = card["explanation"] or (card["chinese"] if not question and not knowledge else "")
                answers.append({"solution": solution, "detail": detail})
    return {
        "groups": groups.items(), "answers": answers, "counts": counts, "cards": cards, "style": style,
        "day": plan.day if plan else None, "version": plan.version if plan else None,
        "study_url": url("plan", plan_id=plan.pk) if plan else url("today"),
        "listen_url": url("listen", plan_id=plan.pk) if plan else url("today"),
        "settings_url": url("preferences"), "pause_url": url("pause_digest"),
    }


def recall_hint(card):
    english, example = card["english"], card["example"]
    words = re.findall(r"[A-Za-z]+", english)
    if example and re.fullmatch(r"[A-Za-z][A-Za-z ’'-]*", english):
        first, _, rest = english.partition(" ")
        pattern = r"(?<!\w)" + re.escape(first) + r"(?:s|ed|ing)?" + re.escape(" " + rest if rest else "") + r"(?!\w)"
        masked, matched = re.subn(pattern, "___", example, flags=re.I)
        if matched and not any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", masked, re.I)
                               for word in words if len(word) > 3):
            return masked
    return f"英文提示 {words[0][0]} · {len(words)} 个词" if words else ""


def digest_snapshot(cards, plan, style, test=False):
    ctx = email_context(cards, plan, style)
    title = f"今天的英语复习｜{ctx['counts']['review']} 项复习 · {ctx['counts']['new']} 项新学"
    return {
        "subject": ("[测试] " if test else "") + title,
        "html": render_to_string("mail/digest.html", ctx | {"test": test}),
        "text": render_to_string("mail/digest.txt", ctx | {"test": test}),
        "version": plan.version if plan else None,
        "cards": cards,
    }


class SMTPFailure(ValueError):
    def __init__(self, state, message, transient=False):
        super().__init__(message)
        self.state = state
        self.transient = transient


def real_address(address):
    domain = address.rpartition("@")[2].rstrip(".").casefold()
    return bool(domain) and domain not in {"example.com", "example.org", "example.net", "localhost"} and (
        not domain.endswith((".test", ".invalid", ".example", ".localhost"))
    )


def smtp_configuration_issue():
    if not settings.SMTP_HOST or not 0 < settings.SMTP_PORT < 65536:
        return "请填写有效的 SMTP 主机和端口。"
    if settings.MAIL_PROFILE == "live":
        if settings.SMTP_MODE not in {"starttls", "ssl"}:
            return "真实发信请选择 STARTTLS 或隐式 TLS。"
        if settings.SMTP_HOST.lower() in {"mailpit", "localhost", "127.0.0.1", "::1"}:
            return "真实发信请填写邮箱服务商的 SMTP 主机。"
        if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
            return "请填写 SMTP 账号和发件授权码。"
        if not real_address(settings.MAIL_FROM):
            return "请填写服务商已授权的真实发件地址。"
    elif settings.SMTP_MODE != "plain" or settings.SMTP_HOST.lower() not in {"mailpit", "localhost", "127.0.0.1", "::1"}:
        return "本机模式需要使用本地测试收件箱。外部发信请启用真实 SMTP。"
    try:
        validate_email(settings.MAIL_FROM)
    except ValidationError:
        return "请填写有效的发件地址。"
    return ""


def outgoing_message_id():
    domain = settings.MAIL_FROM.rpartition("@")[2] if settings.MAIL_PROFILE == "live" else "study-digest.invalid"
    return make_msgid(domain=domain.encode("idna").decode("ascii"))


def smtp_error(exc, stage):
    if isinstance(exc, ssl.SSLError):
        if stage == "data":
            return SMTPFailure(STATE.UNKNOWN, "提交期间 TLS 连接中断，请先核查收件箱。")
        return SMTPFailure(STATE.FAILED, "SMTP TLS 校验失败。请检查加密方式、端口和系统证书。")
    if isinstance(exc, smtplib.SMTPResponseException):
        reason = {"connect": "SMTP 连接被拒", "tls": "SMTP TLS 协商失败", "auth": "SMTP 认证失败",
                  "sender": "发件地址被拒", "recipient": "收件人被拒", "data": "服务器明确拒绝接收邮件"}
        return SMTPFailure(STATE.FAILED, f"{reason[stage]}（SMTP {exc.smtp_code}）。", 400 <= exc.smtp_code < 500)
    if isinstance(exc, (smtplib.SMTPServerDisconnected, OSError)) and (
        not isinstance(exc, smtplib.SMTPException) or isinstance(exc, smtplib.SMTPServerDisconnected)
    ):
        if stage == "data":
            return SMTPFailure(STATE.UNKNOWN, "提交后连接中断，无法确认 SMTP 是否接受。请先核查收件箱。")
        return SMTPFailure(STATE.FAILED, "SMTP 网络连接失败。请检查服务器出站连接、主机和端口。", True)
    reason = {"tls": "SMTP 服务不支持所选 TLS 方式。", "auth": "SMTP 服务不支持所配置的认证方式。"}
    return SMTPFailure(STATE.FAILED, reason.get(stage, "SMTP 协议错误，请检查服务商配置。"))


@contextmanager
def smtp_session():
    if issue := smtp_configuration_issue():
        raise SMTPFailure(STATE.FAILED, issue)
    smtp, stage = None, "connect"
    try:
        try:
            if settings.SMTP_MODE == "ssl":
                stage = "tls"
                smtp = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12, context=ssl.create_default_context())
            else:
                smtp = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12)
            smtp.ehlo_or_helo_if_needed()
            if settings.SMTP_MODE == "starttls":
                stage = "tls"
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if settings.MAIL_PROFILE == "live":
                stage = "auth"
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        except (smtplib.SMTPException, OSError) as exc:
            raise smtp_error(exc, stage) from exc
        yield smtp
    finally:
        if smtp:
            try:
                smtp.close()
            except OSError:
                pass


def probe_smtp():
    with smtp_session():
        return


def smtp_submit(delivery):
    if settings.MAIL_PROFILE == "live" and not real_address(delivery.recipient):
        raise SMTPFailure(STATE.FAILED, "真实发信需要使用你实际可收信的邮箱地址。")
    wire = EmailMessage()
    wire["From"] = settings.MAIL_FROM
    wire["To"] = delivery.recipient
    wire["Subject"] = delivery.snapshot["subject"]
    wire["Message-ID"] = delivery.message_id
    wire["Date"] = formatdate()
    wire.set_content(delivery.snapshot["text"])
    if delivery.snapshot.get("html"):
        wire.add_alternative(delivery.snapshot["html"], subtype="html")
    with smtp_session() as smtp:
        stage = "sender"
        try:
            # SMTPUTF8 is negotiated explicitly for internationalized envelope addresses.
            smtp_utf8 = not (settings.MAIL_FROM.isascii() and delivery.recipient.isascii())
            options = ["SMTPUTF8"] if smtp_utf8 else []
            code, problem = smtp.mail(settings.MAIL_FROM, options=options)
            if code != 250:
                raise smtplib.SMTPResponseException(code, problem)
            stage = "recipient"
            code, problem = smtp.rcpt(delivery.recipient)
            if code not in (250, 251, 252):
                raise smtplib.SMTPResponseException(code, problem)
            stage = "data"
            code, problem = smtp.data(wire.as_bytes(policy=SMTP.clone(utf8=smtp_utf8, cte_type="7bit")))
            if code != 250:
                raise smtplib.SMTPResponseException(code, problem)
        except (smtplib.SMTPException, OSError) as exc:
            raise smtp_error(exc, stage) from exc


def create_aux(pref, purpose, plan=None, now=None, preview_day=None):
    day = local_now(pref, now).date()
    if not pref.email:
        raise ValueError("请先保存收件邮箱。")
    if settings.MAIL_PROFILE == "live" and not real_address(pref.email):
        raise ValueError("请保存你实际可收信的邮箱，再发送验证邮件。")
    if issue := smtp_configuration_issue():
        raise ValueError(issue)
    if purpose == "verify":
        link = url("verify", token=verification_token(pref))
        context = {"link": link, "same_pc": settings.WINDOWS_LOCAL}
        body = {
            "subject": "确认英语学习邮件的收件地址",
            "text": render_to_string("mail/verify.txt", context),
            "html": render_to_string("mail/verify.html", context),
        }
    else:
        if not pref.recipient_verified:
            raise ValueError("请先验证收件邮箱。")
        cards = plan_cards(pref, preview_day or day, plan)
        if not cards:
            body = digest_snapshot([], None, pref.style, test=True)
            body["subject"] = "[测试] 英语学习投递检查"
        else:
            body = digest_snapshot(cards, plan, plan.style if plan else pref.style, test=True)
    return Delivery.objects.create(user_id=pref.user_id, day=day, purpose=purpose, plan=plan, recipient=pref.email,
                                   mail_profile=settings.MAIL_PROFILE, message_id=outgoing_message_id(), snapshot=body)


@transaction.atomic
def enqueue_digest(user, now=None):
    pref = locked_preference(user)
    local = local_now(pref, now)
    day = local.date()
    if not pref.enabled or not pref.email or not pref.recipient_verified or local.time() < pref.send_time:
        return None
    if day.weekday() not in scheduled_weekdays(pref):
        return None
    existing = Delivery.objects.filter(user=user, day=day, purpose="digest").first()
    if existing:
        return existing
    plan = daily_plan(user, now)
    if not plan or not available_entries(plan).exists():
        return Delivery.objects.create(user=user, day=day, plan=plan, purpose="digest", status=STATE.SKIPPED,
                                       mail_profile=settings.MAIL_PROFILE,
                                       error="当日没有候选项目或已完成当日计划。")
    return Delivery.objects.create(user=user, day=day, plan=plan, recipient=pref.email,
                                   mail_profile=settings.MAIL_PROFILE, message_id=outgoing_message_id(),
                                   snapshot=digest_snapshot(plan_cards(pref, day, plan), plan, plan.style))


def submit_delivery(id_, now=None, transport=None):
    now = now or timezone.now()
    identity = Delivery.objects.filter(pk=id_).values("user_id").first()
    if not identity:
        return
    with transaction.atomic():
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.get(pk=identity["user_id"])
        pref = locked_preference(user)
        delivery = Delivery.objects.select_for_update().get(pk=id_)
        if delivery.status not in {STATE.QUEUED, STATE.FAILED} or delivery.status == STATE.FAILED and not delivery.retry_after:
            return
        if delivery.retry_after and delivery.retry_after > now:
            return
        skip = preflight(delivery, pref, now)
        if skip:
            delivery.status, delivery.error, delivery.retry_after = STATE.SKIPPED, skip, None
            delivery.save(update_fields=["status", "error", "retry_after", "updated_at"])
            return
        delivery.status = STATE.SENDING
        delivery.attempts += 1
        delivery.retry_after = None
        delivery.save(update_fields=["status", "attempts", "retry_after", "updated_at"])
    try:
        (transport or smtp_submit)(delivery)
        state, error, retry = STATE.ACCEPTED, "", None
    except SMTPFailure as exc:
        state, error = exc.state, str(exc)
        retry = (now + timedelta(minutes=2 ** delivery.attempts)
                 if delivery.purpose == "digest" and exc.transient and delivery.attempts < 4 else None)
    except Exception:
        state, error, retry = STATE.UNKNOWN, "发送进程异常，请核查邮箱后决定是否重发。", None
    Delivery.objects.filter(pk=id_, status=STATE.SENDING, attempts=delivery.attempts).update(
        status=state, error=error[:250], retry_after=retry, updated_at=timezone.now())


def preflight(delivery, pref, now):
    if delivery.mail_profile != settings.MAIL_PROFILE:
        return "发信通道已切换，请在当前通道创建新的验证或测试邮件。"
    if not pref.email or delivery.recipient != pref.email:
        return "收件地址已更改。"
    if delivery.purpose != "verify" and not pref.recipient_verified:
        return "收件地址尚未验证。"
    if delivery.purpose == "digest":
        local = local_now(pref, now)
        if delivery.day != local.date():
            return "已跨过当地日期，跳过过期邮件。"
        if not pref.enabled or local.weekday() not in scheduled_weekdays(pref):
            return "订阅已暂停或今天已设为休息日。"
        if not delivery.plan_id or not available_entries(delivery.plan).exists():
            return "当日计划已经完成或已移除。"
    return ""


def expire_jobs(now):
    Delivery.objects.filter(status=STATE.SENDING, updated_at__lt=now - timedelta(minutes=10)).update(
        status=STATE.UNKNOWN, error="发送进程曾中断，无法确认 SMTP 是否接受。请先核查收件箱。",
        retry_after=None, updated_at=now)


@transaction.atomic
def manual_retry(delivery):
    pref = locked_preference(delivery.user)
    current = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if current.status not in {STATE.UNKNOWN, STATE.FAILED}:
        raise ValueError("此邮件的当前状态不支持重发。")
    reason = preflight(current, pref, timezone.now())
    if reason:
        raise ValueError(reason)
    current.status, current.retry_after, current.error = STATE.QUEUED, None, ""
    current.save(update_fields=["status", "retry_after", "error", "updated_at"])


def cancel_queued(user, reason):
    Delivery.objects.filter(user=user, purpose="digest").filter(
        Q(status=STATE.QUEUED) | Q(status=STATE.FAILED, retry_after__isnull=False)
    ).update(status=STATE.SKIPPED, error=reason, retry_after=None, updated_at=timezone.now())
