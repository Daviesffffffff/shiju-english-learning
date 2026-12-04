import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import Item, Kind, Plan, PlanEntry, Preference, Rating, ReviewEvent

DEFAULT_INTERVALS = (1, 2, 4, 7, 15, 30)
SNAPSHOT_FIELDS = ("kind", "english", "chinese", "example", "grammar", "options", "answer", "explanation",
                   "question_type", "provenance", "demo")


def preference(user):
    return Preference.objects.get_or_create(user=user)[0]


def locked_preference(user):
    pref = preference(user)
    return Preference.objects.select_for_update().get(pk=pref.pk)


def local_now(pref, now=None):
    return (now or timezone.now()).astimezone(ZoneInfo(pref.timezone))


def scheduled_weekdays(pref):
    if pref.frequency == "workdays":
        return range(5)
    return pref.weekdays if pref.frequency == "custom" else range(7)


def next_send(pref, now=None):
    if not pref.enabled or not pref.recipient_verified:
        return None
    local = local_now(pref, now)
    for offset in range(8):
        day = local.date() + timedelta(days=offset)
        candidate = datetime.combine(day, pref.send_time, local.tzinfo)
        if day.weekday() in scheduled_weekdays(pref) and candidate > local:
            return candidate
    return None


def interval_for(pref, current, rating, day):
    intervals = pref.intervals or DEFAULT_INTERVALS
    changes = {Rating.FORGOT: -current, Rating.HARD: -1, Rating.GOOD: 1, Rating.EASY: 2}
    stage = min(len(intervals) - 1, max(0, current + changes[rating]))
    return stage, day + timedelta(days=intervals[stage])


def snapshot(item):
    data = {name: getattr(item, name) for name in SNAPSHOT_FIELDS}
    data["kind_label"] = item.get_kind_display()
    source = next(iter(item.fragments.all()), None)
    if source:
        data["source"] = {"name": source.document.name, "location": source.location, "text": source.text}
    return data


def select_items(pref, day):
    eligible = Item.objects.filter(user_id=pref.user_id, paused=False, draft=False)
    if pref.kinds:
        eligible = eligible.filter(kind__in=pref.kinds)
    if pref.sources:
        eligible = eligible.filter(fragments__document_id__in=pref.sources).distinct()
    recent = ReviewEvent.objects.filter(
        user_id=pref.user_id, formal=True, day__gte=day - timedelta(days=30), day__lte=day, rating=Rating.FORGOT
    ).values("item_id").annotate(total=Count("id"))
    forgetting = {row["item_id"]: row["total"] for row in recent}
    finished = ReviewEvent.objects.filter(user_id=pref.user_id, day=day, formal=True).values_list("item_id", flat=True)
    items = list(eligible.filter(Q(due__lte=day, stage__gte=0) | Q(stage=-1)).exclude(
        pk__in=finished.exclude(item_id=None)
    ).order_by("id").prefetch_related("fragments__document"))
    if pref.tags:
        required = set(pref.tags)
        items = [item for item in items if required.intersection(item.tags)]
    due = sorted((item for item in items if item.stage >= 0),
                 key=lambda item: (item.due, -forgetting.get(item.id, 0), item.id))
    new = [item for item in items if item.stage < 0]
    selection, groups, new_count = [], Counter(), 0
    for item in due + new:
        if len(selection) == pref.limit:
            break
        if groups[item.kind] >= pref.quotas.get(item.kind, pref.limit):
            continue
        if item.stage < 0:
            if new_count >= pref.new_limit:
                continue
            new_count += 1
        groups[item.kind] += 1
        selection.append(item)
    return selection, len(due) - sum(item.stage >= 0 for item in selection), len(due), len(new)


def existing_plan(user, day):
    return Plan.objects.filter(user=user, day=day, formal=True).first()


def available_entries(plan):
    if not plan:
        return PlanEntry.objects.none()
    return plan.entries.filter(item__isnull=False, item__paused=False, item__draft=False,
                               event__isnull=True, already_done=False)


def plan_progress(plan):
    if not plan:
        return 0, 0
    completed = plan.entries.filter(Q(event__isnull=False) | Q(already_done=True)).count()
    return completed, completed + available_entries(plan).count()


