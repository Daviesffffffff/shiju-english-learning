"""Generate examples and exercises for every point in the public grammar syllabus."""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "study.settings")

import django

django.setup()

from django.conf import settings
from django.test import override_settings

from desk.ai import AIError, ChatAdapter
from desk.grammar_content import TOPICS
from desk.grammar_expanded import validate_points
from desk.grammar_scope import POINTS

SYSTEM = """Write original American English grammar teaching for a Chinese learner.
Return JSON {"points":[...]} with EVERY supplied key, once only, without changing the key.
Each point: {"key":"...", "rule":"中文规则与使用条件", "pattern":"可套用的结构",
 "examples":[{"sentence":"English", "translation":"中文", "analysis":"逐句指出实际词语和句法、说明为什么用它"}],
 "practice":{"substitute":{"prompt":"中文指令和具体要换的词","answer":"English","analysis":"中文为什么这样说"},
             "transform":{"prompt":"中文指令并包含要变换的英文原句","answer":"English","analysis":"中文指出改变了哪几个地方"},
             "speak":{"prompt":"中文实际场景及要表达的确切意思","answer":"English","analysis":"中文说明关键词和结构"}},
 "mistake":{"wrong":"English","correction":"English","analysis":"中文说明语法错误，或注明语境、语体、用意不合之处"}}.
Stay on this point, while covering EVERY form, contrast, and condition named in its title. Each named form needs a
worked English example with a faithful Chinese translation and explanation. Use 2 to 5 worked examples; use more
examples when necessary, and use a short two-sentence exchange if that teaches a pair of forms. Do not skip a form
just because another point in the chapter is similar. For pronoun lists include each named pronoun in the examples.
Use different sentences in every worked example and each of the three exercises. Vary subjects, contexts, or lexical
content. Substitution specifies the required replacement. Transformation contrasts a relevant construction, changing
such things as polarity, number, tense, or clause form while preserving the intended facts. Speaking is an authentic
everyday or study use and gives a precise Chinese target. An answer must satisfy the prompt and use the point's target.
If a form is grammatical elsewhere, state the intended context explicitly in the error explanation; do not invent absolute
rules. Elementary examples use short, simple language. College examples connect with reading and natural discussion.
Do not quote textbooks or exams. No Markdown. Think through correctness before returning the JSON."""

VARIATIONS_SYSTEM = """For each worked English grammar example, write a NEW Chinese-to-English exercise that directly
reuses the specific grammar construction or contrast demonstrated in that example. This is an exercise paired with
one example, not general practice for the chapter. Preserve the contrast, tense, polarity, pronoun group or clause
form being taught, as appropriate. Switch the situation and vocabulary to create a natural new sentence or short
exchange. Use clear Chinese specifying the exact meaning to express, without giving the English answer. Give a
natural English answer that matches the prompt and a brief Chinese analysis explaining the actual word choices.
Avoid the worked examples, the three existing answers supplied for that point, and the other new answers in that point.
Return JSON {"points":[{"key":"same exact key","variations":[{"number":1,"prompt":"中文","answer":"English","analysis":"中文"}]}]}
with one variation per supplied numbered example. Copy the keys and example numbers exactly. No markdown."""


def variation_request(row):
    return {
        "key": row["key"], "focus": row["title"], "rule": row["rule"],
        "examples": [{"number": i, "sentence": ex["sentence"], "analysis": ex["analysis"]}
                     for i, ex in enumerate(row["examples"], 1)],
        "avoid_answers": [exercise["answer"] for exercise in row["practice"].values()],
    }


def merge_variations(records, originals, keys):
    if not isinstance(records, list) or len(records) != len(keys):
        raise ValueError("Return one entry for every point.")
    merged = []
    for record in records:
        key = record.get("key") if isinstance(record, dict) else None
        if not isinstance(key, str) or key not in keys:
            raise ValueError("A point key does not match the request.")
        row = originals[key]
        variations = record.get("variations")
        if not isinstance(variations, list) or len(variations) != len(row["examples"]):
            raise ValueError(f"{key} must have one variation per worked example.")
        by_number = {entry["number"]: entry for entry in variations}
        if set(by_number) != set(range(1, len(variations) + 1)):
            raise ValueError(f"{key} has incorrect example numbers.")
        examples = [example | {"variation": by_number[i]} for i, example in enumerate(row["examples"], 1)]
        merged.append(row | {"examples": examples})
    return validate_points(merged, keys, require_variations=True)


