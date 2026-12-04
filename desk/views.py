import csv
import re
import uuid
from collections import Counter
from copy import copy
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_http_methods, require_POST

from . import ai
from .forms import ContentForm, PreferenceForm
from .imports import AmbiguousMeaning, accept_candidate, create_import, import_counts, item_key, trigger_parse
from .learning import (act, available_entries, daily_plan, existing_plan, free_plan, interval_for, local_now,
                       locked_preference, next_send, plan_progress, preference, select_items)
from .mail import (cancel_queued, create_aux, email_context, manual_retry, plan_cards, probe_smtp,
                   smtp_configuration_issue, verification_valid)
from .models import Candidate, Delivery, Document, Fragment, Heartbeat, ImportJob, Item, Kind, Plan, PlanEntry, Rating, ReviewEvent
from .parsing import ENCODINGS, FIELDS, ParseError
from .tasks import trigger_delivery


@login_required
def today(request):
    pref = preference(request.user)
    today_ = local_now(pref).date()
    plan = existing_plan(request.user, today_)
    items, backlog, due, new = select_items(pref, today_)
    done, limit = plan_progress(plan)
    if plan:
        entries = list(available_entries(plan).select_related("item")[:8])
        upcoming = [(entry.item, entry.is_new) for entry in entries]
        backlog = plan.backlog
    else:
        upcoming = [(item, item.stage < 0) for item in items[:8]]
        limit = len(items)
    completed = ReviewEvent.objects.filter(user=request.user, formal=True, day=today_, item__isnull=False).count()
    prior = Plan.objects.filter(user=request.user, formal=True, day__lt=today_, entries__item__isnull=False,
                               entries__item__paused=False, entries__item__draft=False, entries__event__isnull=True,
                               entries__already_done=False).distinct().order_by("-day")[:3]
    return render(request, "desk/today.html", {
        "section": "today", "day": today_, "plan": plan, "done": done, "limit": limit, "completed": completed,
        "percent": round(100 * done / limit) if limit else 0, "upcoming": upcoming, "backlog": backlog,
        "due": due, "new": new, "pref": pref, "next_send": next_send(pref), "previous": prior,
        "fresh": not Document.objects.filter(user=request.user).exists() and not Item.objects.filter(user=request.user).exists(),
        "recent": ImportJob.objects.filter(document__user=request.user).select_related("document").order_by("-id")[:4],
    })


@login_required
@require_POST
def begin(request):
    chosen = daily_plan(request.user)
    if not chosen:
        messages.info(request, "当前范围没有可安排的条目。可以导入笔记，或调整推送偏好。")
        return redirect("today")
    return redirect("plan", plan_id=chosen.pk)


@login_required
@require_POST
def start_free(request, item_id=None):
    item = get_object_or_404(Item, pk=item_id, user=request.user, draft=False, paused=False) if item_id else None
    chosen = free_plan(request.user, item)
    if not chosen:
        messages.info(request, "资料库没有可练习的条目。")
        return redirect("library")
    return redirect("plan", plan_id=chosen.pk)


def owned_plan(request, plan_id):
    return get_object_or_404(Plan, pk=plan_id, user=request.user)


@login_required
@require_http_methods(["GET", "POST"])
def plan(request, plan_id):
    chosen = owned_plan(request, plan_id)
    if request.method == "POST":
        try:
            result = act(request.user, plan_id, request.POST.get("entry", ""), request.POST.get("action", ""),
                         request.POST.get("rating") or request.POST.get("answer", ""))
            if result == "done" and request.POST.get("action") == "answer":
                recorded = ReviewEvent.objects.filter(entry_id=request.POST.get("entry"), user=request.user, correct=False).first()
                if recorded:
                    return redirect(f'{reverse("plan", kwargs={"plan_id": plan_id})}?result={recorded.entry_id}')
        except (TypeError, ValueError) as exc:
            messages.error(request, str(exc) if isinstance(exc, ValueError) and not str(exc).startswith("Field ") else "请选择有效的学习条目。")
        return redirect("plan", plan_id=plan_id)
    pref = preference(request.user)
    entry = available_entries(chosen).select_related("item").first()
    result_id = request.GET.get("result", "")
    result = chosen.entries.filter(pk=result_id, event__correct=False).select_related("event").first() if result_id.isdecimal() else None
    done, total = plan_progress(chosen)
    actions, options = [], []
    if entry:
        for rating, label in Rating.choices:
            if entry.correct is True and rating == Rating.FORGOT:
                continue
            due = interval_for(pref, entry.item.stage, rating, local_now(pref).date())[1] if chosen.formal else None
            actions.append({"value": rating, "label": label, "due": due})
        if entry.snapshot["question_type"] == "choice":
            options = [(chr(65 + i), option, bool(re.match(r"^[A-Z][.、)）]", option)))
                       for i, option in enumerate(entry.snapshot["options"])]
    return render(request, "desk/review.html", {"section": "today", "plan": chosen, "entry": entry, "done": done,
                  "total": total, "percent": round(100 * done / total) if total else 0, "actions": actions,
                  "options": options, "result": result})


