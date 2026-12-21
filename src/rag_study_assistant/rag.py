"""Main RAG entry point used by the CLI and notebooks."""

from rag_study_assistant.conversation_store import ConversationStore
from rag_study_assistant.generate import generate
from rag_study_assistant.query_rewriter import rewrite_query
from rag_study_assistant.retrieve import retrieve
from rag_study_assistant.router import REPLIES, detect_smalltalk


def rag_query(
    query: str,
    metadata_filter: dict | None = None,
    *,
    conversation_id: str | None = None,
    conversation_store: ConversationStore | None = None,
    history: list[dict] | None = None,
) -> dict:
    """Use either caller-managed history or a session-scoped conversation store."""
    if history is not None and conversation_store is not None:
        raise ValueError("Provide only one source of conversation history.")
    if (conversation_id is None) != (conversation_store is None):
        raise ValueError("conversation_id and conversation_store must be provided together.")

    kind = detect_smalltalk(query)

    if kind:
        result = {"answer": REPLIES[kind], "sources": []}
    else:
        history = history or []
        if conversation_store is not None and conversation_id is not None:
            history = conversation_store.get_recent_messages(conversation_id, limit=10)

        has_previous_question = any(
            message.get("role") == "user" and detect_smalltalk(message.get("content", "")) is None
            for message in history
        )

        retrieval_query = rewrite_query(query, history) if has_previous_question else query

        chunks = retrieve(retrieval_query, metadata_filter=metadata_filter)
        result = generate(retrieval_query, chunks, original_query=query)

    if conversation_store is not None and conversation_id is not None:
        conversation_store.add_message(conversation_id, "user", query)
        conversation_store.add_message(conversation_id, "assistant", result["answer"])
    return result