@transaction.atomic
def daily_plan(user, now=None):
    pref = locked_preference(user)
    day = local_now(pref, now).date()
    plan = existing_plan(user, day)
    if plan and plan.entries.exists():
        return plan
    items, backlog, _, _ = select_items(pref, day)
    if not items:
        return plan
    if not plan:
        plan = Plan.objects.create(user=user, day=day, backlog=backlog, limit=pref.limit, style=pref.style)
    else:
        plan.version += 1
        plan.backlog, plan.limit, plan.style = backlog, pref.limit, pref.style
        plan.save(update_fields=["version", "backlog", "limit", "style"])
    PlanEntry.objects.bulk_create([PlanEntry(plan=plan, item=item, position=i, is_new=item.stage < 0, snapshot=snapshot(item))
                                  for i, item in enumerate(items, 1)])
    return plan


@transaction.atomic
def free_plan(user, item=None):
    pref = locked_preference(user)
    day = local_now(pref).date()
    items = [item] if item else list(Item.objects.filter(user=user, paused=False, draft=False).order_by("due", "id")[:pref.limit])
    if not items:
        return None
    plan = Plan.objects.create(user=user, day=day, formal=False)
    PlanEntry.objects.bulk_create([
        PlanEntry(plan=plan, item=record, position=i, is_new=record.stage < 0, snapshot=snapshot(record))
        for i, record in enumerate(items, 1)
    ])
    return plan


def normalize_answer(text):
    return re.sub(r"[。.!?！？]+$", "", " ".join(unicodedata.normalize("NFKC", text).casefold().strip().split()))


def grade(data, answer):
    if data["question_type"] == "translation":
        return None
    alternatives = {normalize_answer(value) for value in re.split(r"[/／;；\n]+", data["answer"])}
    if data["question_type"] == "choice":
        answers = alternatives.copy()
        for index, option in enumerate(data["options"]):
            label = chr(97 + index)
            match = re.match(r"^([A-Za-z])[.、)）]\s*(.*)$", option)
            text = normalize_answer(match[2] if match else option)
            label = match[1].casefold() if match else label
            if text in alternatives or label in alternatives or normalize_answer(option) in alternatives:
                answers.add(label)
        return normalize_answer(answer) in answers
    return normalize_answer(answer) in alternatives


@transaction.atomic
def act(user, plan_id, entry_id, action, payload="", now=None):
    pref = locked_preference(user)
    entry = PlanEntry.objects.select_for_update().select_related("plan").filter(
        pk=entry_id, plan_id=plan_id, plan__user=user
    ).first()
    if not entry:
        raise ValueError("这个学习条目已不可用。")
    if entry.already_done or ReviewEvent.objects.filter(entry=entry).exists():
        return "done"
    item = Item.objects.select_for_update().filter(pk=entry.item_id, user=user, paused=False, draft=False).first()
    if not item:
        raise ValueError("这个学习条目已暂停或移除。")
    now = now or timezone.now()
    day = local_now(pref, now).date()
    formal = entry.plan.formal
    duplicate = formal and ReviewEvent.objects.filter(user=user, item=item, day=day, formal=True).exists()
    data = entry.snapshot
    if duplicate:
        entry.already_done = True
        entry.save(update_fields=["already_done"])
        return "done"
    if action == "reveal" and data["kind"] != Kind.QUESTION:
        if not entry.revealed_at:
            entry.revealed_at = now
            entry.save(update_fields=["revealed_at"])
        return "revealed"
    if action == "answer" and data["kind"] == Kind.QUESTION:
        if entry.answered_at:
            return "revealed"
        if not payload.strip():
            raise ValueError("请先作答。")
        if data["question_type"] == "choice" and payload not in [chr(65 + i) for i in range(len(data["options"]))]:
            raise ValueError("请先选择一个选项。")
        entry.submitted = payload.strip()[:16000]
        entry.correct = grade(data, entry.submitted)
        entry.answered_at = entry.revealed_at = now
        entry.answered_day = day
        entry.save(update_fields=["submitted", "correct", "answered_at", "answered_day", "revealed_at"])
        if entry.correct is not False:
            return "revealed"
        payload = Rating.FORGOT
    elif action == "rate" and payload in Rating.values:
        if not entry.revealed_at:
            raise ValueError("请先揭晓答案或提交作答。")
        if entry.correct is True and payload == Rating.FORGOT:
            raise ValueError("答对后请选择吃力、记住或轻松。")
    else:
        raise ValueError("请选择可用的学习操作。")
    before = item.stage
    after, due = interval_for(pref, before, payload, day) if formal else (before, item.due)
    ReviewEvent.objects.create(entry=entry, user=user, item=item, occurred_at=now, day=day, formal=formal,
                               first=before < 0, rating=payload, previous_stage=before, next_stage=after,
                               next_due=due, answer=entry.submitted, correct=entry.correct)
    if formal:
        item.stage, item.due = after, due
        item.save(update_fields=["stage", "due"])
    return "done"
