import hashlib
import logging
import re
import unicodedata
from collections import Counter
from datetime import timedelta
from itertools import islice
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Candidate, Document, Fragment, ImportJob, Item, ItemSource, Kind
from .parsing import MAX_FRAGMENTS, SUPPORTED, ParseError, extract, normalize_data, read_rows

logger = logging.getLogger(__name__)


class AmbiguousMeaning(ValueError):
    """A candidate needs a meaning before selecting an existing sense."""


def item_key(data):
    def normalize(value):
        return " ".join(unicodedata.normalize("NFKC", value).split()).strip(" .。!?！？")
    english = normalize(data["english"])
    field = "answer" if data["kind"] == Kind.QUESTION else "chinese"
    sense = normalize(data.get(field, ""))
    return hashlib.sha256(f"{english}\x1f{sense}".encode()).hexdigest()


def item_values(data):
    values = normalize_data(data)
    if values["kind"] not in Kind.values or not values["english"]:
        raise ValueError("请填写学习内容并选择类别。")
    values["draft"] = values["kind"] == Kind.QUESTION and (
        not values["answer"] or (values["question_type"] == "choice" and len(values["options"]) < 2)
    )
    return values


@transaction.atomic
def create_import(user, upload, discovery=False, auto_import=False, demo=False):
    suffix = Path(upload.name).suffix.lower()
    if suffix not in SUPPORTED:
        raise ParseError("支持 XLSX、DOCX、Markdown、CSV、TXT 和有文本层的 PDF。旧版文件请先另存。")
    if upload.size > settings.MAX_UPLOAD_BYTES:
        raise ParseError(f"单文件上限为 {settings.UPLOAD_MB} MB，请拆分后上传。")
    checksum = hashlib.sha256()
    for chunk in upload.chunks():
        checksum.update(chunk)
    upload.seek(0)
    from .learning import locked_preference
    locked_preference(user)
    document = Document.objects.filter(user=user, checksum=checksum.hexdigest(), demo=demo).first()
    if document:
        return document.job, False
    doc = Document(user=user, name=Path(upload.name).name[:255], checksum=checksum.hexdigest(), demo=demo, file=upload)
    try:
        doc.save()
        job = ImportJob.objects.create(document=doc, discovery=discovery, auto_import=auto_import)
    except Exception:
        if doc.file._committed and doc.file.name:
            doc.file.delete(save=False)
        raise
    return job, True


def trigger_parse(job_id):
    from .tasks import parse_task
    try:
        parse_task.delay(job_id)
    except Exception:
        logger.warning("Import queue temporarily unavailable; the scheduler will retry.")


