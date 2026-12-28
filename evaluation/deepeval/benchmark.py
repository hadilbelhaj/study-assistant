"""Local v1 baseline. No judge imports or network access when reading a run."""

import hashlib
import json
import math
import re
from pathlib import Path
from unittest.mock import patch

from .adapter import Observation, capture
from .goldens import DATA, DIRECTORY, Corpus, check_splits, load_frozen
from .scripts import collect_pilot as pilot

OUTPUT = pilot.OUTPUT.parent / "v1-benchmark"
METRICS = ("faithfulness", "relevancy", "correctness")
CURRENT = "50/50"


def run_folder(name: str) -> Path:
    """Keep baseline and candidate checkpoints in separate private folders."""
    if name == OUTPUT.name:
        return OUTPUT
    if not re.fullmatch(r"candidate-[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", name):
        raise ValueError("Use v1-benchmark or a name such as candidate-01.")
    return OUTPUT.parent / name


def approved():
    splits = {s: load_frozen(s) for s in ("dev", "test")}
    check_splits(splits)
    return {c.id: (s, c) for s, cases in splits.items() for c in cases}


def identity(cases):
    frozen = json.loads((DIRECTORY / "local/v1/manifest.json").read_bytes())
    return {
        "case_ids": list(cases),
        "dataset": "v1",
        "dataset_sha256": {s: d["sha256"] for s, d in frozen["splits"].items()},
    }


def orders(obs, scores, k, constant):
    """Counterfactual retrieval only. All methods see exactly the same candidates."""
    ids = [p["id"] for p in obs.hybrid]
    if (
        len(set(ids)) != len(ids)
        or len(scores) != len(ids)
        or not all(math.isfinite(s) for s in scores)
    ):
        raise ValueError("Invalid candidate scores.")
    qwen = sorted(range(len(ids)), key=scores.__getitem__, reverse=True)
    ranks = {idx: rank for rank, idx in enumerate(qwen, 1)}
    methods = {"Hybrid": ids}
    for weight in (50, 30, 20):

        def value(i, w=weight / 100):
            return w / (constant + i + 1) + (1 - w) / (constant + ranks[i])

        methods[f"{weight}/{100 - weight}"] = [
            ids[i] for i in sorted(range(len(ids)), key=value, reverse=True)
        ]
    methods["Qwen"] = [ids[i] for i in qwen]
    if methods[CURRENT][:k] != [p["id"] for p in obs.reranked]:
        raise ValueError(f"{obs.case_id}: reconstructed order differs from the captured top {k}.")
    for p in obs.reranked:
        i = p["hybrid_rank"] - 1
        if (
            ids[i] != p["id"]
            or ranks[i] != p["rerank_rank"]
            or not math.isclose(scores[i], p["rerank_score"], abs_tol=1e-5)
        ):
            raise ValueError(f"{obs.case_id}: reranker scores changed.")
    return methods


def read_run(folder: Path, cases):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if any(manifest[key] != v for key, v in identity(cases).items()):
        raise ValueError("Dataset changed. Keep the original run separate.")
    path = folder / "answers.jsonl"
    data = path.read_bytes() if path.exists() else b""
    if data and not data.endswith(b"\n"):
        raise ValueError("Incomplete answer checkpoint.")
    rows = {}
    for line in data.splitlines():
        rec = json.loads(line)
        obs = Observation.model_validate(rec["observation"])
        uid = obs.case_id
        if uid in rows or uid not in cases or not obs.actual_output.strip():
            raise ValueError("Invalid or duplicate observation.")
        split, case = cases[uid]
        obs.judge_inputs(case)
        variants = {}
        if split == "dev" and case.answerable:
            variants = orders(obs, rec["scores"], manifest["retrieval"]["top_k"], manifest["rrf_k"])
        rows[uid] = (obs, variants, rec["origin"])
    if list(rows) != list(cases)[: len(rows)]:
        raise ValueError("Unexpected checkpoint order.")
    digest = hashlib.sha256((folder / "manifest.json").read_bytes() + data).hexdigest()
    return manifest, rows, digest


def compatible_pilot(settings, cases):
    manifest = pilot.OUTPUT / "manifest.json"
    path = pilot.OUTPUT / "answers.jsonl"
    if not path.exists() or not manifest.exists() or json.loads(manifest.read_bytes()) != settings:
        return {}
    reused = {}
    for uid, line in zip(pilot.PILOT, path.read_bytes().splitlines(), strict=True):
        obs = Observation.model_validate_json(line)
        obs.judge_inputs(cases[uid][1])
        if not obs.actual_output.strip():
            raise ValueError("Empty pilot answer.")
        reused[uid] = obs
    return reused


def collect(folder, cases):
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "manifest.json"
    path = folder / "answers.jsonl"
    if manifest.exists():
        previous, rows, _ = read_run(folder, cases)
        if len(rows) == len(cases):
            print("All local answers are saved. Skipping application calls.")
            return
    elif path.exists() or (folder / "groq.json").exists():
        raise ValueError("Missing benchmark manifest.")
    else:
        previous, rows = None, {}
    pilot.local_only()
    settings = pilot.describe_run()
    from rag_study_assistant import reranker

    fixed = {**settings, **identity(cases), "rrf_k": reranker.RRF_K}
    if previous and fixed != previous:
        raise ValueError("Pipeline changed. Keep the existing checkpoint separate.")
    if not previous:
        pilot._write(manifest, json.dumps(fixed, indent=2).encode())
    reused = compatible_pilot(settings, cases) if folder == OUTPUT else {}
    corpus = None
    saved = path.read_bytes() if path.exists() else b""
    for i, (uid, (split, case)) in enumerate(cases.items(), 1):
        if uid in rows:
            continue
        print(f"[{i}/{len(cases)}] {split} {uid}", flush=True)
        compare = split == "dev" and case.answerable
        scores = []
        if uid in reused:
            obs = reused[uid]
            if compare:
                corpus = corpus or Corpus(DATA)
                scores = reranker._scores(
                    obs.retrieval_query, [corpus.rows[p["id"]] for p in obs.hybrid]
                )
        elif compare:
            scores = []
            original = reranker._scores

            def observe(query, chunks):
                values = original(query, chunks)
                scores.extend(values)
                return values

            with patch.object(reranker, "_scores", observe):
                obs = capture(case)
        else:
            obs = capture(case)
        obs.judge_inputs(case)
        if compare:
            orders(obs, scores, fixed["retrieval"]["top_k"], fixed["rrf_k"])
        rec = {
            "origin": "pilot" if uid in reused else "live",
            "observation": obs.model_dump(mode="json"),
            "scores": scores,
        }
        saved += json.dumps(rec, ensure_ascii=False, allow_nan=False).encode() + b"\n"
        pilot._write(path, saved)
        print(f"Saved {uid} ({rec['origin']}, {obs.latency_seconds:.2f}s)", flush=True)


def judge_cases(cases, rows):
    if list(rows) != list(cases):
        raise ValueError("Finish local collection before grading.")
    return [
        {"id": uid, **rows[uid][0].judge_inputs(case)}
        for uid, (_, case) in cases.items()
        if case.answerable and rows[uid][0].retrieval_context and not rows[uid][0].exact_fallback
    ]
