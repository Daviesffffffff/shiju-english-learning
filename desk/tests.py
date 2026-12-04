import io
import json
import smtplib
import tempfile
import zipfile
from datetime import date, datetime, timedelta, timezone as tz
from pathlib import Path
from unittest.mock import patch

import httpx
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from docx import Document as Word
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from . import ai
from .imports import accept_candidate, create_import, item_key, parse_job
from .learning import act, daily_plan, interval_for, preference, select_items
from .mail import (SMTPFailure, create_aux, enqueue_digest, expire_jobs, manual_retry, probe_smtp, smtp_submit,
                   submit_delivery, verification_token, verification_valid)
from .models import Candidate, Delivery, ImportJob, Item, Kind, Rating, ReviewEvent
from .parsing import FIELDS
from .tasks import tick

BASE = datetime(2026, 12, 3, 23, 30, tzinfo=tz.utc)
DATA = settings.BASE_DIR / "examples"
USER = get_user_model()


class DeskTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.media = override_settings(MEDIA_ROOT=cls.tmp.name, STATIC_ROOT=Path(cls.tmp.name))
        cls.media.enable()

    @classmethod
    def tearDownClass(cls):
        cls.media.disable()
        cls.tmp.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.user = USER.objects.create_user("reader")
        self.client.force_login(self.user)
        self.pref = preference(self.user)

    def import_file(self, name, body, **kwargs):
        job, new = create_import(self.user, SimpleUploadedFile(name, body), **kwargs)
        if new:
            parse_job(job.pk)
        job.refresh_from_db()
        return job, new

    def accept(self, job):
        return [accept_candidate(record) for record in job.candidates.filter(status="pending")]

    def piece(self, english, *, kind=Kind.WORD, chinese="释义", stage=-1, due=None, **kwargs):
        data = {"english": english, "chinese": chinese, "kind": kind}
        return Item.objects.create(user=self.user, **data, key=item_key(data), stage=stage, due=due, **kwargs)

    def subscribe(self):
        self.pref.email = "reader@example.test"
        self.pref.verified_at = BASE
        self.pref.enabled = True
        self.pref.save()

    def equivalents(self):
        headers = ["类别名", "学习材料", "中文意思", "语境句", "实际答案", "说明"]
        rows = [
            ("单词", "concept", "概念", "This example explains the concept of a derivative.", "", ""),
            ("短语", "depend on", "取决于", "The result depends on the input.", "", ""),
            ("句子", "Every differentiable function is continuous.", "每个可导函数都是连续的。", "", "", ""),
            ("知识", "depend on 的用法", "on 后面可接名词或代词，例如 It depends on you.", "", "", ""),
            ("英语题", "The result depends ___ the input.", "", "", "on", "depend on 是固定搭配。"),
        ]
        workbook = Workbook()
        workbook.active.title = "复习"
        workbook.active.append(headers)
        for row in rows:
            workbook.active.append(row)
        workbook.create_sheet("来源")
        workbook["来源"].append(["只读说明"])
        xlsx = io.BytesIO()
        workbook.save(xlsx)
        word = Word()
        word.add_heading("AI 数学英语", 1)
        tbl = word.add_table(rows=0, cols=6)
        for row in [["类型", "英文", "中文", "例句", "答案", "解析"], *rows]:
            for cell, value in zip(tbl.add_row().cells, row):
                cell.text = value
        docx = io.BytesIO()
        word.save(docx)
        return xlsx.getvalue(), docx.getvalue()

    def test_precise_five_formats_and_progress_preserved(self):
        body = (DATA / "day-one.md").read_bytes()
        job, _ = self.import_file("first.md", body)
        self.assertEqual(job.status, "review")
        records = self.accept(job)
        self.assertCountEqual([item.kind for item in records], Kind.values)
        self.assertEqual(records[0].example, "This example explains the concept of a derivative.")
        self.assertIn("第 2 行", records[0].fragments.first().location)
        records[0].stage = 1
        records[0].due = date(2026, 12, 7)
        records[0].tags = ["数学"]
        records[0].save()
        same, new = self.import_file("same-renamed.md", body)
        self.assertFalse(new)
        self.assertEqual(same.pk, job.pk)
        xlsx, docx = self.equivalents()
        sheet, _ = self.import_file("custom.xlsx", xlsx)
        self.assertEqual(len(sheet.tables), 2)
        self.assertEqual(sheet.tables[0]["columns"], {})
        self.client.post(reverse("import_job", args=[sheet.pk]), {
            "action": "mapping", "table": 0, "header": 1, "kind": 0, "english": 1, "chinese": 2,
            "example": 3, "answer": 4, "explanation": 5})
        sheet.refresh_from_db()
        self.assertEqual(sheet.candidates.count(), 5)
        self.assertEqual(sheet.document.fragments.get(order=1).raw[1], "concept")
        self.accept(sheet)
        doc, _ = self.import_file("notes.docx", docx)
        self.assertEqual(doc.candidates.count(), 5)
        self.accept(doc)
        self.assertEqual(Item.objects.count(), 5)
        records[0].refresh_from_db()
        self.assertEqual(records[0].stage, 1)
        self.assertEqual(records[0].tags, ["数学"])
        self.assertEqual(records[0].fragments.count(), 3)

    def test_word_adjacent_paragraphs_and_document_order(self):
        word = Word()
        word.add_heading("连续函数", 1)
        word.add_paragraph("Every differentiable function is continuous.")
        word.add_paragraph("每个可导函数都是连续的。")
        word.add_paragraph("concept — 概念", style="List Bullet")
        stream = io.BytesIO()
        word.save(stream)
        job, _ = self.import_file("adjacent.docx", stream.getvalue())
        paired = job.candidates.get(data__kind=Kind.SENTENCE)
        self.assertEqual(paired.fragments.count(), 2)
        self.assertIn("段落 2", paired.fragments.first().location)
        self.assertIn("连续函数", paired.fragments.first().location)

    def test_word_headerless_expression_examples_collocations_and_rewrites(self):
        word = Word()
        word.add_heading("AI Mathematics · English Notes", 0)
        word.add_paragraph("数学英语笔记")
        word.add_heading("学习交流", 1)
        table = word.add_table(rows=0, cols=2)
        expression, example = table.add_row().cells
        runs = expression.paragraphs[0]
        runs.add_run("the rate of change of a function").add_break()
        runs.add_run("函数的变化率")
        example.text = "It changes quickly."
        expression, example = table.add_row().cells
        expression.text = "backpropagation\n反向传播"
        example.text = "Neural networks use backpropagation to update their weights."
        word.add_heading("改写", 1)
        word.add_paragraph("原表达：Please give me Chinese about this.")
        word.add_paragraph("推荐：Please explain it in Chinese.")
        vocabulary = word.add_table(rows=0, cols=4)
        for values in (("Word", "POS", "中文含义", "Common collocation"),
                       ("concept", "n.", "概念", "understand a concept")):
            for cell, value in zip(vocabulary.add_row().cells, values):
                cell.text = value
        stream = io.BytesIO()
        word.save(stream)
        job, _ = self.import_file("mixed-word.docx", stream.getvalue())
        entries = {candidate.data["english"]: candidate for candidate in job.candidates.all()}
        self.assertEqual(len(entries), 7)
        self.assertNotIn("AI Mathematics · English Notes", entries)
        expression = entries["the rate of change of a function"]
        self.assertEqual(expression.data["kind"], Kind.PHRASE)
        self.assertEqual(expression.data["chinese"], "函数的变化率")
        self.assertEqual(expression.data["example"], "It changes quickly.")
        self.assertIn("\n", expression.fragments.first().raw[0])
        self.assertEqual(job.tables[0]["header"], 0)
        self.assertEqual(entries["backpropagation"].data["kind"], Kind.WORD)
        self.assertEqual(entries["It changes quickly."].data["kind"], Kind.SENTENCE)
        self.assertEqual(entries["understand a concept"].data["kind"], Kind.PHRASE)
        self.assertEqual(entries["concept"].data["chinese"], "概念")
        rewrite = entries["Please explain it in Chinese."]
        self.assertEqual(rewrite.data["kind"], Kind.SENTENCE)
        self.assertEqual(rewrite.fragments.count(), 2)

    def test_reparse_fills_missing_word_meaning_without_resetting_progress(self):
        word = Word()
        table = word.add_table(rows=0, cols=2)
        for values in (("Word", "中文含义"), ("concept", "概念")):
            for cell, value in zip(table.add_row().cells, values):
                cell.text = value
        stream = io.BytesIO()
        word.save(stream)
        with patch.dict(FIELDS, {"chinese": ("中文",)}):
            job, _ = self.import_file("old-words.docx", stream.getvalue())
        item, = self.accept(job)
        self.assertEqual(item.chinese, "")
        item.stage = 2
        item.due = date(2026, 12, 8)
        item.save(update_fields=["stage", "due"])
        job.status = ImportJob.Status.QUEUED
        job.save(update_fields=["status"])
        parse_job(job.pk)
        item.refresh_from_db()
        self.assertEqual((item.chinese, item.stage, item.due), ("概念", 2, date(2026, 12, 8)))
        self.assertEqual(job.candidates.count(), 1)
        self.assertEqual(Item.objects.count(), 1)

    def test_non_template_source_discovery_user_correction_and_draft(self):
        job, _ = self.import_file("mixed.md", (DATA / "mixed-notes.md").read_bytes(), discovery=True, auto_import=True)
        self.assertTrue(Item.objects.filter(english="concept", example__contains="derivative").exists())
        self.assertTrue(job.candidates.filter(suggested=True, data__common=True).exists())
        self.assertTrue(job.candidates.filter(data__kind=Kind.PHRASE, data__english="deal with").exists())
        self.assertFalse(job.candidates.filter(data__english__icontains="mc^2").exists())
        candidate = job.candidates.get(data__kind=Kind.QUESTION)
        self.client.post(reverse("candidate_edit", args=[job.pk, candidate.pk]), {
            "kind": Kind.QUESTION, "english": candidate.data["english"], "action": "accept", "question_type": "blank"})
        item = Item.objects.get(kind=Kind.QUESTION)
        self.assertTrue(item.draft)
        self.client.post(reverse("item_edit", args=[item.pk]), {"kind": Kind.QUESTION, "english": item.english,
                         "answer": "on", "question_type": "blank"})
        item.refresh_from_db()
        self.assertFalse(item.draft)
        self.assertEqual(item.provenance, "user")

    def pdf(self, has_text):
        writer = PdfWriter()
        page = writer.add_blank_page(width=600, height=800)
        if has_text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 10 750 Td (The result depends ___ the input.) Tj ET")
            page[NameObject("/Contents")] = writer._add_object(stream)
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    def test_csv_txt_pdf_validation_and_encoding(self):
        csv_job, _ = self.import_file("notes.csv", "English,Chinese,Type\nAPI,应用程序接口,word".encode())
        self.assertEqual(csv_job.candidates.get().data["english"], "API")
        self.assertEqual(csv_job.document.fragments.last().raw[1], "应用程序接口")
        missing, _ = self.import_file("unmapped.csv", "Custom A,Custom B\nconcept,概念".encode())
        self.assertIn("未识别英文或题干列", missing.error)
        txt, _ = self.import_file("notes.txt", "term\t术语\nestimate — 估计".encode())
        self.assertEqual(txt.candidates.count(), 2)
        text_pdf, _ = self.import_file("text.pdf", self.pdf(True))
        self.assertIn("第 1 页", text_pdf.candidates.get().fragments.first().location)
        scan, _ = self.import_file("scan.pdf", self.pdf(False))
        self.assertIn("OCR", scan.error)
        self.assertEqual(scan.status, ImportJob.Status.FAILED)
        empty, _ = self.import_file("no.txt", b"")
        self.assertIn("文件为空", empty.error)
        encoded, _ = self.import_file("encoded.txt", b"\xe9note - sample")
        self.assertIn("编码", encoded.error)
        self.client.post(reverse("import_job", args=[encoded.pk]), {"action": "retry", "encoding": "cp1252"})
        encoded.refresh_from_db()
        self.assertIn("énote", encoded.document.fragments.first().text)
        malformed = io.BytesIO()
        with zipfile.ZipFile(malformed, "w") as archive:
            archive.writestr("word/document.xml", "<word />")
            archive.writestr("word/vbaProject.bin", b"test marker")
        macro, _ = self.import_file("unsafe.docx", malformed.getvalue())
        self.assertIn("包含宏", macro.error)

    def test_same_spelling_distinct_senses_capitals_and_source_merge(self):
        job, _ = self.import_file("sense.md", "mean — 意味着\nmean — 平均值\nAPI — 接口\napi — 接口".encode())
        self.accept(job)
        self.assertEqual(Item.objects.count(), 4)
        self.assertEqual(Item.objects.filter(english="mean").count(), 2)

    def test_accept_all_filtered_across_pages_keeps_existing_schedule(self):
        first, _ = self.import_file("original-phrase.md", "- 短语 | focus on | 专注于".encode())
        existing, = self.accept(first)
        existing.stage = 3
        existing.due = date(2026, 12, 15)
        existing.favorite = True
        existing.tags = ["课堂"]
        existing.save(update_fields=["stage", "due", "favorite", "tags"])
        note = "\n".join(
            ["- 短语 | focus on | 专注于"] +
            [f"- 短语 | term number {number} | 短语{number}" for number in range(215)] +
            ["- 单词 | concept | 概念", "- 句子 | It makes sense. | 这说得通。"]
        )
        job, _ = self.import_file("batch.md", note.encode())
        url = reverse("import_job", args=[job.pk])
        scope = url + "?category=phrase&status=pending&page=2"
        page = self.client.get(scope)
        self.assertContains(page, "全选当前筛选的 216 项")
        response = self.client.post(scope, {"scope": "filtered", "action": "accept"}, follow=True)
        self.assertContains(response, "新增 215 项，合并重复 1 项")
        self.assertEqual(job.candidates.filter(status="pending").count(), 2)
        self.assertEqual(job.candidates.get(status="merged").item_id, existing.pk)
        existing.refresh_from_db()
        self.assertEqual((existing.stage, existing.due, existing.favorite, existing.tags),
                         (3, date(2026, 12, 15), True, ["课堂"]))
        self.assertEqual(existing.fragments.count(), 2)
        self.assertEqual(Item.objects.filter(kind=Kind.PHRASE, stage=-1, due=None).count(), 215)
        items, _, _, _ = select_items(self.pref, date(2026, 12, 4))
        self.assertEqual(len(items), self.pref.new_limit)
        self.assertTrue(all(item.stage == -1 for item in items))
        excluded = job.candidates.get(data__kind=Kind.WORD)
        response = self.client.post(url + "?status=pending", {
            "scope": "filtered", "action": "accept", "excluded_candidates": str(excluded.pk),
        }, follow=True)
        self.assertContains(response, "新增 1 项，合并重复 0 项")
        excluded.refresh_from_db()
        self.assertEqual(excluded.status, Candidate.Status.PENDING)
        self.client.post(url + "?status=pending", {"scope": "filtered", "action": "accept"})
        job.refresh_from_db()
        self.assertEqual(job.status, ImportJob.Status.DONE)

    def test_manual_batch_accepts_selected_ids_across_pages_only(self):
        text = "\n".join(f"- 单词 | word{number} | 释义{number}" for number in range(40))
        job, _ = self.import_file("some.md", text.encode())
        other, _ = self.import_file("different.md", "- 单词 | different | 另一份文件".encode())
        first = job.candidates.order_by("id").first()
        last = job.candidates.order_by("id").last()
        foreign = other.candidates.get()
        response = self.client.post(reverse("import_job", args=[job.pk]) + "?page=2", {
            "action": "accept", "candidate": [first.pk, last.pk, last.pk, foreign.pk],
        }, follow=True)
        self.assertContains(response, "新增 2 项，合并重复 0 项")
        self.assertCountEqual(Item.objects.values_list("english", flat=True), ["word0", "word39"])
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, Candidate.Status.PENDING)

    def test_batch_merges_missing_meaning_only_when_existing_sense_is_unique(self):
        existing = self.piece("depend on", kind=Kind.PHRASE, chinese="取决于", stage=2, due=date(2026, 12, 8))
        self.piece("mean", chinese="表示")
        self.piece("mean", chinese="平均值")
        job, _ = self.import_file("missing-meanings.md", "- 短语 | depend on |\n- 单词 | mean |".encode())
        response = self.client.post(reverse("import_job", args=[job.pk]), {
            "action": "accept", "scope": "filtered",
        }, follow=True)
        self.assertContains(response, "新增 0 项，合并重复 1 项")
        self.assertContains(response, "1 项有多个可能义项")
        self.assertEqual(job.candidates.get(data__english="depend on").item_id, existing.pk)
        self.assertEqual(job.candidates.get(data__english="mean").status, Candidate.Status.PENDING)
        existing.refresh_from_db()
        self.assertEqual((existing.chinese, existing.stage, existing.due), ("取决于", 2, date(2026, 12, 8)))

    def test_multiple_incoming_senses_do_not_rename_an_existing_untranslated_card(self):
        existing = self.piece("mean", chinese="", stage=3, due=date(2026, 12, 15))
        job, _ = self.import_file("senses.md", "- 单词 | mean | 表示\n- 单词 | mean | 平均值".encode())
        response = self.client.post(reverse("import_job", args=[job.pk]), {"action": "accept", "scope": "filtered"}, follow=True)
        self.assertContains(response, "新增 2 项，合并重复 0 项")
        existing.refresh_from_db()
        self.assertEqual((existing.chinese, existing.stage, existing.due), ("", 3, date(2026, 12, 15)))
        self.assertCountEqual(Item.objects.filter(english="mean").values_list("chinese", flat=True), ["", "表示", "平均值"])

    def test_reimport_preserves_a_user_edit_and_its_source_alias(self):
        job, _ = self.import_file("original.md", "concept — 概念".encode())
        item, = self.accept(job)
        self.client.post(reverse("item_edit", args=[item.pk]), {
            "kind": "word", "english": "concept", "chinese": "概念；观念", "tags": "课堂"})
        second, _ = self.import_file("new.csv", "English,Chinese\nconcept,概念".encode())
        same, = self.accept(second)
        self.assertEqual(same.pk, item.pk)
        self.assertEqual((same.chinese, same.tags, same.fragments.count()), ("概念；观念", ["课堂"], 2))

    def test_markdown_table_and_chinese_first_parallel_text(self):
        note = "# 双语\nEnglish | Chinese\n--- | ---\nconcept | 概念\n\n它会影响最后的结果。\nIt affects the final result."
        job, _ = self.import_file("table.md", note.encode())
        self.assertEqual(job.candidates.count(), 2)
        self.assertEqual(job.candidates.get(data__kind="word").fragments.first().location, "双语 · 第 4 行")
        self.assertEqual(job.candidates.get(data__kind="sentence").fragments.count(), 2)

    def test_math_question_requires_manual_confirmation(self):
        note = "- 英语题 | 填空 | 2 + 2 = ___ | 答案：4"
        job, _ = self.import_file("calculation.md", note.encode(), auto_import=True)
        self.assertFalse(Item.objects.exists())
        self.assertEqual(job.candidates.get().status, "pending")
        self.assertEqual(self.accept(job)[0].answer, "4")

    def test_default_dates_and_all_grades_with_custom_ladder(self):
        day = date(2026, 12, 4)
        self.assertEqual(interval_for(self.pref, -1, Rating.GOOD, day), (0, date(2026, 12, 5)))
        self.assertEqual(interval_for(self.pref, 0, Rating.GOOD, date(2026, 12, 5)), (1, date(2026, 12, 7)))
        self.assertEqual(interval_for(self.pref, 0, Rating.FORGOT, date(2026, 12, 5)), (0, date(2026, 12, 6)))
        self.assertEqual(interval_for(self.pref, 0, Rating.GOOD, date(2026, 12, 8)), (1, date(2026, 12, 10)))
        self.assertEqual(interval_for(self.pref, -1, Rating.EASY, day), (1, date(2026, 12, 6)))
        self.assertEqual(interval_for(self.pref, 2, Rating.HARD, day), (1, date(2026, 12, 6)))
        self.assertEqual(interval_for(self.pref, 5, Rating.EASY, day), (5, day + timedelta(days=30)))
        self.pref.intervals = [3, 7, 20]
        self.assertEqual(interval_for(self.pref, 6, Rating.FORGOT, day), (0, day + timedelta(days=3)))
        self.assertEqual(interval_for(self.pref, 6, Rating.GOOD, day), (2, day + timedelta(days=20)))

    def test_backlog_priority_quota_and_due_first(self):
        day = date(2026, 12, 4)
        for index in range(20):
            self.piece("due-" + str(index), stage=2, due=day)
        for index in range(5):
            self.piece("new-" + str(index), kind=Kind.PHRASE)
        items, backlog, due, new = select_items(self.pref, day)
        self.assertEqual((len(items), backlog, due, new), (15, 5, 20, 5))
        self.assertTrue(all(item.stage == 2 for item in items))
        self.pref.quotas = {Kind.WORD: 3}
        items, backlog, _, _ = select_items(self.pref, day)
        self.assertEqual((len(items), backlog), (8, 17))
        self.assertEqual(sum(item.kind == Kind.PHRASE for item in items), 5)

    def test_stable_read_no_events_wrong_answer_once_and_resume(self):
        item = self.piece("go ___ there", kind=Kind.QUESTION, question_type="blank", answer="over")
        self.piece("concept")
        plan = daily_plan(self.user, BASE)
        self.client.get(reverse("plan", args=[plan.pk]))
        self.client.get(reverse("listen", args=[plan.pk]))
        self.assertEqual(ReviewEvent.objects.count(), 0)
        entry = plan.entries.first()
        self.assertEqual(act(self.user, plan.pk, entry.pk, "answer", "under", BASE), "done")
        self.assertEqual(act(self.user, plan.pk, entry.pk, "answer", "over", BASE), "done")
        event = ReviewEvent.objects.get()
        self.assertEqual((event.rating, event.correct, event.answer, event.next_due), ("forgot", False, "under", date(2026, 12, 5)))
        item.refresh_from_db()
        self.assertEqual(item.stage, 0)
        self.assertContains(self.client.get(reverse("plan", args=[plan.pk])), "揭晓答案")
        self.assertContains(self.client.get(reverse("mistakes")), "under")
        self.assertContains(self.client.get(reverse("stats")), "学习统计")

    def test_reveal_then_rating_and_overlapping_old_plan_once(self):
        item = self.piece("concept")
        old = daily_plan(self.user, BASE)
        new = daily_plan(self.user, BASE + timedelta(days=1))
        old_entry, new_entry = old.entries.first(), new.entries.first()
        with self.assertRaisesMessage(ValueError, "请先揭晓"):
            act(self.user, old.pk, old_entry.pk, "rate", "good", BASE)
        self.assertEqual(act(self.user, old.pk, old_entry.pk, "reveal", now=BASE), "revealed")
        self.assertEqual(ReviewEvent.objects.count(), 0)
        self.assertEqual(act(self.user, old.pk, old_entry.pk, "rate", "good", BASE + timedelta(days=1)), "done")
        self.assertEqual(act(self.user, new.pk, new_entry.pk, "reveal", now=BASE + timedelta(days=1)), "done")
        self.assertEqual(ReviewEvent.objects.count(), 1)
        item.refresh_from_db()
        self.assertEqual(item.due, date(2026, 12, 6))

    def test_workday_schedule_scope_cap_style_and_idempotency(self):
        self.subscribe()
        self.pref.frequency = "workdays"
        self.pref.kinds = [Kind.PHRASE, Kind.SENTENCE]
        self.pref.limit = self.pref.new_limit = 5
        self.pref.save()
        self.piece("unrelated-term")
        for index in range(8):
            self.piece("deal with record " + str(index), kind=Kind.PHRASE)
        self.assertIsNone(enqueue_digest(self.user, BASE - timedelta(minutes=1)))
        delivery = enqueue_digest(self.user, BASE)
        self.assertIn("http://127.0.0.1:8000/review/", delivery.snapshot["html"])
        self.assertEqual(len(delivery.snapshot["cards"]), 5)
        self.assertNotIn("unrelated-term", delivery.snapshot["text"])
        self.assertEqual(enqueue_digest(self.user, BASE).pk, delivery.pk)
        self.assertIsNone(enqueue_digest(self.user, BASE + timedelta(days=1)))
        submit_delivery(delivery.pk, BASE, transport=lambda _delivery: None)
        submit_delivery(delivery.pk, BASE, transport=lambda _delivery: self.fail("duplicate attempt"))
        delivery.refresh_from_db()
        self.assertEqual((delivery.status, delivery.attempts), ("accepted", 1))
        self.assertEqual(ReviewEvent.objects.count(), 0)

    def test_retries_keep_snapshot_unknown_and_opt_out(self):
        self.subscribe()
        self.piece("focus", stage=0, due=BASE.date())
        delivery = enqueue_digest(self.user, BASE)
        stored = delivery.snapshot

        def temporary(_delivery):
            raise SMTPFailure("failed", "SMTP 450", True)

        submit_delivery(delivery.pk, BASE, transport=temporary)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, "failed")
        self.assertEqual(delivery.retry_after, BASE + timedelta(minutes=2))
        submit_delivery(delivery.pk, BASE + timedelta(minutes=1), transport=lambda _: self.fail("early retry"))

        def unknown(_delivery):
            raise SMTPFailure("unknown", "网络中断")

        submit_delivery(delivery.pk, BASE + timedelta(minutes=2), transport=unknown)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, "unknown")
        self.assertEqual(delivery.snapshot, stored)
        with patch("desk.mail.timezone.now", return_value=BASE + timedelta(minutes=3)):
            manual_retry(delivery)
        self.client.get(reverse("pause_digest"))
        self.pref.refresh_from_db()
        self.assertTrue(self.pref.enabled)
        self.client.post(reverse("pause_digest"))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, "skipped")
        self.assertIsNone(enqueue_digest(self.user, BASE + timedelta(days=1)))

    def test_expiry_cross_day_and_all_items_already_done(self):
        self.subscribe()
        self.piece("learn")
        row = enqueue_digest(self.user, BASE)
        submit_delivery(row.pk, BASE + timedelta(days=1), transport=lambda _: self.fail("past day should not send"))
        row.refresh_from_db()
        self.assertEqual(row.status, "skipped")
        row.status, row.updated_at = "sending", BASE
        row.save(update_fields=["status"])
        Delivery.objects.filter(pk=row.pk).update(updated_at=BASE)
        expire_jobs(BASE + timedelta(minutes=11))
        row.refresh_from_db()
        self.assertEqual(row.status, "unknown")
        row.delete()
        entry = daily_plan(self.user, BASE).entries.first()
        act(self.user, entry.plan_id, entry.pk, "reveal", now=BASE)
        act(self.user, entry.plan_id, entry.pk, "rate", "good", BASE)
        self.assertEqual(enqueue_digest(self.user, BASE).status, "skipped")

    def test_token_scope_private_data_and_no_get_mutations(self):
        self.pref.email = "reader@example.test"
        self.pref.save()
        token = verification_token(self.pref)
        link = reverse("verify", args=[token])
        self.assertEqual(self.client.get(link).status_code, 200)
        self.pref.refresh_from_db()
        self.assertIsNone(self.pref.verified_at)
        self.client.post(link)
        self.pref.refresh_from_db()
        self.assertIsNotNone(self.pref.verified_at)
        test_mail = create_aux(self.pref, "test")
        self.assertEqual(test_mail.purpose, "test")
        self.assertEqual(Delivery.objects.filter(purpose="digest").count(), 0)
        job, _ = self.import_file("private.md", "concept — 概念".encode())
        self.accept(job)
        selected = daily_plan(self.user)
        other = USER.objects.create_user("other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("plan", args=[selected.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("download", args=[job.document_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("import_job", args=[job.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("today")), "concept")
        self.assertContains(self.client.get(reverse("today")), "导入我的笔记")

    @override_settings(AI_ENDPOINT="https://model.example.test/v1/chat/completions", AI_KEY="test", AI_MODEL="model",
                       DEEPSEEK_API_KEY="", KIMI_API_KEY="", OPENAI_API_KEY="")
    def test_ai_adapter_json_evidence_adopt_revert_and_retry(self):
        job, _ = self.import_file("one.md", "concept — 概念".encode())
        item, = self.accept(job)
        result = {"quote": "concept", "chinese": "抽象概念", "example": "Understand the concept.",
                  "exercise": {"english": "Understand the ___.", "answer": "concept"}}
        request = httpx.Request("POST", settings.AI_ENDPOINT)
        with patch("desk.ai.httpx.Client") as client:
            client.return_value.__enter__.return_value.post.return_value = httpx.Response(
                200, request=request, json={"choices": [{"message": {"content": json.dumps(result)}}]})
            suggestion = ai.generate(item)
        self.assertTrue(suggestion.fragment)
        ai.decide(suggestion, "adopt", ["chinese", "exercise"])
        item.refresh_from_db()
        self.assertEqual(item.chinese, "抽象概念")
        self.assertEqual(item.provenance, "ai")
        suggestion.refresh_from_db()
        self.assertEqual(suggestion.target.provenance, "ai")
        ai.decide(suggestion, "revert")
        item.refresh_from_db()
        self.assertEqual(item.chinese, "概念")
        with patch("desk.ai.httpx.Client") as client, patch("desk.ai.time.sleep"):
            post = client.return_value.__enter__.return_value.post
            post.side_effect = httpx.ReadTimeout("timeout", request=request)
            with self.assertRaisesMessage(ai.AIError, "超时"):
                ai.generate(item)
            self.assertEqual(post.call_count, 2)
        self.assertEqual(Item.objects.get(pk=item.pk).chinese, "概念")

    @override_settings(DEEPSEEK_API_KEY="ds-fixture", KIMI_API_KEY="kimi-fixture", OPENAI_API_KEY="oa-fixture",
                       DEEPSEEK_MODEL="deepseek-flash", KIMI_MODEL="kimi-k3", KIMI_API_REGION="cn", OPENAI_MODEL="gpt-4.1-mini")
    def test_named_ai_providers_use_independent_endpoints_keys_and_options(self):
        endpoints = {
            "deepseek": ("https://api.deepseek.com/chat/completions", "ds-fixture", {"thinking": {"type": "disabled"}}),
            "kimi": ("https://api.moonshot.cn/v1/chat/completions", "kimi-fixture", {"reasoning_effort": "low"}),
            "openai": ("https://api.openai.com/v1/chat/completions", "oa-fixture", {"store": False}),
        }
        with patch("desk.ai.httpx.Client") as client:
            post = client.return_value.__enter__.return_value.post
            for key, (url, token, options) in endpoints.items():
                with self.subTest(provider=key):
                    post.return_value = httpx.Response(200, request=httpx.Request("POST", url), json={
                        "choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}],
                    })
                    self.client.post(reverse("preferences"), {"action": "ai_test", "provider": key})
                    args, kwargs = post.call_args
                    self.assertEqual(args, (url,))
                    self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {token}")
                    for name, value in options.items():
                        self.assertEqual(kwargs["json"][name], value)
                    self.assertEqual(json.loads(kwargs["json"]["messages"][1]["content"]), {"test": True})
            response = self.client.get(reverse("preferences"))
            self.assertContains(response, "测试 OpenAI 连接")
            self.assertNotContains(response, "oa-fixture")
        with override_settings(KIMI_API_REGION="global"):
            self.assertIn("api.moonshot.ai", ai.active_provider("kimi").endpoint)

    @override_settings(DEEPSEEK_API_KEY="available", OPENAI_API_KEY="")
    def test_unconfigured_selected_provider_does_not_fall_back(self):
        with patch("desk.ai.httpx.Client") as client:
            with self.assertRaisesMessage(ai.AIError, "OpenAI 配置未完成"):
                ai.ChatAdapter("openai").test()
            client.assert_not_called()

    @override_settings(SMTP_HOST="relay.fixture.net", SMTP_MODE="starttls", SMTP_PORT=587, SMTP_USER="fixture",
                       SMTP_PASSWORD="synthetic", MAIL_FROM="desk@relay.fixture.net")
    def test_live_smtp_requires_live_verification_and_keeps_history_separate(self):
        self.subscribe()
        self.pref.email = "reader@recipient.fixture.net"
        self.pref.save()
        original_token = verification_token(self.pref)
        previous = Delivery.objects.create(user=self.user, day=BASE.date(), purpose="test", recipient=self.pref.email)
        with override_settings(MAIL_PROFILE="live"):
            self.assertFalse(verification_valid(self.pref, original_token))
            self.assertIsNone(enqueue_digest(self.user, BASE))
            submit_delivery(previous.pk, BASE, transport=lambda _: self.fail("old test queue crossed channels"))
            previous.refresh_from_db()
            self.assertEqual(previous.status, "skipped")
            with self.assertRaisesMessage(ValueError, "验证收件邮箱"):
                create_aux(self.pref, "test")
            verified = verification_token(self.pref)
            self.client.post(reverse("verify", args=[verified]))
            self.pref.refresh_from_db()
            self.assertTrue(self.pref.recipient_verified)
            self.assertEqual(self.pref.verified_mail_profile, "live")
            delivery = create_aux(self.pref, "test")
            self.assertEqual(delivery.mail_profile, "live")
            self.assertIn("@relay.fixture.net>", delivery.message_id)
            with patch("desk.mail.smtplib.SMTP") as factory:
                connection = factory.return_value
                connection.mail.return_value = (250, b"OK")
                connection.rcpt.return_value = (250, b"OK")
                connection.data.return_value = (250, b"OK")
                probe_smtp()
                connection.data.assert_not_called()
                submit_delivery(delivery.pk, transport=smtp_submit)
                connection.starttls.assert_called()
                connection.login.assert_called_with("fixture", "synthetic")
                self.assertIn(b"multipart/alternative", connection.data.call_args.args[0])
            delivery.refresh_from_db()
            self.assertEqual(delivery.route_status, "SMTP 服务商已接受")

    @override_settings(MAIL_PROFILE="live", SMTP_HOST="relay.fixture.net", SMTP_MODE="starttls", SMTP_PORT=587,
                       SMTP_USER="fixture", SMTP_PASSWORD="synthetic", MAIL_FROM="desk@relay.fixture.net")
    def test_smtp_probe_classifies_auth_failure_without_exposing_provider_response(self):
        with patch("desk.mail.smtplib.SMTP") as factory:
            factory.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"sensitive details")
            response = self.client.post(reverse("preferences"), {"action": "smtp_test"}, follow=True)
        self.assertContains(response, "SMTP 认证失败")
        self.assertNotContains(response, "sensitive details")
        self.assertEqual(Delivery.objects.count(), 0)

    def test_scheduler_heartbeat(self):
        with patch("desk.tasks.timezone.now", return_value=BASE):
            tick(inline=True)
        self.assertContains(self.client.get(reverse("preferences")), "调度器最后心跳")
