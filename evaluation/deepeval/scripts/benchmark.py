"""Collect the frozen baseline locally and optionally resume Groq grading."""

import argparse
import subprocess
import sys
from pathlib import Path

from evaluation.deepeval.benchmark import OUTPUT, approved, collect, run_folder
from evaluation.deepeval.benchmark_report import publish

ROOT = Path(__file__).resolve().parents[3]


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=OUTPUT.name, help="v1-benchmark or candidate-NAME")
    parser.add_argument(
        "--report-only", action="store_true", help="Use existing checkpoints offline"
    )
    parser.add_argument("--confirmed-free", action="store_true")
    parser.add_argument(
        "--allow-course-upload",
        action="store_true",
        help="Send question, answer, reference and course context to Groq",
    )
    parser.add_argument("--requests", type=int, help="Confirmed remaining request budget, 1–42")
    parser.add_argument(
        "--resume-interrupted",
        action="store_true",
        help="After checking provider usage for an interrupted metric",
    )
    args = parser.parse_args(argv)
    try:
        run_folder(args.run)
    except ValueError as exc:
        parser.error(str(exc))
    if (
        args.requests is not None
        or args.confirmed_free
        or args.allow_course_upload
        or args.resume_interrupted
    ):
        if args.report_only or not (
            args.confirmed_free
            and args.allow_course_upload
            and args.requests
            and 1 <= args.requests <= 42
        ):
            parser.error(
                "Grading requires --confirmed-free --allow-course-upload --requests 1..42 "
                "without --report-only."
            )
    return args


def main():
    args = options(sys.argv[1:])
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        raise SystemExit("Run the launcher with the application .venv.")
    cases = approved()
    folder = run_folder(args.run)
    if args.report_only:
        if not (folder / "manifest.json").exists():
            raise SystemExit("No local run yet. Run without --report-only first.")
        publish(folder, cases)
        return 0
    try:
        collect(folder, cases)
    finally:
        if (folder / "manifest.json").exists():
            publish(folder, cases)
    if not args.requests:
        print("Local checks only. No data sent to Groq.")
        return 0
    worker = Path(__file__).with_name("grade_course.py")
    python = ROOT / ".venv-eval/Scripts/python.exe"
    try:
        result = subprocess.run(
            [str(python), "-I", "-u", "-B", str(worker), *sys.argv[1:]], cwd=ROOT, check=False
        )
    finally:
        publish(folder, cases)
    if result.returncode == 2:
        print("Grading paused. Check the log and remaining free allowance before resuming.")
    if result.returncode == 0 and folder != OUTPUT:
        from evaluation.regression.__main__ import main as compare

        return compare(["--deepeval-run", args.run])
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