@login_required
def listen(request, plan_id):
    chosen = owned_plan(request, plan_id)
    cards = [entry.snapshot for entry in chosen.entries.filter(item__isnull=False)]
    return render(request, "desk/listen.html", {"section": "today", "plan": chosen, "cards": cards})


@login_required
@require_http_methods(["GET", "POST"])
def imports(request):
    pref = preference(request.user)
    if request.method == "POST":
        upload = request.FILES.get("file")
        if not upload:
            messages.error(request, "请选择一个文件。")
            return redirect("imports")
        try:
            job, created = create_import(request.user, upload, request.POST.get("discovery") == "1",
                                         request.POST.get("auto_import") == "1")
        except ParseError as exc:
            messages.error(request, str(exc))
        else:
            if created:
                trigger_parse(job.pk)
            else:
                messages.info(request, "已导入过同一份文件，正在显示上次结果。")
            return redirect("import_job", job_id=job.pk)
    jobs = ImportJob.objects.filter(document__user=request.user).select_related("document").order_by("-id")
    return render(request, "desk/imports.html", {"section": "imports", "jobs": Paginator(jobs, 20).get_page(request.GET.get("page")),
                                                "auto_import": pref.auto_import, "upload_mb": settings.UPLOAD_MB})


@login_required
@require_POST
def demo(request):
    sample = settings.BASE_DIR / "examples" / "day-one.md"
    job, created = create_import(request.user, ContentFile(sample.read_bytes(), name="AI 数学英语 · 第一天.md"), demo=True)
    if created:
        trigger_parse(job.pk)
    return redirect("import_job", job_id=job.pk)


@login_required
@require_POST
def remove_demo(request):
    with transaction.atomic():
        pref = locked_preference(request.user)
        docs = list(Document.objects.filter(user=request.user, demo=True))
        demo_entries = PlanEntry.objects.filter(plan__user=request.user, item__demo=True)
        affected_plans = list(demo_entries.values_list("plan_id", flat=True).distinct())
        demo_entries.delete()
        Delivery.objects.filter(user=request.user, plan_id__in=affected_plans).exclude(
            status=Delivery.Status.SENDING
        ).filter(Q(status__in=[Delivery.Status.QUEUED, Delivery.Status.FAILED, Delivery.Status.UNKNOWN])).update(
            snapshot={}, status=Delivery.Status.SKIPPED, retry_after=None, error="邮件快照所含示例资料已移除。")
        Item.objects.filter(user=request.user, demo=True).delete()
        Document.objects.filter(pk__in=[doc.id for doc in docs]).delete()
        for doc in docs:
            transaction.on_commit(lambda file=doc.file: file.delete(save=False))
        if pref.sources:
            pref.sources = [id_ for id_ in pref.sources if id_ not in {doc.pk for doc in docs}]
            pref.save(update_fields=["sources"])
    messages.success(request, "示例资料已移除。")
    return redirect("imports")


def owned_job(request, job_id):
    return get_object_or_404(ImportJob.objects.select_related("document"), pk=job_id, document__user=request.user)


@login_required
def import_status(request, job_id):
    job = owned_job(request, job_id)
    return JsonResponse({"key": job.status, "label": job.get_status_display()})


def candidate_scope(candidates, query):
    category = query.get("category", "")
    if category in Kind.values:
        candidates = candidates.filter(data__kind=category)
    source = query.get("source", "")
    if re.fullmatch(r"[0-9]{1,18}", source):
        candidates = candidates.filter(fragments__id=source)
    return candidates


