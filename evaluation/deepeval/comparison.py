"""Shared metric runner and the frozen seven-example synthetic comparison."""

import hashlib
import json
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import monotonic, sleep

from .judges.config import JudgeConfig, JudgeError
from .judges.runtime import Judge

# isort: split
# Load the isolated runtime before DeepEval.
from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, GEval
from deepeval.test_case import LLMTestCase, SingleTurnParams

FOLDER = Path(__file__).resolve().parent / "results/judge-comparison-v1c"
DATA = Path(__file__).resolve().parent / "datasets/synthetic_v1.json"
DIGEST = "9cc53495d1b401eb5b2ccd519b79bd5e2b3e4413e3175ffc6a1cca41d86ce516"
CALLS = {"faithfulness": 3, "relevancy": 2, "correctness": 1}
THRESHOLD = 0.8
STEPS = [
    "Use only the expected output as the factual reference for this input. "
    "Accept equivalent paraphrases, units, and French or English wording.",
    "Check all required parts of the input against the actual output. "
    "Ignore writing style and whether the reference was available during generation.",
    "Score 10 for complete and correct. Give proportional partial credit for missing "
    "parts. A wrong quantity or a missing required part caps the score at 5. "
    "Score 0 for a wholly wrong answer or an answer that ignores the question.",
]


def examples() -> list[dict]:
    text = DATA.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != DIGEST:
        raise JudgeError("Synthetic fixture changed. Review and version it before sending.")
    return json.loads(text)


def measure(judge: Judge, case: dict, name: str) -> dict:
    test = LLMTestCase(
        **{k: case[k] for k in ("input", "actual_output", "expected_output", "retrieval_context")}
    )
    common = dict(model=judge, threshold=THRESHOLD, async_mode=False)
    if name == "correctness":
        metric = GEval(
            name="Academic correctness",
            evaluation_steps=list(STEPS),
            evaluation_params=[
                SingleTurnParams.INPUT,
                SingleTurnParams.ACTUAL_OUTPUT,
                SingleTurnParams.EXPECTED_OUTPUT,
            ],
            **common,
        )
    else:
        common.update(eval_mode="llm", include_reason=False)
        metric = (
            FaithfulnessMetric(penalize_ambiguous_claims=True, **common)
            if name == "faithfulness"
            else AnswerRelevancyMetric(**common)
        )
    metric.measure(test, _show_indicator=False)
    score = metric.score
    if score is None or not 0 <= score <= 1:
        raise JudgeError("Score missing or outside [0, 1].")
    if name == "correctness":
        if not metric.reason or not metric.reason.strip():
            raise JudgeError("Missing correctness explanation.")
        details = {"reason": metric.reason}
    else:
        # DeepEval otherwise awards a perfect score to an empty verdict list.
        items = metric.claims if name == "faithfulness" else metric.statements
        if not items or len(items) != len(metric.verdicts) or not all(s.strip() for s in items):
            raise JudgeError("Invalid extraction or verdict count.")
        if name == "faithfulness" and not any(s.strip() for s in metric.truths):
            raise JudgeError("Missing evidence extraction.")
        details = {
            "items": items,
            "verdicts": [v.model_dump(mode="json") for v in metric.verdicts],
        }
        if name == "faithfulness":
            details["truths"] = metric.truths
    if "expected_pass" in case:
        expected = case["expected_pass"][name]
        details.update(expected_pass=expected, agrees=(score >= THRESHOLD) == expected)
    return {"score": score, "pass": score >= THRESHOLD, **details}


