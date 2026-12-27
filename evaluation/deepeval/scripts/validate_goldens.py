"""Validate local course references. Only --add writes a reviewed record."""

import argparse
from pathlib import Path

from evaluation.deepeval.goldens import DATA, DIRECTORY, GOLDEN, Corpus, check_splits


def validate(
    folder: Path, corpus: Corpus, draft: Path | None = None, split: str = "dev", add: bool = False
):
    files = {name: folder / f"{name}_goldens.jsonl" for name in ("dev", "test")}
    splits = {"dev": [], "test": []}
    for name, path in files.items():
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
            try:
                splits[name].append(corpus.check(GOLDEN.validate_json(line)))
            except ValueError as exc:
                raise ValueError(f"{path.name} line {number}: {exc}") from exc
    check_splits(splits)
    print(f"Saved records: dev={len(splits['dev'])}, test={len(splits['test'])}")
    if not draft:
        if add:
            raise ValueError("Provide a draft before adding a record.")
        if not any(splits.values()):
            print("Empty dataset. No questions have been validated.")
        return
    case = corpus.check(GOLDEN.validate_json(draft.read_text("utf-8-sig")), draft=True)
    for source, page, uid in dict.fromkeys(
        (ref.source_file, ref.pdf_page, ref.chunk_id) for ref in case.evidence
    ):
        print(f"{source} p. {page} -> {uid}")
    splits[split].append(case)
    check_splits(splits)
    if not add:
        print(f"{case.id}: draft checked against {split}. Nothing saved.")
        return
    corpus.check(case)
    path = files[split]
    folder.mkdir(parents=True, exist_ok=True)
    with path.open("ab+") as stream:
        if stream.tell():
            stream.seek(-1, 2)
            if stream.read(1) != b"\n":
                stream.write(b"\n")
        stream.write(GOLDEN.dump_json(case) + b"\n")
    print(f"Added {case.id} to {path.name}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, nargs="?", const=DIRECTORY / "local/draft.json")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--add", action="store_true", help="Save a verified draft once.")
    args = parser.parse_args()
    try:
        validate(DIRECTORY / "local", Corpus(DATA), args.draft, args.split, args.add)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Check failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
