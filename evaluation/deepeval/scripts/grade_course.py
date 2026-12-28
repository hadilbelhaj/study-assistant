"""Isolated Groq worker for the validated, complete local v1 run."""

import argparse
import sys
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def grade(judge, folder, inputs, digest, *, resume_interrupted=False):
    from evaluation.deepeval.comparison import STEPS, THRESHOLD, run_metrics

    fixed = {
        "course_v1": digest,
        "case_ids": [c["id"] for c in inputs],
        "judge": judge.get_model_name(),
        "deepeval": version("deepeval"),
        "threshold": THRESHOLD,
        "steps": STEPS,
        "config": judge.config.model_dump(exclude={"max_requests"}),
    }
    return run_metrics(
        judge, folder / "groq.json", fixed, inputs, resume_interrupted=resume_interrupted
    )


def course_config(requests):
    from evaluation.deepeval.comparison import config
    from evaluation.deepeval.judges.config import JudgeConfig

    # The transport reserves a token per serialized byte plus the entire output.
    # Isolate each full-context call in its own minute instead of trimming passages.
    settings = config("groq", requests).model_dump()
    settings.update(requests_per_minute=1, tokens_per_minute=32000, max_output_tokens=2048)
    return JudgeConfig(**settings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="v1-benchmark")
    parser.add_argument("--confirmed-free", action="store_true", required=True)
    parser.add_argument("--allow-course-upload", action="store_true", required=True)
    parser.add_argument("--requests", type=int, required=True)
    parser.add_argument("--resume-interrupted", action="store_true")
    args = parser.parse_args()
    if Path(sys.prefix).resolve() != (ROOT / ".venv-eval").resolve() or not sys.flags.isolated:
        parser.error("Run through the benchmark launcher.")
    sys.path.insert(0, str(ROOT))
    from evaluation.deepeval.benchmark import approved, judge_cases, read_run, run_folder
    from evaluation.deepeval.comparison import ComparisonJudge, JudgeError

    cases = approved()
    folder = run_folder(args.run)
    _, rows, digest = read_run(folder, cases)
    inputs = judge_cases(cases, rows)
    try:
        with ComparisonJudge(
            course_config(args.requests), confirmed_free=args.confirmed_free
        ) as judge:
            complete = grade(
                judge, folder, inputs, digest, resume_interrupted=args.resume_interrupted
            )
            print(f"Session requests: {judge.report()['requests']}", flush=True)
            return 0 if complete else 2
    except JudgeError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
