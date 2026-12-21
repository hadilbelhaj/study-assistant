"""FastAPI application for the RAG study assistant."""

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.staticfiles import StaticFiles

from rag_study_assistant import database, invitations
from rag_study_assistant.api import auth
from rag_study_assistant.api.schemas import (
    AnswerFeedback,
    ChatRequest,
    ChatResponse,
    ConversationSummary,
    SavedMessage,
)
from rag_study_assistant.conversation_store import ConversationStore
from rag_study_assistant.history import AccountHistory, ChatNotFound, StaleAnswer, purge_expired
from rag_study_assistant.ollama_client import get_ollama_client
from rag_study_assistant.qdrant_storage import get_qdrant_client
from rag_study_assistant.rag import rag_query

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Start with one model request at a time.

inference_lock = Lock()


async def _cleanup_history(path: Path) -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(purge_expired, path)
        except sqlite3.Error:
            logger.warning("Could not remove expired chats. Will retry in one hour.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.database_path = database.initialize()
    purge_expired(app.state.database_path)
    store = ConversationStore()
    app.state.conversation_store = store
    app.state.auth_db = invitations.connect()
    cleanup = asyncio.create_task(_cleanup_history(app.state.database_path))

    logger.info("RAG Study Assistant API started.")

    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup
        app.state.auth_db.close()
        store.close()
        logger.info("RAG Study Assistant API stopped.")


app = FastAPI(
    title="RAG Study Assistant",
    description="AI-powered study assistant grounded in university course materials.",
    version="0.1.0",
    lifespan=lifespan,
)
app.middleware("http")(auth.protect)
app.include_router(auth.router)


@app.get("/health/live")
def liveness():
    """Check whether the API process is running."""
    return {"status": "alive"}


@app.get("/health/ready")
def readiness(request: Request):
    """Check whether the required services are reachable."""
    try:
        database.check_schema(request.app.state.database_path)
        request.app.state.conversation_store.ping()

        qdrant_client = get_qdrant_client()
        try:
            qdrant_client.get_collections()
        finally:
            qdrant_client.close()

        get_ollama_client().list()

        return {"status": "ready"}

    except Exception:
        logger.exception("Readiness check failed.")
        raise HTTPException(
            status_code=503,
            detail="One or more assistant dependencies are unavailable.",
        )


def _history(request: Request) -> AccountHistory:
    if request.state.user_id is None:
        raise HTTPException(403, "Saved chats require a registered account.")
    return AccountHistory(request.app.state.database_path, request.state.user_id)


@app.get("/api/conversations", response_model=list[ConversationSummary])
def list_conversations(history: AccountHistory = Depends(_history)):
    return history.conversations()


@app.get("/api/conversations/{chat_id}", response_model=list[SavedMessage])
def read_conversation(chat_id: UUID, history: AccountHistory = Depends(_history)):
    return history.messages(str(chat_id))


@app.delete("/api/conversations/{chat_id}", status_code=204)
def delete_conversation(chat_id: UUID, history: AccountHistory = Depends(_history)):
    history.delete(str(chat_id))


FEEDBACK_PATH = "/api/conversations/{chat_id}/messages/{message_id}/feedback"
MessageID = Annotated[int, PathParam(gt=0, le=2**63 - 1)]


@app.put(FEEDBACK_PATH, status_code=204)
def save_feedback(
    chat_id: UUID,
    message_id: MessageID,
    payload: AnswerFeedback,
    history: AccountHistory = Depends(_history),
):
    history.set_feedback(str(chat_id), message_id, payload.rating, payload.comment)


@app.delete(FEEDBACK_PATH, status_code=204)
def remove_feedback(
    chat_id: UUID, message_id: MessageID, history: AccountHistory = Depends(_history)
):
    history.set_feedback(str(chat_id), message_id, None)


@app.post("/api/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest, request: Request):
    """Receive a question and return a grounded answer."""
    conversation_id = payload.conversation_id or uuid4()
    chat_id = str(conversation_id)
    replace_id = payload.regenerate_message_id
    if replace_id and (payload.conversation_id is None or request.state.user_id is None):
        raise HTTPException(400, "Regeneration requires a saved answer.")

    try:
        with inference_lock:
            if request.state.user_id is None:
                result = rag_query(
                    payload.message,
                    conversation_id=f"{request.state.session_id}:{chat_id}",
                    conversation_store=request.app.state.conversation_store,
                )
            else:
                history = _history(request)
                recent = (
                    history.recent(chat_id, payload.message, replace_id)
                    if payload.conversation_id
                    else []
                )
                result = rag_query(payload.message, history=recent)

            response = ChatResponse(
                conversation_id=conversation_id,
                answer=result["answer"],
                sources=result.get("sources", []),
            )
            if request.state.user_id is not None:
                response.message_id = history.save_turn(
                    chat_id,
                    payload.message,
                    response.answer,
                    [source.model_dump() for source in response.sources],
                    new=payload.conversation_id is None,
                    replace_id=replace_id,
                )
            return response
    except (ChatNotFound, StaleAnswer, sqlite3.Error):
        raise
    except Exception:
        logger.exception(
            "Chat request failed for conversation %s.",
            conversation_id,
        )
        raise HTTPException(
            status_code=500,
            detail="The assistant could not process your request.",
        )


app.mount(
    "/",
    StaticFiles(directory=auth.FRONTEND_DIR, html=True),
    name="frontend",
)
