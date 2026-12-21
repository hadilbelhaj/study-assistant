"""Run the missing-evidence questions through the application without chat history."""

import json
from pathlib import Path

from rag_study_assistant.generate import NO_ANSWER
from rag_study_assistant.rag import rag_query


def main() -> None:
    path = Path(__file__).with_name("questions.json")
    questions = json.loads(path.read_text(encoding="utf-8"))
    controls = [q for q in questions if not q["answerable"]]
    if not controls:
        raise ValueError("No missing-evidence cases in the dataset")

    passed = 0
    for case in controls:
        result = rag_query(case["question"], metadata_filter=case["metadata_filter"])
        answer = result["answer"].strip()
        sources = result["sources"]
        exact = answer == NO_ANSWER and not sources
        passed += int(exact)
        print(f"{case['id']} ({case['split']}) {case['question']}")
        print(f"{answer}\nSources: {len(sources)} | Exact fallback: {exact}\n", flush=True)
    print(f"Exact fallback with no sources: {passed}/{len(controls)}")


if __name__ == "__main__":
    main()
