"""Score seven synthetic examples with one judge after confirming free access."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from evaluation.deepeval.judges.config import PRIMARY_PROVIDER, PROFILES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "provider", nargs="?", choices=tuple(PROFILES), default=PRIMARY_PROVIDER,
        help="Judge to use (default: %(default)s)",
    )
    parser.add_argument("--confirmed-free", action="store_true", required=True)
    parser.add_argument("--requests", type=int, required=True, help="Remaining allowance, 1 to 42")
    args = parser.parse_args()
    if Path(sys.prefix).resolve() != (ROOT / ".venv-eval").resolve():
        parser.error("Use the isolated .venv-eval environment.")
    from evaluation.deepeval.comparison import ComparisonJudge, JudgeError, config, run

    try:
        with ComparisonJudge(
            config(args.provider, args.requests), confirmed_free=args.confirmed_free
        ) as judge:
            return 0 if run(judge) else 1
    except JudgeError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
