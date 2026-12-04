import uuid
from datetime import time

from django.conf import settings
from django.db import models
from django.utils import timezone

USER = settings.AUTH_USER_MODEL


def default_send_time():
    return time.fromisoformat(settings.DEFAULT_DIGEST_TIME)


def default_timezone():
    return settings.TIME_ZONE


class Kind(models.TextChoices):
    WORD = "word", "单词"
    PHRASE = "phrase", "短语"
    SENTENCE = "sentence", "句子"
    KNOWLEDGE = "knowledge", "英语知识"
    QUESTION = "question", "英语题"


class Rating(models.TextChoices):
    FORGOT = "forgot", "忘记"
    HARD = "hard", "吃力"
    GOOD = "good", "记住"
    EASY = "easy", "轻松"


class AIProvider(models.TextChoices):
    DEEPSEEK = "deepseek", "DeepSeek"
    KIMI = "kimi", "Kimi"
    OPENAI = "openai", "OpenAI"
    CUSTOM = "custom", "自定义兼容接口"


class Preference(models.Model):
    user = models.OneToOneField(USER, on_delete=models.CASCADE)
    timezone = models.CharField(max_length=64, default=default_timezone)
    send_time = models.TimeField(default=default_send_time)
    email = models.EmailField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_mail_profile = models.CharField(max_length=5, default="local")
    verification_nonce = models.UUIDField(default=uuid.uuid4)
    enabled = models.BooleanField(default=False)
    frequency = models.CharField(max_length=12, default="daily")
    weekdays = models.JSONField(default=list)
    intervals = models.JSONField(default=list)
    limit = models.PositiveSmallIntegerField(default=15)
    new_limit = models.PositiveSmallIntegerField(default=5)
    kinds = models.JSONField(default=list)
    sources = models.JSONField(default=list)
    tags = models.JSONField(default=list)
    quotas = models.JSONField(default=dict)
    style = models.CharField(max_length=12, default="memory")
    auto_import = models.BooleanField(default=False)
    ai_enabled = models.BooleanField(default=False)
    ai_provider = models.CharField(max_length=12, choices=AIProvider.choices, blank=True)

    @property
    def recipient_verified(self):
        return self.verified_at is not None and self.verified_mail_profile == settings.MAIL_PROFILE


def upload_path(document, filename):
    suffix = filename.rsplit(".", 1)[-1].lower()
    return f"{document.user_id}/{uuid.uuid4().hex}.{suffix}"


class Document(models.Model):
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    checksum = models.CharField(max_length=64)
    file = models.FileField(upload_to=upload_path)
    demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "checksum", "demo"], name="unique_document")]


class ImportJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "排队"
        PARSING = "parsing", "解析中"
        REVIEW = "review", "待确认"
        DONE = "done", "完成"
        FAILED = "failed", "失败"

    document = models.OneToOneField(Document, on_delete=models.CASCADE, related_name="job")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    discovery = models.BooleanField(default=False)
    auto_import = models.BooleanField(default=False)
    encoding = models.CharField(max_length=20, blank=True)
    mapping = models.JSONField(default=dict)
    tables = models.JSONField(default=list)
    error = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class Fragment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="fragments")
    order = models.PositiveIntegerField()
    location = models.CharField(max_length=270)
    text = models.TextField()
    raw = models.JSONField(default=list)

    class Meta:
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["document", "order"], name="unique_fragment_order")]


class Item(models.Model):
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    key = models.CharField(max_length=64)
    english = models.TextField()
    chinese = models.TextField(blank=True)
    example = models.TextField(blank=True)
    grammar = models.TextField(blank=True)
    options = models.JSONField(default=list)
    answer = models.TextField(blank=True)
    explanation = models.TextField(blank=True)
    question_type = models.CharField(max_length=16, blank=True)
    tags = models.JSONField(default=list)
    provenance = models.CharField(max_length=12, default="source")
    demo = models.BooleanField(default=False)
    draft = models.BooleanField(default=False)
    favorite = models.BooleanField(default=False)
    paused = models.BooleanField(default=False)
    stage = models.SmallIntegerField(default=-1)
    due = models.DateField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    fragments = models.ManyToManyField(Fragment, through="ItemSource", related_name="items")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "kind", "key", "demo"], name="unique_item_sense")]
        indexes = [models.Index(fields=["user", "draft", "paused", "due"])]


