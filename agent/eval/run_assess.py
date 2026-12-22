"""Run the ASSESS step on the prompts in eval/prompts/*.json against a real model and score the answers.

(Dòng đầu giữ tiếng Anh vì argparse dùng nó làm mô tả CLI.)

    cd agent && OPENAI_API_KEY=sk-... python -m eval.run_assess [--model gpt-4o-mini] [--out report.json]

Mỗi case có dạng {"prompt", "form_actor_types"?, "expect": {...}}. Các kỳ vọng có thể có:
valid, actor, situation (trích nguyên văn, không phân biệt hoa thường), behaviours_any (ít nhất một trong số đó),
missing, questions (true: có ít nhất một câu hỏi), unsupported_contains, unsupported_any,
fixed (các giá trị mọi case phải giữ), not_fixed (các chiều phải để mở), objective_contains, requirement_ref.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from app.llm.client import LLMCallError, OpenAILLM
from app.llm.planner import PlanResult, assess

PROMPTS = Path(__file__).parent / "prompts"
EXPECTATIONS = {"valid", "actor", "situation", "behaviours_any", "missing", "questions", "unsupported_contains",
                "unsupported_any", "fixed", "not_fixed", "objective_contains", "requirement_ref"}


def lower(text: str | None) -> str:
    return (text or "").lower()


def score(expect: dict[str, Any], prompt: str, verdict, problems: list[str]) -> list[str]:
    """Những chỗ câu trả lời sai; trả về [] khi đạt mọi kỳ vọng."""
    if verdict is None:
        return [f"no valid assessment: {problems}"]
    answer, rejection = verdict
    wrong = []
    if "valid" in expect and (rejection is None) != expect["valid"]:
        wrong.append(f"valid={rejection is None} (rejection: {rejection.reason if rejection else None})")
    for name, quote in (("actor", answer.actor_quote), ("situation", answer.situation_quote)):
        if name in expect and lower(expect[name]) != lower(quote):
            wrong.append(f"{name}_quote={quote!r}, want {expect[name]!r}")
    if "behaviours_any" in expect and not set(expect["behaviours_any"]) & set(answer.situation_behaviours):
        wrong.append(f"behaviours={answer.situation_behaviours}, want one of {expect['behaviours_any']}")
    if "missing" in expect and sorted(rejection.missing if rejection else []) != sorted(expect["missing"]):
        wrong.append(f"missing={rejection.missing if rejection else []}, want {expect['missing']}")
    if expect.get("questions") and not answer.questions:
        wrong.append("no questions")
    if "unsupported_contains" in expect and lower(expect["unsupported_contains"]) not in lower(answer.unsupported):
        wrong.append(f"unsupported={answer.unsupported!r}, want it to name {expect['unsupported_contains']!r}")
    if expect.get("unsupported_any") and not answer.unsupported:
        wrong.append("unsupported=None")
    fixed = answer.fixed(prompt)
    for name, value in (expect.get("fixed") or {}).items():
        got = fixed.get(name)
        if (sorted(got or []) != sorted(value)) if name == "weather" else got != value:
            wrong.append(f"fixed {name}={got!r}, want {value!r}")
    for name in expect.get("not_fixed") or []:
        if name in fixed:
            wrong.append(f"fixed {name}={fixed[name]!r}, want it open")
    if "objective_contains" in expect and lower(expect["objective_contains"]) not in lower(answer.objective_quote):
        wrong.append(f"objective_quote={answer.objective_quote!r}")
    if "requirement_ref" in expect and answer.requirement_ref != expect["requirement_ref"]:
        wrong.append(f"requirement_ref={answer.requirement_ref!r}")
    return wrong


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="gpt-4o-mini")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        llm = OpenAILLM(model_name=args.model, api_key=os.environ.get("OPENAI_API_KEY"))
    except LLMCallError as exc:
        print(exc)
        return 2
    report: dict[str, Any] = {"model": args.model, "categories": {}, "tokens": 0}
    passed = total = 0
    for path in sorted(PROMPTS.glob("*.json")):
        rows = []
        for case in json.loads(path.read_text(encoding="utf-8")):
            result = PlanResult()
            try:
                verdict, problems = assess(llm, case["prompt"], case.get("form_actor_types", []), result, "eval")
                wrong = score(case["expect"], case["prompt"], verdict, problems)
            except LLMCallError as exc:
                wrong = [f"{exc.code}: {exc}"]
            report["tokens"] += result.usage["total_tokens"]
            rows.append({"prompt": case["prompt"], "ok": not wrong, "wrong": wrong})
            passed, total = passed + (not wrong), total + 1
            print(f"{'PASS' if not wrong else 'FAIL'}  [{path.stem}] {case['prompt']}" + "".join(f"\n      - {w}" for w in wrong))
        report["categories"][path.stem] = rows
    report["passed"], report["total"] = passed, total
    print(f"\n{args.model}: {passed}/{total} passed · {report['tokens']} tokens")
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