def save(path: Path, data: dict):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    # Windows viewers or antivirus may briefly hold the old file open.
    for delay in (0.1, 0.2, 0.4, 0.8, 1.6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            sleep(delay)
    temp.replace(path)


class ComparisonJudge(Judge):
    """Reuse successful subcalls of the very same metric on resume."""

    def generate(self, prompt, schema=None):
        if schema is None:
            raise JudgeError("The comparison requires structured outputs.")
        key = hashlib.sha256(
            f"{schema.__module__}.{schema.__name__}\n{prompt}".encode()
        ).hexdigest()
        if key in self.partial:
            return schema.model_validate(self.partial[key])
        item = super().generate(prompt, schema)
        self.partial[key] = item.model_dump(mode="json")
        self.checkpoint()
        return item


def run(judge: ComparisonJudge, folder: Path = FOLDER) -> bool:
    cases = examples()
    folder.mkdir(parents=True, exist_ok=True)
    # Preserve the historical Gemini 3.8 attempts in gemini.json.
    filename = judge.profile.model if judge.config.provider == "gemini" else "groq"
    path = folder / f"{filename}.json"
    fixed = {
        "judge": judge.get_model_name(),
        "fixture_sha256": DIGEST,
        "deepeval": version("deepeval"),
        "threshold": THRESHOLD,
        "steps": STEPS,
        "config": judge.config.model_dump(exclude={"max_requests"}),
    }
    return run_metrics(judge, path, fixed, cases)


def run_metrics(judge, path, fixed, cases, *, resume_interrupted=False) -> bool:
    """Checkpoint individual metric calls. The caller fingerprints the input set."""
    state = {"experiment": fixed, "sessions": [], "results": []}
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["experiment"] != fixed:
            raise JudgeError("Checkpoint settings differ. Cannot mix experiments.")
    rows = state["results"]
    done = {(r["id"], r["metric"]) for r in rows if "score" in r}
    pending = [(c, n) for c in cases for n in CALLS if (c["id"], n) not in done]
    if not pending:
        print("Complete. No requests needed.")
        return True
    if state.get("in_flight"):
        if not resume_interrupted:
            raise JudgeError("Interrupted request. Check provider usage before resuming.")
        rows.append({**state.pop("in_flight"), "error": "Interrupted, usage unknown."})
        save(path, state)
    if "course_v1" in fixed:
        # Finish unseen metrics before retrying a previously failed extraction.
        failed = {(r["id"], r["metric"]) for r in rows if "error" in r}
        pending.sort(key=lambda pair: (pair[0]["id"], pair[1]) in failed)
    session = {"started": datetime.now(UTC).isoformat(), "max_requests": judge.config.max_requests}
    state["sessions"].append(session)
    errors = 0
    for case, name in pending:
        before = judge.report()["requests"]
        partial = state.setdefault("partial", {}).setdefault(f"{case['id']}/{name}", {})
        required = max(1, CALLS[name] - len(partial))
        if before + required > judge.config.max_requests:
            print("Request cap reached. Preserving completed scores.")
            return False
        row = {"id": case["id"], "metric": name, "session": len(state["sessions"])}
        state["in_flight"] = row
        judge.partial = partial
        judge.checkpoint = lambda: save(path, state)
        save(path, state)
        start = monotonic()
        try:
            row.update(measure(judge, case, name))
        except JudgeError as exc:
            row["error"] = str(exc)
        except Exception as exc:
            row["error"] = f"Metric failed ({type(exc).__name__})."
        row["wall_seconds"] = round(monotonic() - start, 3)
        attempts = judge.report()["attempts"][before:]
        row["attempts"] = attempts
        row["api_seconds"] = round(sum(a["elapsed"] for a in attempts), 3)
        rows.append(row)
        if "score" in row or len(partial) >= CALLS[name]:
            # A complete but invalid verdict set cannot improve from cache.
            del state["partial"][f"{case['id']}/{name}"]
        del state["in_flight"]
        save(path, state)
        print(
            judge.config.provider,
            case["id"],
            name,
            row.get("score", row.get("error")),
            f"({before + len(attempts)}/{judge.config.max_requests} session requests)",
            flush=True,
        )
        if "error" in row:
            # Keep an isolated malformed output ungraded. Never repeat a failed
            # call automatically. Stop on API errors or repeated bad output.
            errors += 1
            if errors >= 2 or not attempts or any(a["status"] != 200 for a in attempts):
                return False
    return errors == 0


def config(provider: str, requests: int) -> JudgeConfig:
    if not 1 <= requests <= 42:
        raise JudgeError("Choose a confirmed request allowance from 1 to 42.")
    return JudgeConfig(
        provider=provider,
        max_requests=requests,
        max_retries=0,
        timeout_seconds=90,
        requests_per_minute=5 if provider == "gemini" else 8,
        tokens_per_minute=7500,
        max_tokens=65000,
        max_output_tokens=1024,
    )