@login_required
@require_http_methods(["GET", "POST"])
def import_job(request, job_id):
    job = owned_job(request, job_id)
    if request.method == "POST":
        return process_import_action(request, job)
    counts = import_counts(job)
    category = request.GET.get("category", "")
    selected = request.GET.get("status", Candidate.Status.PENDING if counts["pending"] else "")
    candidates = candidate_scope(job.candidates.all(), request.GET)
    if selected in Candidate.Status.values:
        candidates = candidates.filter(status=selected)
    pending = candidates.filter(status=Candidate.Status.PENDING)
    pending_count = pending.count()
    common_count = pending.filter(data__common=True).count() if pending_count else 0
    candidates = candidates.prefetch_related("fragments").select_related("item").order_by("id")
    page_obj = Paginator(candidates, 30).get_page(request.GET.get("page"))
    fragment_page = Paginator(job.document.fragments.all(), 40).get_page(request.GET.get("fragment_page"))
    waiting = job.status in {ImportJob.Status.QUEUED, ImportJob.Status.PARSING}
    explicit_candidates, groups = [], {}
    for candidate in page_obj:
        candidate.label = dict(Kind.choices).get(candidate.data["kind"], "待确认")
        if candidate.suggested:
            first = next(iter(candidate.fragments.all()), None)
            sentence = candidate.data.get("example") or (first.text if first else "")
            group = groups.setdefault((first.location if first else "", sentence), {"suggested": [], "common": []})
            group["common" if candidate.data.get("common") else "suggested"].append(candidate)
        else:
            explicit_candidates.append(candidate)
    return render(request, "desk/import_job.html", {
        "section": "imports", "job": job, "page_obj": page_obj, "fragment_page": fragment_page,
        "waiting": waiting, "fields": [(key, labels[0]) for key, labels in FIELDS.items()],
        "encodings": ENCODINGS, "kinds": Kind.choices, "category": category, "selected_status": selected,
        "counts": [(key, label, counts[key]) for key, label in Candidate.Status.choices],
        "pending_count": pending_count, "common_count": common_count,
        "selection_key": f"{job.pk}:{job.updated_at.isoformat()}:{category}:{selected}:{request.GET.get('source', '')}",
        "explicit_candidates": explicit_candidates, "groups": groups.items(),
    })


def process_import_action(request, job):
    action = request.POST.get("action", "")
    next_action = False
    with transaction.atomic():
        locked_preference(request.user)
        job = ImportJob.objects.select_for_update().get(pk=job.pk)
        waiting = job.status in {ImportJob.Status.PARSING, ImportJob.Status.QUEUED}
        if waiting:
            messages.info(request, "文件正在解析，完成后可继续处理。")
            return redirect("import_job", job_id=job.pk)
        if action in {"retry", "mapping", "discover"}:
            if action == "mapping":
                index = request.POST.get("table", "")
                if not index.isdecimal() or int(index) >= len(job.tables):
                    return redirect("import_job", job_id=job.pk)
                table = job.tables[int(index)]
                columns = {}
                for key in FIELDS:
                    position = request.POST.get(key, "")
                    if position.isdecimal() and int(position) < len(table["cells"]):
                        columns[key] = int(position)
                if not {"english", "prompt"} & columns.keys():
                    messages.error(request, "请至少选择英文或题干列。")
                    return redirect("import_job", job_id=job.pk)
                raw_header = request.POST.get("header", "")
                header = int(raw_header) if re.fullmatch(r"\d{1,5}", raw_header) else table["header"]
                job.mapping[table["name"]] = {"columns": columns, "header": header}
            if action == "discover":
                job.discovery = True
            if action == "retry":
                job.encoding = request.POST.get("encoding", "")
            job.status, job.error = ImportJob.Status.QUEUED, ""
            job.save(update_fields=["mapping", "encoding", "discovery", "status", "error", "updated_at"])
            next_action = True
        elif action in {"accept", "ignore", "merge"}:
            return review_candidates(request, job, action)
    if next_action:
        trigger_parse(job.pk)
    return redirect("import_job", job_id=job.pk)


