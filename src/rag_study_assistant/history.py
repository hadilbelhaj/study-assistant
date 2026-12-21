"""Account-owned chat history. Never hold a SQLite transaction during inference."""

import json
from dataclasses import dataclass
from pathlib import Path

from rag_study_assistant.database import connect

# Regeneration can leave several rated answers after the same question. The latest
# one is visible in chat. Older versions stay available only for feedback review.
_VISIBLE = """
    (m.role = 'user' OR (
        SELECT next.role FROM messages AS next
        WHERE next.conversation_id = m.conversation_id AND next.id > m.id
        ORDER BY next.id LIMIT 1
    ) IS NOT 'assistant')
"""


class ChatNotFound(Exception):
    """Unknown, expired and other users' chats are indistinguishable."""


class StaleAnswer(Exception):
    """A newer turn arrived before the user regenerated the last answer."""


def purge_expired(path: Path) -> None:
    with connect(path) as db:
        db.execute("DELETE FROM conversations WHERE expires_at <= unixepoch()")


@dataclass(frozen=True)
class AccountHistory:
    path: Path
    user_id: int

    def conversations(self) -> list[dict]:
        with connect(self.path) as db:
            rows = db.execute(
                "SELECT id, title, updated_at, expires_at FROM conversations "
                "WHERE user_id=? AND expires_at > unixepoch() "
                "ORDER BY updated_at DESC, rowid DESC",
                (self.user_id,),
            )
            return [dict(row) for row in rows]

    def messages(self, chat_id: str, *, limit: int = -1) -> list[dict]:
        with connect(self.path) as db:
            rows = db.execute(
                "SELECT m.id, m.role, m.content, m.sources_json, m.created_at, "
                "f.rating, f.comment "
                "FROM conversations c JOIN messages m ON m.conversation_id=c.id "
                "LEFT JOIN feedback f ON f.message_id=m.id "
                "WHERE c.id=? AND c.user_id=? AND c.expires_at > unixepoch() "
                f"AND {_VISIBLE} "
                "ORDER BY m.id DESC LIMIT ?",
                (chat_id, self.user_id, limit),
            ).fetchall()
        if not rows:
            raise ChatNotFound
        result = []
        for row in reversed(rows):
            message = dict(row)
            message["sources"] = json.loads(message.pop("sources_json"))
            result.append(message)
        return result

    def set_feedback(
        self, chat_id: str, message_id: int, rating: int | None, comment: str | None = None
    ) -> None:
        """Use the authenticated chat owner and serialize changes with regeneration."""
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            target = db.execute(
                "SELECT m.id FROM messages m JOIN conversations c ON c.id=m.conversation_id "
                "WHERE c.id=? AND c.user_id=? AND c.expires_at > unixepoch() "
                f"AND m.id=? AND m.role='assistant' AND {_VISIBLE}",
                (chat_id, self.user_id, message_id),
            ).fetchone()
            if not target:
                raise ChatNotFound
            if rating is None:
                db.execute("DELETE FROM feedback WHERE message_id=?", (message_id,))
            else:
                db.execute(
                    "INSERT INTO feedback(message_id, rating, comment) VALUES (?, ?, ?) "
                    "ON CONFLICT(message_id) DO UPDATE SET rating=excluded.rating, "
                    "comment=excluded.comment, created_at=unixepoch()",
                    (message_id, rating, comment),
                )

    def recent(self, chat_id: str, question: str, replace_id: int | None) -> list[dict]:
        messages = self.messages(chat_id, limit=12 if replace_id else 10)
        if replace_id:
            if (
                len(messages) < 2
                or messages[-1]["id"] != replace_id
                or messages[-1]["role"] != "assistant"
                or messages[-2]["role"] != "user"
                or messages[-2]["content"] != question
            ):
                raise StaleAnswer
            messages = messages[:-2]
        return [{"role": m["role"], "content": m["content"]} for m in messages]

    def save_turn(
        self,
        chat_id: str,
        question: str,
        answer: str,
        sources: list[dict],
        *,
        new: bool,
        replace_id: int | None = None,
    ) -> int:
        """Save the whole turn or nothing. Recheck ownership and expiry after inference."""
        encoded = json.dumps(sources, ensure_ascii=False)
        with connect(self.path) as db:
            if new:
                title = " ".join(question.split())
                if len(title) > 80:
                    title = title[:79].rstrip() + "…"
                db.execute(
                    "INSERT INTO conversations (id, user_id, title) VALUES (?, ?, ?)",
                    (chat_id, self.user_id, title),
                )
            elif not db.execute(
                "UPDATE conversations SET updated_at=unixepoch() "
                "WHERE id=? AND user_id=? AND expires_at > unixepoch()",
                (chat_id, self.user_id),
            ).rowcount:
                raise ChatNotFound

            if replace_id:
                current = db.execute(
                    "SELECT id FROM messages WHERE conversation_id=? AND id=? AND role='assistant' "
                    "AND id=(SELECT MAX(id) FROM messages WHERE conversation_id=?)",
                    (chat_id, replace_id, chat_id),
                ).fetchone()
                if not current:
                    raise StaleAnswer
            else:
                db.execute(
                    "INSERT INTO messages(conversation_id, role, content) VALUES (?, 'user', ?)",
                    (chat_id, question),
                )
            # Insert before deleting so SQLite cannot reuse the old ID for a new answer.
            answer_id = db.execute(
                "INSERT INTO messages(conversation_id, role, content, sources_json) "
                "VALUES (?, 'assistant', ?, ?) RETURNING id",
                (chat_id, answer, encoded),
            ).fetchone()[0]
            if replace_id:
                db.execute(
                    "DELETE FROM messages WHERE id=? AND NOT EXISTS "
                    "(SELECT 1 FROM feedback WHERE message_id=?)",
                    (replace_id, replace_id),
                )
            return answer_id

    def delete(self, chat_id: str) -> None:
        with connect(self.path) as db:
            if not db.execute(
                "DELETE FROM conversations WHERE id=? AND user_id=? AND expires_at > unixepoch()",
                (chat_id, self.user_id),
            ).rowcount:
                raise ChatNotFound
