"""Request the public grammar syllabus from the configured provider and save reviewable JSON."""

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
from desk.grammar_content import FIELDS, LEVELS, SYLLABUS, validate_lessons

SYSTEM = """Create original American English grammar study lessons for a Chinese learner.
Return one JSON object with a lessons array. Each item has key and the exact string fields listed in the request.
Follow each topic's focus and its level: primary uses simple daily words, middle uses familiar study and daily contexts,
high uses authentic complex sentences, college uses CET-6-oriented reading and natural discussion or presentation speech.
pattern is a reusable short formula. rule is a clear Chinese rule that avoids false absolute claims.
reading is one natural English sentence illustrating this topic; translation is its Chinese translation.
reading_question asks a concrete reading question in Chinese about grammar or meaning in that sentence.
analysis answers this question in Chinese and explains how the target form changes meaning or structure.
speaking_prompt gives a brief practical situation and the exact Chinese meaning to express aloud.
speaking_answer is a natural standalone English answer using the target form.
variation_prompt gives a different Chinese sentence to say using the same grammar.
variation_answer is a different English answer that matches it. Use three distinct reading and speaking examples.
mistake is a typical English error specifically on this topic; correction fixes that error with the same meaning.
mistake_reason explains the contrast in Chinese. Make sure the error is genuinely inappropriate in that context.
Use plain text, original examples, no markdown or test material quotations. Each lesson is self-contained.
Keep the content concise. Keep field names unchanged and copy topic keys exactly."""


def generate(adapter, batch):
    keys = [topic.key for topic in batch]
    data = {
        "topics": [{"key": topic.key, "level": topic.level, "title": topic.title, "focus": topic.focus} for topic in batch],
        "fields_with_max_characters": FIELDS,
        "fields_language": "Chinese for explanations and prompts; English for sentences and pattern",
    }
    reason = ""
    for _ in range(2):
        try:
            result = adapter.request(SYSTEM, data, max_tokens=4600)
            return validate_lessons(result.get("lessons"), keys)
        except (AIError, ValueError) as exc:
            reason = str(exc)
    raise ValueError(f"{keys[0]}: {reason}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--provider", default="deepseek")
    args = parser.parse_args()
    adapter = ChatAdapter(args.provider)
    if not adapter.provider.ready:
        parser.error("The selected AI provider is not configured.")
    keys = [topic.key for topic in SYLLABUS]
    destination = args.output.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    collected = {}
    if destination.exists():
        previous = json.loads(destination.read_text(encoding="utf-8"))
        if (previous.get("provider"), previous.get("model")) != (adapter.provider.key, adapter.provider.model):
            parser.error("Use a separate output path when changing the provider or model.")
        existing = previous["lessons"]
        previous_keys = [record["key"] for record in existing]
        if any(key not in keys for key in previous_keys):
            parser.error("The saved content uses a different syllabus.")
        collected = {record["key"]: record for record in validate_lessons(existing, previous_keys)}

    def save():
        body = {"provider": adapter.provider.key, "model": adapter.provider.model,
                "lessons": [collected[key] for key in keys if key in collected]}
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination)

    remaining = [topic for topic in SYLLABUS if topic.key not in collected]
    chunks = [remaining[index:index + 6] for index in range(0, len(remaining), 6)]
    failures = []
    with override_settings(AI_TIMEOUT=max(75, settings.AI_TIMEOUT)):
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {pool.submit(generate, adapter, chunk): chunk for chunk in chunks}
            for job in as_completed(jobs):
                try:
                    for record in job.result():
                        collected[record["key"]] = record
                    save()
                    print(f"Validated {len(collected)}/{len(keys)} lessons via {adapter.provider.label}.", flush=True)
                except ValueError as exc:
                    failures.append(str(exc))
                    print(str(exc), file=sys.stderr, flush=True)
    if failures:
        raise SystemExit(f"{len(keys) - len(collected)} lessons need another attempt. Validated lessons have been saved.")
    result = validate_lessons(list(collected.values()), keys)
    print(f"{len(result)} complete lessons across {len(LEVELS)} stages saved to {destination}.")


if __name__ == "__main__":
    main()