def review_candidates(request, job, action):
    selected = job.candidates.filter(status=Candidate.Status.PENDING).order_by("id")
    if request.POST.get("scope") == "filtered":
        if action != "accept":
            messages.info(request, "请勾选具体条目，再使用忽略或合并。")
            return redirect(request.get_full_path())
        if request.GET.get("status", "pending") not in {"", Candidate.Status.PENDING}:
            selected = selected.none()
        else:
            removed = {int(value) for value in request.POST.get("excluded_candidates", "").split(",")
                       if re.fullmatch(r"[0-9]{1,18}", value)}
            selected = candidate_scope(selected, request.GET).exclude(pk__in=removed)
    else:
        identifiers = {int(value) for value in request.POST.getlist("candidate") if re.fullmatch(r"[0-9]{1,18}", value)}
        selected = selected.filter(pk__in=identifiers)
    if action == "accept":
        results = Counter()
        ids, meanings = [], {}
        for candidate_id, kind, english, chinese in selected.values_list(
            "pk", "data__kind", "data__english", "data__chinese"
        ):
            ids.append(candidate_id)
            if chinese and kind in {Kind.WORD, Kind.PHRASE, Kind.SENTENCE}:
                meaning_key = item_key({"kind": kind, "english": english, "chinese": chinese})
                meanings.setdefault((kind, english), set()).add(meaning_key)
        conflicts = {expression for expression, known in meanings.items() if len(known) > 1}
        candidates = job.candidates.select_related("job__document").prefetch_related("fragments").order_by("id")
        for offset in range(0, len(ids), 200):
            for candidate in candidates.filter(pk__in=ids[offset:offset + 200]):
                expression = (candidate.data["kind"], candidate.data["english"])
                try:
                    item = accept_candidate(candidate, conflicting_meanings=expression in conflicts)
                except AmbiguousMeaning:
                    results["ambiguous"] += 1
                except ValueError:
                    results["incomplete"] += 1
                else:
                    results[candidate.status] += 1
                    results["draft"] += int(item.draft)
        added, merged = results["added"], results["merged"]
        if added or merged:
            outcome = f"已处理 {added + merged} 项。新增 {added} 项，合并重复 {merged} 项。"
            if results["draft"]:
                outcome += f"其中 {results['draft']} 项为题目草稿。"
            messages.success(request, outcome)
        if results["ambiguous"]:
            messages.warning(request, f"{results['ambiguous']} 项有多个可能义项，保留待确认。请补充中文释义。")
        if results["incomplete"]:
            messages.warning(request, f"{results['incomplete']} 项资料待补全。")
        if not results:
            messages.info(request, "请勾选待确认条目，或全选当前筛选结果。")
    elif action == "ignore":
        count = selected.update(status=Candidate.Status.IGNORED)
        if count:
            messages.success(request, f"已忽略 {count} 项。")
        else:
            messages.info(request, "请勾选待确认条目。")
    else:
        chosen = list(selected)
        if len(chosen) >= 2:
            first = chosen[0]
            first.data["english"] = " ".join(c.data["english"] for c in chosen)[:16000]
            first.data["chinese"] = "；".join(c.data.get("chinese", "") for c in chosen if c.data.get("chinese"))[:16000]
            first.data["provenance"] = "user"
            first.save(update_fields=["data"])
            first.fragments.add(*Fragment.objects.filter(candidate__in=chosen).distinct())
            selected.exclude(pk=first.pk).update(status=Candidate.Status.IGNORED)
            return redirect("candidate_edit", job_id=job.pk, candidate_id=first.pk)
        messages.info(request, "请至少勾选两项来合并。")
    if not job.candidates.filter(status=Candidate.Status.PENDING).exists() and job.candidates.exists():
        job.status = ImportJob.Status.DONE
        job.save(update_fields=["status", "updated_at"])
    return redirect(request.get_full_path())


