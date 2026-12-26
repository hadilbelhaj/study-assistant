"""Try the production generator on a single public teaching example."""

from rag_study_assistant.generate import generate

QUESTION = "In XML, which two characters cannot appear together inside a comment?"
PASSAGE = {
    "id": "xml-comment-example",
    "text": "XML comments start with <!-- and end with -->. "
    "The text inside a comment cannot contain two consecutive hyphens (--).",
    "course": "XML",
    "lecture": "Sample notes",
    "section": "Comments",
    "source_file": "sample-notes",
    "page_start": 1,
    "page_end": 1,
}


def main() -> None:
    print("Page 1:", PASSAGE["text"])
    print("Question:", QUESTION)
    result = generate(QUESTION, [PASSAGE])
    print("Answer:", result["answer"])
    if not result["sources"]:
        raise SystemExit("No matching source returned. Check the answer against page 1.")
    source = result["sources"][0]
    print(f"[{source['id']}] {source['lecture']}, page {source['page_start']}")


if __name__ == "__main__":
    main()
