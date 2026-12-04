from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .grammar import LEVEL_BY_KEY
from .grammar_content import LEVELS, SYLLABUS, TOPICS
from .grammar_expanded import TASKS
from .grammar_scope import CHAPTERS
from .models import GrammarLesson


def learner_lessons(user):
    return GrammarLesson.objects.filter(user=user, item__user=user, key__in=TOPICS)


@login_required
@require_GET
def overview(request):
    installed = dict(learner_lessons(request.user).values_list("key", "completed_at"))
    entries = [(topic, installed[topic.key]) for topic in SYLLABUS if topic.key in installed]
    next_topic = next((topic for topic, completed_at in entries if not completed_at), None)
    active_key = request.GET.get("level")
    if active_key not in LEVEL_BY_KEY:
        active_key = next_topic.level if next_topic else LEVELS[0].key
    levels = []
    for level in LEVELS:
        stage_entries = [(topic, date) for topic, date in entries if topic.level == level.key]
        levels.append({"level": level, "count": len(stage_entries), "completed": sum(bool(date) for _, date in stage_entries)})
    query = request.GET.get("q", "").strip()[:80]
    if query:
        terms = query.casefold().split()
        visible = []
        for topic, date in entries:
            point_titles = " ".join(point.title for point in CHAPTERS[topic.key])
            text = f"{topic.title} {topic.english} {LEVEL_BY_KEY[topic.level].title} {point_titles}".casefold()
            if all(term in text for term in terms):
                visible.append((topic, date))
    else:
        visible = [(topic, date) for topic, date in entries if topic.level == active_key]
    return render(request, "desk/grammar_overview.html", {
        "section": "grammar", "levels": levels, "active": LEVEL_BY_KEY[active_key], "entries": visible,
        "total": len(entries), "completed": sum(bool(date) for _, date in entries), "next_topic": next_topic, "query": query,
    })


@login_required
@require_GET
def lesson(request, key):
    owned = learner_lessons(request.user)
    current = get_object_or_404(owned, key=key)
    installed = set(owned.values_list("key", flat=True))
    order = [topic for topic in SYLLABUS if topic.key in installed]
    index = next(i for i, topic in enumerate(order) if topic.key == key)
    stage = LEVEL_BY_KEY[order[index].level]
    stage_order = [topic.key for topic in order if topic.level == stage.key]
    expansion = current.content.get("expanded", {})
    points = [
        {**point, "exercises": [{**point["practice"][kind], "label": label} for kind, label in TASKS]}
        for point in expansion.get("points", ())
    ]
    return render(request, "desk/grammar_lesson.html", {
        "section": "grammar", "topic": order[index], "lesson": current, "level": stage,
        "position": stage_order.index(key) + 1, "stage_count": len(stage_order),
        "previous": order[index - 1] if index else None, "following": order[index + 1] if index + 1 < len(order) else None,
        "points": points, "practice_count": sum(len(point["examples"]) + len(TASKS) for point in points),
        "expansion": expansion,
    })


@login_required
@require_POST
def complete(request, key):
    current = get_object_or_404(learner_lessons(request.user), key=key)
    learner_lessons(request.user).filter(pk=current.pk, completed_at__isnull=True).update(completed_at=timezone.now())
    return redirect("grammar_lesson", key=current.key)