class ItemSource(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    fragment = models.ForeignKey(Fragment, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "fragment"], name="unique_item_fragment")]


class GrammarLesson(models.Model):
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    item = models.OneToOneField(Item, on_delete=models.CASCADE, related_name="grammar_lesson")
    key = models.SlugField()
    content = models.JSONField()
    provider = models.CharField(max_length=12, choices=AIProvider.choices)
    model = models.CharField(max_length=120)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="one_grammar_lesson_per_user")]


class Candidate(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "待确认"
        ADDED = "added", "新增"
        MERGED = "merged", "合并"
        IGNORED = "ignored", "忽略"

    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="candidates")
    fragments = models.ManyToManyField(Fragment)
    data = models.JSONField()
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    suggested = models.BooleanField(default=False)
    explicit = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    item = models.ForeignKey(Item, on_delete=models.SET_NULL, null=True, blank=True)


class Suggestion(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="suggestions")
    fragment = models.ForeignKey(Fragment, on_delete=models.SET_NULL, null=True)
    quote = models.TextField()
    advice = models.JSONField()
    provider = models.CharField(max_length=12, choices=AIProvider.choices, blank=True)
    model = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=12, default="pending")
    previous = models.JSONField(default=dict)
    target = models.ForeignKey(Item, on_delete=models.SET_NULL, null=True, related_name="generated_from")
    created_at = models.DateTimeField(auto_now_add=True)


class Plan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    day = models.DateField()
    formal = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    backlog = models.PositiveIntegerField(default=0)
    limit = models.PositiveSmallIntegerField(default=15)
    style = models.CharField(max_length=12, default="memory")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "day"], condition=models.Q(formal=True), name="one_daily_plan")]


class PlanEntry(models.Model):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="entries")
    item = models.ForeignKey(Item, on_delete=models.SET_NULL, null=True)
    position = models.PositiveSmallIntegerField()
    is_new = models.BooleanField()
    snapshot = models.JSONField()
    revealed_at = models.DateTimeField(null=True)
    submitted = models.TextField(blank=True)
    correct = models.BooleanField(null=True)
    answered_at = models.DateTimeField(null=True)
    answered_day = models.DateField(null=True)
    already_done = models.BooleanField(default=False)

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["plan", "position"], name="unique_plan_position")]


class ReviewEvent(models.Model):
    entry = models.OneToOneField(PlanEntry, on_delete=models.CASCADE, related_name="event")
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.SET_NULL, null=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    day = models.DateField()
    formal = models.BooleanField()
    first = models.BooleanField()
    rating = models.CharField(max_length=8, choices=Rating.choices)
    previous_stage = models.SmallIntegerField()
    next_stage = models.SmallIntegerField()
    next_due = models.DateField(null=True)
    answer = models.TextField(blank=True)
    correct = models.BooleanField(null=True)

    class Meta:
        indexes = [models.Index(fields=["user", "day", "formal"])]
        constraints = [
            models.UniqueConstraint(fields=["user", "item", "day"], condition=models.Q(formal=True), name="one_formal_item_per_local_day")
        ]


class Delivery(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "排队"
        SENDING = "sending", "提交中"
        ACCEPTED = "accepted", "SMTP 已接受"
        FAILED = "failed", "明确失败"
        UNKNOWN = "unknown", "结果未知"
        SKIPPED = "skipped", "跳过"

    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    plan = models.ForeignKey(Plan, on_delete=models.SET_NULL, null=True)
    day = models.DateField()
    purpose = models.CharField(max_length=12, default="digest")
    recipient = models.EmailField(blank=True)
    mail_profile = models.CharField(max_length=5, default="local")
    message_id = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    retry_after = models.DateTimeField(null=True)
    error = models.CharField(max_length=250, blank=True)
    snapshot = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def route_status(self):
        if self.status == self.Status.ACCEPTED:
            return "SMTP 服务商已接受" if self.mail_profile == "live" else "本机收件箱已接受"
        return self.get_status_display()

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["user", "day"], condition=models.Q(purpose="digest"), name="one_formal_digest")]


class Heartbeat(models.Model):
    name = models.CharField(max_length=24, primary_key=True)
    seen_at = models.DateTimeField(default=timezone.now)
