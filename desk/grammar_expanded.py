import re

from .grammar_scope import POINTS

CHINESE = re.compile(r"[\u3400-\u9fff]")
ENGLISH = re.compile(r"[A-Za-z]")
TASKS = (("substitute", "换词造句"), ("transform", "变换句型"), ("speak", "情境开口"))


def clean_text(record, field, language, limit=520):
    value = record.get(field)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError(f"{field} 缺失或长度无效")
    value = " ".join(value.split())
    if language == "zh" and not CHINESE.search(value):
        raise ValueError(f"{field} 需要中文解释")
    if language == "en" and (CHINESE.search(value) or not ENGLISH.search(value)):
        raise ValueError(f"{field} 需要英文表达")
    return value


def clean_fields(record, english=(), chinese=()):
    if not isinstance(record, dict):
        raise ValueError("需要 JSON 对象")
    return {name: clean_text(record, name, "en") for name in english} | {
        name: clean_text(record, name, "zh") for name in chinese
    }


def validate_point(point, record, require_variations):
    if record.get("title", point.title) != point.title:
        raise ValueError("保存的知识点标题与课程大纲不一致")
    clean = {
        "key": point.key, "title": point.title,
        "rule": clean_text(record, "rule", "zh", 600),
        "pattern": clean_text(record, "pattern", "any", 220),
    }
    examples = record.get("examples")
    if not isinstance(examples, list) or not 2 <= len(examples) <= 5:
        raise ValueError("每个知识点需要 2 至 5 条逐句讲解的例句")
    clean["examples"] = []
    for example in examples:
        cleaned_example = clean_fields(example, ("sentence",), ("translation", "analysis"))
        if require_variations or "variation" in example:
            cleaned_example["variation"] = clean_fields(example.get("variation"), ("answer",), ("prompt", "analysis"))
        clean["examples"].append(cleaned_example)
    practice = record.get("practice")
    if not isinstance(practice, dict) or set(practice) != {key for key, _ in TASKS}:
        raise ValueError("需要换词、变换句型和情境口语三类练习")
    clean["practice"] = {
        kind: clean_fields(practice[kind], ("answer",), ("prompt", "analysis")) for kind, _ in TASKS
    }
    clean["mistake"] = clean_fields(record.get("mistake"), ("wrong", "correction"), ("analysis",))
    if clean["mistake"]["wrong"] == clean["mistake"]["correction"]:
        raise ValueError("易错写法和改正句相同")
    sentences = [example["sentence"] for example in clean["examples"]]
    answers = [exercise["answer"] for exercise in clean["practice"].values()]
    answers.extend(example["variation"]["answer"] for example in clean["examples"] if "variation" in example)
    if len(set(sentences + answers)) != len(sentences + answers):
        raise ValueError("示范例句及练习答案需要使用不同句子")
    return clean


def validate_points(records, expected, *, require_variations=False):
    expected = tuple(expected)
    allowed = set(expected)
    if not isinstance(records, list) or len(records) != len(expected):
        raise ValueError(f"预计收到 {len(expected)} 个知识点")
    validated = {}
    for record in records:
        key = record.get("key") if isinstance(record, dict) else None
        if not isinstance(key, str) or key not in allowed or key in validated:
            raise ValueError("生成的知识点编号重复或与大纲不一致")
        try:
            validated[key] = validate_point(POINTS[key], record, require_variations)
        except ValueError as exc:
            raise ValueError(f"{key}：{exc}") from exc
    return [validated[key] for key in expected]
