"""Offline CI replay by default. Explicit run names compare private, saved results."""

import argparse
import re
import sys

from documentation.tools import manual
from evaluation.deepeval.benchmark import run_folder

from .compare import Comparison, deepeval_run, manual_run, offline


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual-run", help="Full checkpoint name under evaluation/manual/runs")
    parser.add_argument("--deepeval-run", help="Completed v1-benchmark or candidate-NAME")
    args = parser.parse_args(argv)
    result = Comparison()
    try:
        if not args.manual_run and not args.deepeval_run:
            print("## Offline RAG regression replay\n")
            print("Fixed search and model inputs. No fresh inference or semantic grades.\n")
            offline(result)
        else:
            print("## Saved RAG benchmark comparison\n")
            if args.manual_run:
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args.manual_run):
                    parser.error("Choose a simple manual run name.")
                manual_run(result, manual.ROOT / "evaluation/manual/runs" / args.manual_run)
            if args.deepeval_run:
                deepeval_run(result, run_folder(args.deepeval_run))
        status = result.report()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Invalid or incomplete benchmark: {exc}", file=sys.stderr)
        return 2
    print("\nRegression detected." if status else "\nNo regression detected.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
