"""Scores an import provider on the benchmark (public synthetic set, or your private set).

    cd backend
    uv run python ../eval/import_eval/score.py rules                 # offline baseline, pasted text only
    uv run python ../eval/import_eval/score.py replay                # recorded model answers (no tokens, CI)
    STUDYFLOW_GEMINI_API_KEY=... uv run python ../eval/import_eval/score.py gemini --record
    uv run python ../eval/import_eval/score.py openai --base-url http://localhost:11434/v1 --model qwen2.5vl:7b

``--data private`` reads ``eval/import_eval/data/private`` (git-ignored) with the same manifest format,
for real screenshots that must not be published.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path

from studyflow.ai.images import clean_image
from studyflow.ai.pricing import estimate_cost
from studyflow.ai.prompts import PROMPT_VERSION, SYSTEM, user_prompt
from studyflow.ai.providers import (
    GeminiProvider,
    OpenAICompatibleProvider,
    ProviderError,
    ReplayProvider,
    record,
)
from studyflow.ai.rule_based import RuleBasedProvider
from studyflow.ai.schema import Extraction, normalize_code, response_schema

HERE = Path(__file__).parent
RECORDINGS = HERE / "recordings"
TODAY = date(2026, 11, 20)


def norm_title(title: str) -> set[str]:
    title = re.sub(r"(?i)^\s*(chapter|unit|module|lesson)\s*\d+\s*[:.\-]?\s*", "", title)
    title = re.sub(r"\(part \d+\)", "", title.lower())
    return {w for w in re.findall(r"[a-z0-9à-ỹ]+", title) if w not in {"and", "the", "of", "to", "a", "with"}}


def f1(tp: int, n_pred: int, n_true: int) -> float:
    if n_pred == 0 and n_true == 0:
        return 1.0
    precision = tp / n_pred if n_pred else 0.0
    recall = tp / n_true if n_true else 0.0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def match_titles(pred: list[str], true: list[str]) -> int:
    used: set[int] = set()
    tp = 0
    for p in pred:
        pw = norm_title(p)
        best, best_j = 0.0, -1
        for j, t in enumerate(true):
            if j in used:
                continue
            tw = norm_title(t)
            score = len(pw & tw) / len(pw | tw) if pw | tw else 0.0
            if score > best:
                best, best_j = score, j
        if best >= 0.6:
            used.add(best_j)
            tp += 1
    return tp


def score(truth: dict, pred: Extraction) -> dict[str, float]:
    out: dict[str, float] = {
        "doc_type": float(pred.document_type == truth["document_type"]),
        "personal_data": float(pred.contains_personal_data == truth["contains_personal_data"]),
    }
    pred_courses = {normalize_code(c.code): c for c in pred.courses}
    codes = chapters_f1 = assess_f1 = hours = dates = 0.0
    n_hours = n_dates = 0
    for t in truth["courses"]:
        p = pred_courses.get(t["code"])
        if p is None:
            continue
        codes += 1
        if t.get("self_study_hours"):
            n_hours += 1
            hours += float(p.self_study_hours is not None and abs(p.self_study_hours - t["self_study_hours"]) <= 0.5)
        true_titles = [c["title"] for c in t["chapters"]]
        chapters_f1 += f1(match_titles([c.title for c in p.chapters], true_titles), len(p.chapters), len(true_titles))
        true_a = {(a["kind"], a.get("weight_percent"), a.get("date")) for a in t["assessments"]}
        pred_a = {(a.kind.value, a.weight_percent, a.date.isoformat() if a.date else None) for a in p.assessments}
        assess_f1 += f1(len(true_a & pred_a), len(pred_a), len(true_a))
        for a in t["assessments"]:
            if a.get("date"):
                n_dates += 1
                dates += float(any(x.date and x.date.isoformat() == a["date"] and x.kind.value == a["kind"]
                                   for x in p.assessments))
    n = len(truth["courses"])
    out["course_codes"] = codes / n
    out["chapters_f1"] = chapters_f1 / n
    out["assessments_f1"] = assess_f1 / n
    if n_hours:
        out["self_study_hours"] = hours / n_hours
    if n_dates:
        out["exam_dates"] = dates / n_dates
    return out


def make_provider(args: argparse.Namespace):  # type: ignore[no-untyped-def]
    if args.provider == "rules":
        return RuleBasedProvider()
    if args.provider == "replay":
        return ReplayProvider(RECORDINGS, PROMPT_VERSION)
    if args.provider == "gemini":
        key = os.environ.get("STUDYFLOW_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not key:
            sys.exit("Set STUDYFLOW_GEMINI_API_KEY (a free AI Studio key works).")
        return GeminiProvider(key, args.model or "gemini-flash-latest", timeout=120)
    if args.provider == "openai":
        key = os.environ.get("STUDYFLOW_OPENAI_API_KEY")
        return OpenAICompatibleProvider(args.base_url, key, args.model or "qwen2.5vl:7b", timeout=300)
    sys.exit(f"unknown provider {args.provider}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=["rules", "replay", "gemini", "openai"])
    parser.add_argument("--data", default="public")
    parser.add_argument("--model")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--record", action="store_true", help="save live answers for replay")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between calls (free-tier rate limits)")
    args = parser.parse_args()

    root = HERE / "data" / args.data
    manifest = json.loads((root / "manifest.json").read_text())
    if args.limit:
        manifest = manifest[: args.limit]
    provider = make_provider(args)
    rows = []
    for item in manifest:
        images = [clean_image((root / name).read_bytes(), 10_000_000) for name in item["images"]]
        text = (root / item["text"]).read_text() if item.get("text") else None
        if args.provider == "rules" and images:
            continue
        truth = json.loads((root / item["truth"]).read_text())
        started = time.perf_counter()
        try:
            result = provider.complete(system=SYSTEM, prompt=user_prompt(TODAY, date(2026, 9, 7), date(2026, 12, 20), []),
                                       images=images, text=text, schema=response_schema())
            pred = Extraction.model_validate(json.loads(result.text))
            ok = 1.0
        except (ProviderError, ValueError) as exc:
            print(f"  {item['id']}: {exc}")
            rows.append({"id": item["id"], "kind": item["kind"], "valid_json": 0.0})
            continue
        if args.record and args.provider in ("gemini", "openai"):
            record(RECORDINGS, PROMPT_VERSION, images, text, result)
        metrics = score(truth, pred)
        metrics.update({"valid_json": ok, "latency_s": time.perf_counter() - started,
                        "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                        "cost_usd": estimate_cost(result.model, result.input_tokens, result.output_tokens,
                                                  provider.name)})
        rows.append({"id": item["id"], "kind": item["kind"], "model": result.model, **metrics})
        print(f"  {item['id']:<32} " + " ".join(f"{k}={v:.2f}" for k, v in metrics.items()
                                                if k not in ("input_tokens", "output_tokens")))
        if args.pause:
            time.sleep(args.pause)

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    name = f"{args.data}-{args.provider}{('-' + args.model.replace(':', '_').replace('/', '_')) if args.model else ''}"
    (out / f"{name}.json").write_text(json.dumps(rows, indent=2))
    summary = summarise(rows)
    (out / f"{name}.md").write_text(summary)
    print(summary)


def summarise(rows: list[dict]) -> str:
    kinds = sorted({r["kind"] for r in rows})
    metrics = ["valid_json", "doc_type", "course_codes", "self_study_hours", "chapters_f1", "assessments_f1",
               "exam_dates", "personal_data", "latency_s", "input_tokens", "output_tokens", "cost_usd"]
    lines = ["| input | n | " + " | ".join(metrics) + " |", "|---|---:|" + "---:|" * len(metrics)]
    for kind in kinds:
        mine = [r for r in rows if r["kind"] == kind]
        cells = []
        for m in metrics:
            values = [r[m] for r in mine if m in r]
            if not values:
                cells.append("–")
            elif m in ("latency_s",):
                cells.append(f"{statistics.median(values):.1f}")
            elif m in ("input_tokens", "output_tokens"):
                cells.append(f"{statistics.fmean(values):.0f}")
            elif m == "cost_usd":
                cells.append(f"${statistics.fmean(values):.4f}")
            else:
                cells.append(f"{100 * statistics.fmean(values):.0f} %")
        lines.append(f"| {kind} | {len(mine)} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