@login_required
@require_http_methods(["GET", "POST"])
def candidate_edit(request, job_id, candidate_id=None, fragment_id=None):
    job = owned_job(request, job_id)
    candidate = get_object_or_404(job.candidates, pk=candidate_id, status=Candidate.Status.PENDING) if candidate_id else None
    fragments = list(candidate.fragments.all()) if candidate else [
        get_object_or_404(job.document.fragments, pk=fragment_id)]
    initial = ContentForm.values(candidate.data) if candidate else {"kind": Kind.SENTENCE, "english": fragments[0].text}
    form = ContentForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            locked_preference(request.user)
            job = ImportJob.objects.select_for_update().get(pk=job.pk)
            if job.status in {ImportJob.Status.QUEUED, ImportJob.Status.PARSING}:
                messages.info(request, "文件正在重新解析，稍后再编辑候选项。")
                return redirect("import_job", job_id=job.pk)
            if candidate and not job.candidates.filter(pk=candidate.pk, status=Candidate.Status.PENDING).exists():
                messages.info(request, "该候选项已经处理。")
                return redirect("import_job", job_id=job.pk)
            data = form.content() | {"provenance": "user"}
            if request.POST.get("action") == "split":
                other = request.POST.get("split_english", "").strip()
                if not other:
                    form.add_error(None, "请输入拆分后的第二个英文内容。")
                else:
                    extra = Candidate.objects.create(job=job, data=data | {"english": other[:16000], "chinese": ""})
                    extra.fragments.add(*fragments)
            if not form.errors:
                if not candidate:
                    candidate = Candidate.objects.create(job=job, data=data)
                    candidate.fragments.add(*fragments)
                else:
                    candidate.data = data
                    candidate.save(update_fields=["data"])
                if request.POST.get("action") == "accept":
                    try:
                        accept_candidate(candidate)
                    except AmbiguousMeaning as exc:
                        messages.warning(request, str(exc))
                pending = job.candidates.filter(status=Candidate.Status.PENDING).exists()
                ImportJob.objects.filter(pk=job.pk).update(status=ImportJob.Status.REVIEW if pending else ImportJob.Status.DONE,
                                                          updated_at=timezone.now())
                return redirect("import_job", job_id=job.pk)
    return render(request, "desk/edit.html", {"section": "imports", "title": "编辑候选项", "form": form,
                  "candidate_mode": True, "sources": fragments, "return_url": reverse("import_job", args=[job.pk])})


@login_required
def download(request, doc_id):
    doc = get_object_or_404(Document, pk=doc_id, user=request.user)
    try:
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.name, content_type="application/octet-stream")
    except FileNotFoundError as exc:
        raise Http404("原文文件未找到。") from exc


def filtered_library(request):
    queryset = Item.objects.filter(user=request.user).prefetch_related("fragments__document").order_by("-id")
    query = request.GET.get("q", "").strip()[:200]
    kind, source, tag, state = (request.GET.get(key, "") for key in ("kind", "source", "tag", "state"))
    if query:
        queryset = queryset.filter(Q(english__icontains=query) | Q(chinese__icontains=query) | Q(example__icontains=query))
    if kind in Kind.values:
        queryset = queryset.filter(kind=kind)
    if source.isdecimal() and len(source) < 19:
        queryset = queryset.filter(fragments__document_id=source).distinct()
    if state == "due":
        queryset = queryset.filter(paused=False, draft=False, due__lte=local_now(preference(request.user)).date())
    elif state == "new":
        queryset = queryset.filter(draft=False, stage=-1, paused=False)
    elif state in {"paused", "draft", "favorite"}:
        queryset = queryset.filter(**{state: True})
    if tag:
        return [item for item in queryset if tag in item.tags]
    return queryset


@login_required
def library(request):
    records = filtered_library(request)
    all_tags = sorted({tag for tags in Item.objects.filter(user=request.user).values_list("tags", flat=True) for tag in tags})
    return render(request, "desk/library.html", {"section": "library", "page_obj": Paginator(records, 25).get_page(request.GET.get("page")),
                  "kinds": Kind.choices, "documents": Document.objects.filter(user=request.user).order_by("-id"), "tags": all_tags,
                  "states": [("due", "已到期"), ("new", "新条目"), ("draft", "题目草稿"), ("paused", "已暂停"), ("favorite", "已收藏")]})


