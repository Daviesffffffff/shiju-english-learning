from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django import forms

from .imports import item_values
from .models import Document, Kind
from .parsing import KINDS


class ContentForm(forms.Form):
    kind = forms.ChoiceField(label="类别", choices=Kind.choices)
    english = forms.CharField(label="英文、知识标题或题干", max_length=16000, widget=forms.Textarea(attrs={"rows": 2}))
    chinese = forms.CharField(label="中文义项、译文或规则", required=False, max_length=16000,
                              widget=forms.Textarea(attrs={"rows": 3}))
    example = forms.CharField(label="例句", required=False, max_length=16000, widget=forms.Textarea(attrs={"rows": 2}))
    grammar = forms.CharField(label="词性或音标", required=False, max_length=250)
    tags = forms.CharField(label="标签（用逗号分隔）", required=False, max_length=1000)
    question_type = forms.ChoiceField(label="题型", required=False, choices=[
        ("", "自动识别"), ("blank", "填空"), ("choice", "选择"), ("translation", "翻译")])
    options = forms.CharField(label="选项（每行一个）", required=False, max_length=8000, widget=forms.Textarea(attrs={"rows": 3}))
    answer = forms.CharField(label="答案（多种填空答案用分号分隔）", required=False, max_length=4000)
    explanation = forms.CharField(label="解析", required=False, max_length=8000, widget=forms.Textarea(attrs={"rows": 2}))

    @classmethod
    def values(cls, data):
        return dict(data) | {"options": "\n".join(data.get("options", [])), "tags": ", ".join(data.get("tags", []))}

    def content(self):
        return item_values(self.cleaned_data)


WEEKDAYS = [(str(i), title) for i, title in enumerate(("周一", "周二", "周三", "周四", "周五", "周六", "周日"))]


class PreferenceForm(forms.Form):
    email = forms.EmailField(label="收件邮箱", required=False)
    enabled = forms.BooleanField(label="启用每日摘要", required=False)
    timezone = forms.CharField(label="时区", max_length=64)
    send_time = forms.TimeField(label="当地发送时间", widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    frequency = forms.ChoiceField(label="推送频率", choices=[
        ("daily", "每天"), ("workdays", "仅工作日"), ("custom", "自选星期")])
    weekdays = forms.MultipleChoiceField(label="自选星期", required=False, choices=WEEKDAYS, widget=forms.CheckboxSelectMultiple)
    limit = forms.IntegerField(label="每日总量", min_value=1, max_value=100)
    new_limit = forms.IntegerField(label="每天最多新学", min_value=0, max_value=100)
    kinds = forms.MultipleChoiceField(label="内容类别（空选表示不限）", choices=Kind.choices, required=False,
                                     widget=forms.CheckboxSelectMultiple)
    sources = forms.MultipleChoiceField(label="来源（空选表示不限）", required=False, widget=forms.CheckboxSelectMultiple)
    tags = forms.CharField(label="标签（用逗号分隔，匹配任一标签）", required=False, max_length=800)
    style = forms.ChoiceField(label="邮件样式", choices=[("memory", "背诵模式"), ("prompt", "只看题面")])
    intervals = forms.CharField(label="间隔阶梯（天）", max_length=120)
    auto_import = forms.BooleanField(label="自动收录有原文证据的明确条目", required=False)
    ai_enabled = forms.BooleanField(label="允许我主动提交片段给服务端配置的 AI", required=False)
    ai_provider = forms.ChoiceField(label="AI 建议使用的提供商", required=False)

    def __init__(self, *args, pref, **kwargs):
        initial = {key: getattr(pref, key) for key in self.base_fields}
        initial.update(intervals=", ".join(map(str, pref.intervals or (1, 2, 4, 7, 15, 30))),
                       tags=", ".join(pref.tags), weekdays=list(map(str, pref.weekdays)), sources=list(map(str, pref.sources)))
        super().__init__(*args, initial=initial, **kwargs)
        from .ai import provider_cards
        self.fields["ai_provider"].choices = [("", "自动选用已配置的接口")] + [
            (card["key"], card["label"]) for card in provider_cards(pref.ai_provider)
        ]
        self.fields["sources"].choices = [(str(doc.pk), ("示例 · " if doc.demo else "") + doc.name)
                                          for doc in Document.objects.filter(user_id=pref.user_id).order_by("-id")]
        for key, title in Kind.choices:
            self.fields[f"quota_{key}"] = forms.IntegerField(label=title, required=False, min_value=0, max_value=100,
                                                            initial=pref.quotas.get(key),
                                                            widget=forms.NumberInput(attrs={"placeholder": "不限"}))

    def clean_timezone(self):
        value = self.cleaned_data["timezone"]
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise forms.ValidationError("请填写有效时区，例如 Asia/Shanghai。") from exc
        return value

    def clean_intervals(self):
        try:
            values = [int(value.strip()) for value in self.cleaned_data["intervals"].replace("，", ",").split(",")]
        except ValueError as exc:
            raise forms.ValidationError("用逗号分隔正整数天数。") from exc
        if not values or len(values) > 20 or values[0] < 1 or values[-1] > 3650 or any(a >= b for a, b in zip(values, values[1:])):
            raise forms.ValidationError("填写 1 至 20 个严格递增的正整数，最大 3650 天。")
        return values

    def clean(self):
        data = super().clean()
        if data.get("frequency") == "custom" and not data.get("weekdays"):
            self.add_error("weekdays", "请至少选择一天。")
        if data.get("new_limit", 0) > data.get("limit", 100):
            self.add_error("new_limit", "新学上限须小于或等于每日总量。")
        if data.get("enabled") and not data.get("email"):
            self.add_error("email", "启用推送前请填写收件邮箱。")
        return data

    def changes(self):
        fields = self.cleaned_data
        return {key: fields[key] for key in self.base_fields} | {
            "weekdays": [int(v) for v in fields["weekdays"]],
            "sources": [int(v) for v in fields["sources"]],
            "tags": list(dict.fromkeys(value.strip() for value in fields["tags"].replace("，", ",").split(",") if value.strip())),
            "quotas": {key: fields[f"quota_{key}"] for key in Kind.values if fields[f"quota_{key}"] is not None},
        }

    @property
    def preference_fields(self):
        return [self[name] for name in self.base_fields]

    @property
    def quota_fields(self):
        return [self[f"quota_{kind}"] for kind in Kind.values]