def parse_job(job_id):
    state = ImportJob.Status
    now = timezone.now()
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().select_related("document").filter(pk=job_id).first()
        if not job or (job.status != state.QUEUED and
                       not (job.status == state.PARSING and job.updated_at < now - timedelta(minutes=12))):
            return
        job.status = state.PARSING
        job.error = ""
        ImportJob.objects.filter(pk=job.pk).update(status=job.status, error="", updated_at=now)
    try:
        with job.document.file.open("rb") as source:
            raw = source.read(settings.MAX_UPLOAD_BYTES + 1)
        if len(raw) > settings.MAX_UPLOAD_BYTES:
            raise ParseError("原文件超过当前上传上限，请拆分后再上传。")
        rows = list(islice(read_rows(job.document.name, raw, job.encoding), MAX_FRAGMENTS + 1))
        if len(rows) > MAX_FRAGMENTS:
            raise ParseError(f"原文超过 {MAX_FRAGMENTS} 个片段，请按章节或工作表拆分。")
        if not rows:
            raise ParseError("扫描件需要 OCR，可先转为 Word 或可搜索 PDF。" if job.document.name.lower().endswith(".pdf")
                             else "没有读取到有效内容，请补充文字后重新上传。")
        tables, entries = extract(rows, job.mapping, job.discovery)
        with transaction.atomic():
            from .learning import locked_preference
            locked_preference(job.document.user)
            fresh = ImportJob.objects.select_for_update().get(pk=job.pk)
            if fresh.status != state.PARSING or fresh.updated_at != now:
                return
            fragments = {fragment.order: fragment for fragment in job.document.fragments.all()}
            missing = [Fragment(document=job.document, order=i, location=row.location, text=row.text, raw=row.cells)
                       for i, row in enumerate(rows) if i not in fragments]
            Fragment.objects.bulk_create(missing)
            fragments.update({fragment.order: fragment for fragment in missing})
            for i, row in enumerate(rows):
                fragment = fragments[i]
                if fragment.text != row.text or fragment.raw != row.cells or fragment.location != row.location:
                    fragment.text, fragment.raw, fragment.location = row.text, row.cells, row.location
                    fragment.save(update_fields=["text", "raw", "location"])
            job.candidates.filter(status=Candidate.Status.PENDING).exclude(data__provenance="user").delete()
            existing = {
                (candidate.data["kind"], candidate.data["english"], tuple(f.order for f in candidate.fragments.all())): candidate
                for candidate in job.candidates.select_related("item").prefetch_related("fragments")
            }
            for data, positions, explicit, suggested, common in entries:
                identity = (data["kind"], data["english"], tuple(positions))
                if identity in existing:
                    if explicit and data["kind"] == Kind.WORD and data["chinese"]:
                        restore_source_meaning(existing[identity], data)
                    continue
                data["common"] = common
                data["provenance"] = "source"
                candidate = Candidate.objects.create(job=job, data=data, explicit=explicit, suggested=suggested)
                candidate.fragments.add(*(fragments[i] for i in positions))
                existing[identity] = candidate
                if job.auto_import and auto_eligible(candidate):
                    accept_candidate(candidate)
            job.tables = tables
            pending_count = job.candidates.filter(status=Candidate.Status.PENDING).count()
            job.status = state.REVIEW if pending_count or not job.candidates.exists() else state.DONE
            job.error = "" if entries or job.candidates.exists() else (
                "未识别英文或题干列。请指定表头和列映射，或从左侧原文手工收录。" if tables else
                "未找到明确词条。可以切换正文发现，或从左侧原文手工收录。")
            job.save(update_fields=["status", "tables", "error", "updated_at"])
    except ParseError as exc:
        finish_error(job, now, str(exc))
    except (UnicodeError, ValueError, OSError):
        finish_error(job, now, "文件无法解析，请检查格式、编码或重新另存后重试。")
    except Exception:
        logger.warning("Import parsing failed (job %s).", job.pk)
        finish_error(job, now, "解析未能完成。请重试，或将原文件另存为文本后上传。")


def finish_error(job, started, reason):
    ImportJob.objects.filter(pk=job.pk, status=ImportJob.Status.PARSING, updated_at=started).update(
        status=ImportJob.Status.FAILED, error=reason, updated_at=timezone.now())


def restore_source_meaning(candidate, data):
    item = candidate.item
    if not (item and candidate.status in {Candidate.Status.ADDED, Candidate.Status.MERGED}
            and candidate.data.get("provenance") == "source" and not candidate.data.get("chinese")
            and item.provenance == "source" and not item.chinese and item.key == candidate.fingerprint
            and item.kind == data["kind"] and item.english == data["english"]):
        return
    source_ids = [fragment.pk for fragment in candidate.fragments.all()]
    if item.fragments.exclude(pk__in=source_ids).exists():
        return
    new_key = item_key(data)
    if Item.objects.filter(user_id=item.user_id, demo=item.demo, kind=item.kind, key=new_key).exclude(pk=item.pk).exists():
        return
    item.chinese, item.key = data["chinese"], new_key
    item.save(update_fields=["chinese", "key"])
    candidate.data["chinese"] = item.chinese
    candidate.save(update_fields=["data"])