@login_required
def export(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="english-study.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["类型", "英文", "中文", "例句", "词性", "题型", "选项", "答案", "解析", "标签", "下次日期", "来源"])
    for item in filtered_library(request):
        values = [item.get_kind_display(), item.english, item.chinese, item.example, item.grammar, item.question_type,
                  "\n".join(item.options), item.answer, item.explanation, ", ".join(item.tags), str(item.due or ""),
                  "；".join(f"{f.document.name} · {f.location}" for f in item.fragments.all())]
        writer.writerow([("'" + value) if value.lstrip().startswith(("=", "+", "-", "@")) else value for value in values])
    return response


def library_return(request):
    query = request.GET.get("back", "")[:1300]
    return reverse("library") + ("?" + query if query and "\n" not in query and "\r" not in query else "")


@login_required
@require_http_methods(["GET", "POST"])
def item_detail(request, item_id):
    item = get_object_or_404(Item.objects.select_related("grammar_lesson").prefetch_related("fragments__document"),
                             pk=item_id, user=request.user)
    pref = preference(request.user)
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in {"favorite", "paused"}:
            with transaction.atomic():
                locked_preference(request.user)
                item.refresh_from_db()
                setattr(item, action, not getattr(item, action))
                item.save(update_fields=[action])
        elif action == "generate":
            try:
                if not pref.ai_enabled:
                    raise ai.AIError("请在推送偏好中阅读说明并启用 AI。")
                ai.generate(item, request.POST.get("use_mistakes") == "1", provider=pref.ai_provider)
                messages.success(request, "已生成待审核的 AI 建议。")
            except ai.AIError as exc:
                messages.error(request, str(exc))
        elif action in {"adopt", "dismiss", "revert"}:
            suggestion = get_object_or_404(item.suggestions, pk=request.POST.get("suggestion"))
            try:
                overrides = {field: request.POST[field][:2000] for field in ("chinese", "example")
                             if field in request.POST and request.POST[field] != suggestion.advice.get(field)}
                ai.decide(suggestion, action, request.POST.getlist("field"), overrides)
                messages.success(request, "建议处理结果已保存。")
            except ai.AIError as exc:
                messages.error(request, str(exc))
        return redirect(request.get_full_path())
    events = item.reviewevent_set.filter(formal=True).order_by("-occurred_at")[:20]
    model_provider = ai.active_provider(pref.ai_provider)
    grammar_lesson = getattr(item, "grammar_lesson", None)
    grammar_key = grammar_lesson.key if grammar_lesson and grammar_lesson.user_id == item.user_id else None
    return render(request, "desk/item.html", {"section": "library", "item": item, "sources": item.fragments.all(),
                  "back": library_return(request), "events": events, "pref": pref,
                  "grammar_key": grammar_key,
                  "ai_name": model_provider.label, "ai_ready": model_provider.ready,
                  "suggestions": item.suggestions.select_related("fragment", "target").order_by("-id")})


@login_required
@require_http_methods(["GET", "POST"])
def item_edit(request, item_id):
    item = get_object_or_404(Item, pk=item_id, user=request.user)
    fields = {field: getattr(item, field) for field in ContentForm.base_fields}
    form = ContentForm(request.POST if request.method == "POST" else None, initial=ContentForm.values(fields))
    if request.method == "POST" and form.is_valid():
        data = form.content()
        key = item_key(data)
        with transaction.atomic():
            locked_preference(request.user)
            if Item.objects.filter(user=request.user, key=key, kind=data["kind"], demo=item.demo).exclude(pk=item.pk).exists():
                form.add_error(None, "资料库已包含相同英文和义项。请保留已有条目。")
            else:
                Item.objects.filter(pk=item.pk).update(**data, key=key, provenance="user")
                suffix = "?" + urlencode({"back": request.GET["back"]}) if request.GET.get("back") else ""
                return redirect(reverse("item", args=[item.pk]) + suffix)
    return render(request, "desk/edit.html", {"section": "library", "title": "编辑资料", "form": form,
                  "sources": item.fragments.all(), "return_url": reverse("item", args=[item.pk])})


@login_required
@require_http_methods(["GET", "POST"])
def preferences(request):
    pref = preference(request.user)
    mode = request.POST.get("action", "")
    form = PreferenceForm(request.POST if mode in {"save", "preview"} else None, pref=pref)
    simulated = pref
    if request.method == "POST" and mode in {"save", "preview"} and form.is_valid():
        changes = form.changes()
        if mode == "save":
            with transaction.atomic():
                pref = locked_preference(request.user)
                old_email = pref.email
                for key, value in changes.items():
                    setattr(pref, key, value)
                if pref.email != old_email:
                    pref.verified_at = None
                    pref.verified_mail_profile = settings.MAIL_PROFILE
                    pref.verification_nonce = uuid.uuid4()
                    cancel_queued(request.user, "收件地址已更改。")
                if not pref.enabled:
                    cancel_queued(request.user, "用户暂停了订阅。")
                pref.save()
            messages.success(request, "学习和推送偏好已保存。")
            return redirect("preferences")
        simulated = copy(pref)
        for key, value in changes.items():
            setattr(simulated, key, value)
    elif request.method == "POST" and mode in {"verify_mail", "test_mail", "ai_test", "smtp_test"}:
        try:
            if mode == "ai_test":
                adapter = ai.ChatAdapter(request.POST.get("provider") or pref.ai_provider)
                adapter.test()
                messages.success(request, f"{adapter.provider.label} 模型连接和 JSON 返回已验证。")
            elif mode == "smtp_test":
                probe_smtp()
                detail = ("真实 SMTP 的 TLS 连接和账号认证通过。可继续发送验证邮件。"
                          if settings.MAIL_PROFILE == "live" else "本机测试收件箱连接通过。")
                messages.success(request, detail)
            else:
                with transaction.atomic():
                    pref = locked_preference(request.user)
                    purpose = "verify" if mode == "verify_mail" else "test"
                    recent = Delivery.objects.filter(user=request.user, purpose=purpose, mail_profile=settings.MAIL_PROFILE,
                                                     updated_at__gt=timezone.now() - timedelta(seconds=15)).exists()
                    if recent:
                        raise ValueError("刚提交过同类邮件，请稍后查看投递状态。")
                    upcoming = next_send(pref)
                    day = upcoming.date() if upcoming else local_now(pref).date()
                    delivery = create_aux(pref, purpose, existing_plan(request.user, day), preview_day=day)
                trigger_delivery(delivery.pk)
                delivery.refresh_from_db(fields=["status", "error"])
                if delivery.status == Delivery.Status.ACCEPTED:
                    messages.success(request, f"{delivery.route_status}。请在收件箱查找此邮件。")
                elif delivery.error:
                    messages.error(request, delivery.error)
                else:
                    messages.success(request, "邮件已排队，投递结果见下方记录。")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("preferences")
    scheduled = next_send(pref)
    local_day = local_now(simulated).date()
    simulated_next = next_send(simulated)
    preview_day = simulated_next.date() if simulated_next else local_day
    preview_plan = None if mode == "preview" and form.is_valid() else existing_plan(request.user, preview_day)
    cards = plan_cards(simulated, preview_day, preview_plan)
    preview = email_context(cards, preview_plan, preview_plan.style if preview_plan else simulated.style)
    heartbeat = Heartbeat.objects.filter(pk="scheduler").first()
    live = bool(heartbeat and heartbeat.seen_at >= timezone.now() - timedelta(minutes=3))
    supply = bool(plan_cards(pref, scheduled.date())) if scheduled else False
    smtp_issue = smtp_configuration_issue()
    send_state = ("未启用" if not pref.enabled else "发信配置待完成" if smtp_issue else
                  "等待邮箱验证" if not pref.recipient_verified else
                  "调度器近期没有心跳" if not live else "预计会发送" if scheduled and supply else "当前范围暂无候选")
    context = {"section": "preferences", "pref": pref, "form": form, "preview": preview, "preview_day": preview_day,
               "simulated": mode == "preview" and form.is_valid(), "scheduled": scheduled, "heartbeat": heartbeat, "live": live,
               "heartbeat_local": heartbeat.seen_at.astimezone(ZoneInfo(pref.timezone)) if heartbeat else None,
               "send_state": send_state, "providers": ai.provider_cards(pref.ai_provider),
               "mail_live": settings.MAIL_PROFILE == "live", "smtp_issue": smtp_issue, "smtp_mode": settings.SMTP_MODE,
               "local_link": settings.DEBUG, "windows_local": settings.WINDOWS_LOCAL,
               "recent": Delivery.objects.filter(user=request.user)[:12],
               "last_test": Delivery.objects.filter(user=request.user, purpose="test", mail_profile=settings.MAIL_PROFILE).first()}
    if request.headers.get("HX-Request") and mode == "preview":
        return render(request, "desk/preview.html", context)
    return render(request, "desk/preferences.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def verify(request, token):
    pref = preference(request.user)
    valid = verification_valid(pref, token)
    if request.method == "POST":
        with transaction.atomic():
            pref = locked_preference(request.user)
            if verification_valid(pref, token):
                pref.verified_at = timezone.now()
                pref.verified_mail_profile = settings.MAIL_PROFILE
                pref.verification_nonce = uuid.uuid4()
                pref.save(update_fields=["verified_at", "verified_mail_profile", "verification_nonce"])
                messages.success(request, "收件邮箱已验证。")
                return redirect("preferences")
        valid = False
    return render(request, "desk/confirm.html", {"title": "确认收件邮箱", "email": pref.email,
                                                "valid": valid, "button": "确认邮箱"})


@login_required
@require_http_methods(["GET", "POST"])
def pause_digest(request):
    if request.method == "POST":
        with transaction.atomic():
            pref = locked_preference(request.user)
            pref.enabled = False
            pref.save(update_fields=["enabled"])
            cancel_queued(request.user, "用户暂停了订阅。")
        messages.success(request, "邮件推送已暂停。")
        return redirect("preferences")
    return render(request, "desk/confirm.html", {"title": "暂停邮件推送", "valid": True, "button": "确认暂停"})


@login_required
@require_http_methods(["GET", "POST"])
def retry_delivery(request, delivery_id):
    delivery = get_object_or_404(Delivery, pk=delivery_id, user=request.user)
    if request.method == "POST":
        try:
            manual_retry(delivery)
            trigger_delivery(delivery.pk)
            messages.success(request, "已提交原邮件快照重发。")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("preferences")
    return render(request, "desk/confirm.html", {"title": "重发原邮件", "delivery": delivery,
                                                "valid": True, "button": "确认重发"})


@login_required
def stats(request):
    pref = preference(request.user)
    day = local_now(pref).date()
    span = 30 if request.GET.get("days") == "30" else 7
    start = day - timedelta(days=span - 1)
    formal = ReviewEvent.objects.filter(user=request.user, formal=True)
    events = formal.filter(day__range=(start, day))
    days = Counter(events.values_list("day", flat=True))
    counts = Counter(events.values_list("entry__snapshot__kind", flat=True))
    recalled = events.exclude(first=True)
    denominator = recalled.count()
    objective = PlanEntry.objects.filter(plan__user=request.user, answered_day__range=(start, day), correct__isnull=False)
    objective_count = objective.count()
    practices = ReviewEvent.objects.filter(user=request.user, formal=False, item__isnull=False, day__range=(start, day)).count()
    practiced_days = set(formal.filter(day__lte=day).values_list("day", flat=True).distinct())
    cursor = day if day in practiced_days else day - timedelta(days=1)
    streak = 0
    while cursor in practiced_days:
        streak += 1
        cursor -= timedelta(days=1)
    future_items = Item.objects.filter(user=request.user, draft=False, paused=False, due__range=(day + timedelta(days=1), day + timedelta(days=7)))
    future = Counter(future_items.values_list("due", flat=True))
    weak = Counter(events.filter(rating=Rating.FORGOT, item__isnull=False).values_list("item_id", flat=True))
    weak_items = Item.objects.in_bulk([pk for pk, _ in weak.most_common(8)])
    trend = [(start + timedelta(days=i), days[start + timedelta(days=i)]) for i in range(span)]
    maximum = max(days.values(), default=1)
    return render(request, "desk/stats.html", {
        "section": "stats", "span": span, "trend": [(d, n, round(100 * n / maximum)) for d, n in trend],
        "kinds": [(label, counts[key]) for key, label in Kind.choices], "completed": events.count(),
        "success": round(recalled.exclude(rating=Rating.FORGOT).count() * 100 / denominator) if denominator else None,
        "accuracy": round(objective.filter(correct=True).count() * 100 / objective_count) if objective_count else None,
        "recall_n": denominator, "objective_n": objective_count, "streak": streak, "practice": practices,
        "future": [(day + timedelta(days=i), future[day + timedelta(days=i)]) for i in range(1, 8)],
        "weak": [(weak_items[pk], count) for pk, count in weak.most_common(8) if pk in weak_items],
        "recent": Delivery.objects.filter(user=request.user)[:12],
    })


@login_required
def mistakes(request):
    events = ReviewEvent.objects.filter(user=request.user, correct=False).select_related("entry", "item").order_by("-id")
    return render(request, "desk/mistakes.html", {"section": "stats",
                  "page_obj": Paginator(events, 20).get_page(request.GET.get("page"))})


@login_required
def help_view(request):
    return render(request, "desk/help.html", {"section": "preferences"})
