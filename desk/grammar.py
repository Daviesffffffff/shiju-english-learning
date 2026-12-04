from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max

from .grammar_content import LEVELS, SYLLABUS, validate_lessons
from .grammar_expanded import validate_points
from .grammar_scope import CHAPTERS, POINTS
from .imports import accept_candidate, create_import
from .learning import locked_preference
from .models import AIProvider, Candidate, GrammarLesson, ImportJob, Kind

LEVEL_BY_KEY = {level.key: level for level in LEVELS}
SOURCE_NAME = "小学到大学英语语法课程.md"


def lesson_text(content):
    return "\n\n".join((
        f"句型　{content['pattern']}", content["rule"],
        f"精读　{content['reading']}", f"译文　{content['translation']}",
        f"读句任务　{content['reading_question']}\n{content['analysis']}",
        f"开口任务　{content['speaking_prompt']}\n{content['speaking_answer']}",
        f"举一反三　{content['variation_prompt']}\n{content['variation_answer']}",
        f"易错句　{content['mistake']}\n参考改正　{content['correction']}\n{content['mistake_reason']}",
    ))


def install_course(user, payload):
    if not isinstance(payload, dict):
        raise ValueError("课程文件需要是 JSON 对象。")
    provider, model = payload.get("provider"), payload.get("model")
    if provider not in AIProvider.values or not isinstance(model, str) or not 0 < len(model.strip()) <= 120:
        raise ValueError("课程文件缺少有效的 AI 来源。")
    lessons = validate_lessons(payload.get("lessons"), [topic.key for topic in SYLLABUS])
    new_source = None
    try:
        with transaction.atomic():
            locked_preference(user)
            existing = set(GrammarLesson.objects.filter(user=user).values_list("key", flat=True))
            pending = [(topic, content) for topic, content in zip(SYLLABUS, lessons) if topic.key not in existing]
            if not pending:
                return 0

            sections = [f"# 小学到大学英语语法\n\n课程生成来源　{AIProvider(provider).label} / {model.strip()}"]
            for topic, content in pending:
                sections.append(f"## {LEVEL_BY_KEY[topic.level].title} · {topic.title}\n\n{lesson_text(content)}")
            source_name = "小学到大学英语语法补充课程.md" if existing else SOURCE_NAME
            upload = ContentFile(("\n\n".join(sections) + "\n").encode(), name=source_name)
            job, created = create_import(user, upload)
            if created:
                new_source = job.document.file
            last_order = job.document.fragments.aggregate(last=Max("order"))["last"]
            first_order = 0 if last_order is None else last_order + 1
            for order, (topic, content) in enumerate(pending, first_order):
                level = LEVEL_BY_KEY[topic.level].title
                fragment = job.document.fragments.create(order=order, location=f"{level} · {topic.title}", text=lesson_text(content))
                candidate = job.candidates.create(explicit=True, data={
                    "kind": Kind.KNOWLEDGE, "english": topic.english,
                    "chinese": f"{topic.title}。{content['rule']}", "example": content["speaking_answer"],
                    "grammar": content["pattern"], "explanation": content["analysis"],
                    "tags": ["语法课程", level], "provenance": "ai",
                })
                candidate.fragments.add(fragment)
                item = accept_candidate(candidate)
                GrammarLesson.objects.create(user=user, item=item, key=topic.key, content=content,
                                             provider=provider, model=model.strip())
            job.encoding = "utf-8"
            job.status = (ImportJob.Status.REVIEW if job.candidates.filter(status=Candidate.Status.PENDING).exists()
                          else ImportJob.Status.DONE)
            job.save(update_fields=["encoding", "status", "updated_at"])
            return len(pending)
    except Exception:
        if new_source is not None:
            new_source.delete(save=False)
        raise


def install_expansion(user, payload):
    if not isinstance(payload, dict):
        raise ValueError("课程文件需要是 JSON 对象。")
    provider, model = payload.get("provider"), payload.get("model")
    if provider not in AIProvider.values or not isinstance(model, str) or not 0 < len(model.strip()) <= 120:
        raise ValueError("课程文件缺少有效的 AI 来源。")
    points = {point["key"]: point for point in validate_points(payload.get("points"), POINTS, require_variations=True)}
    with transaction.atomic():
        locked_preference(user)
        lessons = {lesson.key: lesson for lesson in GrammarLesson.objects.select_for_update().filter(
            user=user, item__user=user, key__in=CHAPTERS,
        )}
        missing = CHAPTERS.keys() - lessons.keys()
        if missing:
            raise ValueError(f"该账号还缺少 {len(missing)} 个基础章节，请先导入基础课程。")
        updated = []
        for chapter, scope in CHAPTERS.items():
            lesson = lessons[chapter]
            expanded = {
                "provider": AIProvider(provider).label, "model": model.strip(),
                "points": [points[point.key] for point in scope],
            }
            if payload.get("codex_edited") is True:
                expanded["codex_edited"] = True
            if lesson.content.get("expanded") != expanded:
                lesson.content = {**lesson.content, "expanded": expanded}
                updated.append(lesson)
        GrammarLesson.objects.bulk_update(updated, ["content"], batch_size=16)
    return len(updated)
