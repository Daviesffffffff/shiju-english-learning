from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .grammar import install_course, install_expansion
from .grammar_content import SYLLABUS
from .grammar_scope import CHAPTERS, POINTS
from .imports import item_key
from .models import Document, GrammarLesson, ImportJob, Item, Kind


class GrammarCourseTests(TestCase):
    def setUp(self):
        storage = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=storage))
        self.user = get_user_model().objects.create_user(username="learner")
        example = {
            "pattern": "Subject + verb", "rule": "动词跟在主语后。", "reading": "We read books.",
            "translation": "我们读书。", "reading_question": "谁读书？", "analysis": "We 是主语。",
            "speaking_prompt": "说你在家学习。", "speaking_answer": "I study at home.",
            "variation_prompt": "说你妹妹经常画画。", "variation_answer": "My sister draws often.",
            "mistake": "She draw often.", "correction": "She draws often.", "mistake_reason": "第三人称单数需要加 s。",
        }
        self.payload = {"provider": "deepseek", "model": "example", "lessons": [
            {"key": topic.key, **example} for topic in SYLLABUS
        ]}

    def test_install_merges_existing_card_and_keeps_review_dates(self):
        first = SYLLABUS[0]
        values = {"kind": Kind.KNOWLEDGE, "english": first.english, "chinese": f"{first.title}。动词跟在主语后。"}
        due = date(2026, 11, 1)
        item = Item.objects.create(user=self.user, **values, key=item_key(values), stage=2, due=due, favorite=True)
        self.assertEqual(install_course(self.user, self.payload), len(SYLLABUS))
        self.assertEqual(install_course(self.user, self.payload), 0)
        self.assertEqual(Document.objects.filter(user=self.user).count(), 1)
        self.assertEqual(ImportJob.objects.get(document__user=self.user).status, ImportJob.Status.DONE)
        self.assertEqual(Item.objects.filter(user=self.user, stage=-1, due__isnull=True, provenance="ai").count(), len(SYLLABUS) - 1)
        self.assertEqual(GrammarLesson.objects.get(user=self.user, key=first.key).item_id, item.id)
        item.refresh_from_db()
        self.assertEqual((item.stage, item.due, item.favorite, item.fragments.count()), (2, due, True, 1))

    def test_only_owner_can_read_or_record_practice(self):
        install_course(self.user, self.payload)
        first = SYLLABUS[0]
        lesson_url = reverse("grammar_lesson", args=[first.key])
        complete_url = reverse("grammar_complete", args=[first.key])
        self.assertEqual(self.client.get(lesson_url).status_code, 302)
        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(lesson_url).status_code, 404)
        self.assertEqual(self.client.post(complete_url).status_code, 404)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("grammar"), {"level": "college"}), "长难句断句与主干定位")
        self.assertContains(self.client.get(reverse("grammar"), {"q": "modal"}), "推测与反事实的语气区别")
        self.assertContains(self.client.get(lesson_url), "查看译文和拆解")
        self.assertEqual(self.client.get(complete_url).status_code, 405)
        lesson = GrammarLesson.objects.get(user=self.user, key=first.key)
        self.assertIsNone(lesson.completed_at)
        self.assertRedirects(self.client.post(complete_url), lesson_url)
        lesson.refresh_from_db()
        completed = lesson.completed_at
        self.assertIsNotNone(completed)
        self.assertRedirects(self.client.post(complete_url), lesson_url)
        self.assertEqual(GrammarLesson.objects.get(pk=lesson.pk).completed_at, completed)
        self.assertEqual(lesson.item.stage, -1)

    def test_supplement_adds_only_new_lessons_to_import_history(self):
        previous = self.payload | {"lessons": self.payload["lessons"][:-1]}
        with patch("desk.grammar.SYLLABUS", SYLLABUS[:-1]):
            self.assertEqual(install_course(self.user, previous), len(SYLLABUS) - 1)
        self.assertEqual(install_course(self.user, self.payload), 1)
        self.assertEqual(list(Document.objects.filter(user=self.user).order_by("id").values_list("job__status", flat=True)),
                         [ImportJob.Status.DONE, ImportJob.Status.DONE])
        self.assertEqual(Document.objects.filter(user=self.user).latest("id").fragments.count(), 1)

    def test_expansion_requires_full_coverage_and_preserves_existing_progress(self):
        install_course(self.user, self.payload)
        lesson = GrammarLesson.objects.get(user=self.user, key="be-sentences")
        marked = timezone.now()
        GrammarLesson.objects.filter(pk=lesson.pk).update(completed_at=marked)
        Item.objects.filter(pk=lesson.item_id).update(stage=2, due=date(2026, 12, 5))
        practice = {
            "substitute": {"prompt": "把主语换成我们。", "answer": "We study at school.", "analysis": "跟在我们后面。"},
            "transform": {"prompt": "把句子改成否定。", "answer": "She is not busy.", "analysis": "在 is 后加 not。"},
            "speak": {"prompt": "告诉朋友你今天有空。", "answer": "I am free today.", "analysis": "I 与 am 搭配。"},
        }
        point = {
            "rule": "先看主语。", "pattern": "Subject + verb",
            "examples": [
                {"sentence": "I am ready.", "translation": "我准备好了。", "analysis": "I 用 am。",
                 "variation": {"prompt": "告诉对方你准备好出发了。", "answer": "I am ready to go.", "analysis": "仍需用 am。"}},
                {"sentence": "I am hungry.", "translation": "我饿了。", "analysis": "am 描述状态。",
                 "variation": {"prompt": "告诉对方你渴了。", "answer": "I am thirsty.", "analysis": "thirsty 是新的表语。"}},
            ],
            "practice": practice,
            "mistake": {"wrong": "I is ready.", "correction": "I am ready.", "analysis": "I 后用 am。"},
        }
        payload = {"provider": "deepseek", "model": "exercise-fixture",
                   "points": [{"key": key, **point} for key in POINTS]}
        with self.assertRaises(ValueError):
            install_expansion(self.user, {**payload, "points": payload["points"][:-1]})
        self.assertEqual(install_expansion(self.user, payload), len(SYLLABUS))
        self.assertEqual(install_expansion(self.user, payload), 0)
        lesson.refresh_from_db()
        self.assertEqual(lesson.completed_at, marked)
        self.assertEqual((lesson.item.stage, lesson.item.due), (2, date(2026, 12, 5)))
        self.assertEqual(lesson.content["reading"], "We read books.")
        self.assertEqual(len(lesson.content["expanded"]["points"]), len(CHAPTERS["be-sentences"]))
        self.assertEqual(Document.objects.filter(user=self.user).count(), 1)

        self.client.force_login(self.user)
        response = self.client.get(reverse("grammar_lesson", args=[lesson.key]))
        self.assertContains(response, "普通名词作主语时的单复数搭配")
        self.assertContains(response, "变换句型", count=len(CHAPTERS["be-sentences"]))
        self.assertContains(response, "情境开口", count=len(CHAPTERS["be-sentences"]))
        self.assertContains(response, "用这个句型再说一句", count=2 * len(CHAPTERS["be-sentences"]))