def auto_eligible(candidate):
    data = candidate.data
    if not (candidate.explicit and not candidate.suggested and data["kind"] in Kind.values and candidate.fragments.exists()):
        return False
    if data["kind"] == Kind.QUESTION:
        prompt = data["english"]
        calculation = re.match(r"^\s*(?:求|计算|解方程|证明|(?:calculate|solve|compute|prove|evaluate)\b)", prompt, re.I)
        formula = (data["question_type"] != "translation" and not re.search(r"[A-Za-z]{2,}", prompt)
                   and re.search(r"[\d=+×÷√^]", prompt))
        if calculation or formula:
            return False
        if item_values(data)["draft"] or not data.get("answer") or not any(
            data["answer"] in fragment.text for fragment in candidate.fragments.all()
        ):
            return False
        if not any(label in " ".join(fragment.text for fragment in candidate.fragments.all())
                   for label in ("答案", "English", "填空", "翻译", "选择", "answer")):
            # A structured answer column is also direct document evidence.
            if not any(fragment.raw and data["answer"] in fragment.raw for fragment in candidate.fragments.all()):
                return False
    elif not data.get("chinese"):
        return False
    matching = Item.objects.filter(user=candidate.job.document.user, demo=candidate.job.document.demo, kind=data["kind"])
    peers = matching.filter(english__iexact=data["english"])
    if data["kind"] == Kind.QUESTION:
        return not peers.exclude(answer__iexact=data["answer"]).exists()
    return not peers.exclude(key=item_key(data)).exists()


def accept_candidate(candidate, conflicting_meanings=False):
    doc = candidate.job.document
    values = item_values(candidate.data)
    key = item_key(values)
    kind = values.pop("kind")
    library = Item.objects.filter(user=doc.user, demo=doc.demo, kind=kind)
    item = library.filter(key=key).first()
    peers = library.filter(english=values["english"])
    can_match_missing_meaning = kind in {Kind.WORD, Kind.PHRASE, Kind.SENTENCE}
    if not item and can_match_missing_meaning and not values["chinese"]:
        same_expression = list(peers[:2])
        if conflicting_meanings or len(same_expression) > 1:
            raise AmbiguousMeaning("这条英文已有多个义项。补充中文后可确定要合并到哪一个条目。")
        if same_expression:
            item = same_expression[0]
    if not item:
        alias = Candidate.objects.filter(job__document__user=doc.user, job__document__demo=doc.demo,
                                         fingerprint=key, data__kind=kind, item__isnull=False).select_related("item").first()
        item = alias.item if alias else None
    if not item and can_match_missing_meaning and values["chinese"] and not conflicting_meanings:
        blank_key = item_key(values | {"kind": kind, "chinese": ""})
        placeholder = library.filter(key=blank_key, chinese="").first()
        claimed = placeholder and placeholder.provenance != "source" and Candidate.objects.filter(
            item=placeholder, data__english=placeholder.english
        ).exclude(data__chinese="").exists()
        if placeholder and not claimed and not peers.exclude(pk=placeholder.pk).exists():
            item = placeholder
            if item.provenance == "source":
                item.chinese, item.key = values["chinese"], key
                item.save(update_fields=["chinese", "key"])
    created = item is None
    if created:
        item = Item.objects.create(user=doc.user, demo=doc.demo, kind=kind, key=key,
                                   **values, provenance=candidate.data.get("provenance", "source"))
    ItemSource.objects.bulk_create(
        [ItemSource(item=item, fragment_id=fragment.pk) for fragment in candidate.fragments.all()],
        ignore_conflicts=True)
    candidate.status = Candidate.Status.ADDED if created else Candidate.Status.MERGED
    candidate.item = item
    candidate.fingerprint = key
    candidate.save(update_fields=["status", "item", "fingerprint"])
    return item


def import_counts(job):
    return Counter(job.candidates.values_list("status", flat=True))