def generate(adapter, keys, originals):
    if originals is None:
        points = []
        for key in keys:
            point = POINTS[key]
            topic = TOPICS[point.chapter]
            points.append({"key": key, "level": topic.level, "chapter": topic.title, "required_coverage": point.title})
        system = SYSTEM
        tokens = len(keys) * 1700
    else:
        points = [variation_request(originals[key]) for key in keys]
        system = VARIATIONS_SYSTEM
        tokens = len(keys) * 950
    reason = ""
    for _ in range(2):
        try:
            result = adapter.request(system, {"points": points, "previous_validation_error": reason}, max_tokens=tokens)
            if originals is not None:
                return merge_variations(result.get("points"), originals, keys)
            return validate_points(result.get("points"), keys)
        except (ValueError, KeyError, TypeError, AIError) as exc:
            reason = str(exc)
    if len(keys) > 1:
        middle = len(keys) // 2
        return generate(adapter, keys[:middle], originals) + generate(adapter, keys[middle:], originals)
    raise ValueError(f"{keys[0]}: {reason}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 21), default=12)
    parser.add_argument("--source", type=Path, help="Pair each example in a base or reviewed course with its own exercise.")
    args = parser.parse_args()
    adapter = ChatAdapter("deepseek")
    if not adapter.provider.ready:
        parser.error("DeepSeek is not configured.")
    provider, model = adapter.provider.key, adapter.provider.model
    destination = args.output.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    originals = None
    target_keys = list(POINTS)
    if args.source:
        if args.source.resolve() == destination:
            parser.error("Source and output must be separate files.")
        source = json.loads(args.source.read_text(encoding="utf-8"))
        if (source.get("provider"), source.get("model")) != (provider, model):
            parser.error("Use the same provider and model for the course and its paired exercises.")
        allowed = {record["key"] for record in source["points"]}
        target_keys = [key for key in POINTS if key in allowed]
        originals = {record["key"]: record for record in validate_points(source["points"], target_keys)}
    collected = {}
    if destination.exists():
        previous = json.loads(destination.read_text(encoding="utf-8"))
        if (previous.get("provider"), previous.get("model")) != (provider, model):
            parser.error("Use a separate output path after changing models.")
        existing = previous["points"]
        keys = [record["key"] for record in existing]
        if any(key not in POINTS for key in keys):
            parser.error("The saved content uses a different syllabus.")
        for record in validate_points(existing, keys, require_variations=originals is not None):
            key = record["key"]
            if originals is not None:
                base_examples = [{name: example[name] for name in ("sentence", "translation", "analysis")}
                                 for example in record["examples"]]
                if originals.get(key) != record | {"examples": base_examples}:
                    continue
            collected[key] = record

    def save():
        data = {"provider": provider, "model": model, "points": [collected[key] for key in POINTS if key in collected]}
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        temporary.replace(destination)

    remaining = [key for key in target_keys if key not in collected]
    batch_size = 5 if originals is None else 7
    batches = [remaining[index:index + batch_size] for index in range(0, len(remaining), batch_size)]
    with override_settings(AI_TIMEOUT=max(105, settings.AI_TIMEOUT)):
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            jobs = [pool.submit(generate, adapter, keys, originals) for keys in batches]
            next_report = len(collected) + 30
            for job in as_completed(jobs):
                try:
                    collected.update((record["key"], record) for record in job.result())
                    save()
                    if len(collected) >= next_report or len(collected) == len(target_keys):
                        print(f"DeepSeek: {len(collected)}/{len(target_keys)} knowledge points verified.", flush=True)
                        next_report = len(collected) + 30
                except ValueError as exc:
                    print(str(exc), file=sys.stderr, flush=True)
    if len(collected) < len(target_keys):
        raise SystemExit(f"{len(target_keys) - len(collected)} points need another attempt. Verified points were saved.")
    print(f"Saved {len(collected)} knowledge points to {destination}.", flush=True)


if __name__ == "__main__":
    main()
