"""Saved chats: create on first answer, list by recency, reopen, rename, delete.

Titles come from the first question, so saving chats never uses Gemini quota.
"""

import re
from datetime import datetime, timedelta

from study_bot.models import Answer, ChatSummary, ChatTurn
from study_bot.store.chats import ChatStore
from study_bot.store.registry import DocumentRecord

_TITLE_CHARS = 60
_SMALL_WORDS = frozenset({"and", "of", "the", "in", "to", "for", "a", "an", "on"})
_COURSE_CODE = re.compile(r"(?<![A-Za-z])[A-Z]{2,4}\d{3,}")
_FILE_NOISE = re.compile(
    r"(\(\w\)|-converted|\s-\s*week\s*\d+|\bweek[\s_-]*\d+\b|\s-\s*topic\s*\d+)", re.I
)


def make_title(question: str) -> str:
    """Short single-line title from the first question."""
    text = " ".join(question.split())
    if len(text) <= _TITLE_CHARS:
        return text
    return text[:_TITLE_CHARS].rsplit(" ", 1)[0] + "…"


def group_by_recency(
    chats: list[ChatSummary], now: datetime | None = None
) -> list[tuple[str, list[ChatSummary]]]:
    """Group chats as Today / Yesterday / Previous 7 days / Older (local time), newest first."""
    now = (now or datetime.now().astimezone()).astimezone()
    today = now.date()
    groups: dict[str, list[ChatSummary]] = {}
    for chat in chats:
        day = datetime.fromisoformat(chat.updated_at).astimezone(now.tzinfo).date()
        if day == today:
            label = "Today"
        elif day == today - timedelta(days=1):
            label = "Yesterday"
        elif day > today - timedelta(days=7):
            label = "Previous 7 days"
        else:
            label = "Older"
        groups.setdefault(label, []).append(chat)
    order = ["Today", "Yesterday", "Previous 7 days", "Older"]
    return [(label, groups[label]) for label in order if label in groups]


def document_title(source_file: str) -> str:
    """Readable title from a file name.

    '(L) Intro to Stats-converted - week 2.pdf' -> 'Intro to Stats'
    """
    name = source_file.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    name = _FILE_NOISE.sub(" ", name).replace("_", " ")
    return " ".join(name.split()).strip(" -")


def module_title(module: str) -> str:
    """'big-data-and-mining' -> 'Big Data and Mining'."""
    words = module.replace("-", " ").replace("_", " ").split()
    return " ".join(
        w if (i and w in _SMALL_WORDS) else w[:1].upper() + w[1:] for i, w in enumerate(words)
    )


def starter_questions(documents: list[DocumentRecord], limit: int = 4) -> list[str]:
    """Example questions for an empty chat, built from the library (no API call).

    One "main topics" question per module, then one overview question per module from a
    document with a readable title (course codes like 'CI7524' are skipped).
    """
    modules = list(dict.fromkeys(d.module for d in documents))
    questions = [f"What are the main topics in {module_title(m)}?" for m in modules]
    for module in modules:
        titles = [
            document_title(d.source_file)
            for d in documents
            if d.module == module and not _COURSE_CODE.search(d.source_file.rsplit("/", 1)[-1])
        ]
        titles = [t for t in titles if len(t) > 3]
        if titles:
            questions.append(f"Give me an overview of {titles[-1]}")
    return list(dict.fromkeys(questions))[:limit]


class ChatService:
    """Persists conversations through the ChatStore."""

    def __init__(self, store: ChatStore) -> None:
        self.store = store

    def save_exchange(
        self,
        chat_id: str | None,
        question: str,
        display: str,
        answer: Answer,
    ) -> str:
        """Save a question and its answer; creates the chat on its first exchange."""
        if chat_id is None or self.store.get_chat(chat_id) is None:
            chat_id = self.store.create_chat(make_title(display))
        self.store.add_turns(
            chat_id,
            [
                ChatTurn(role="user", content=question, display=display),
                ChatTurn(
                    role="assistant",
                    content=answer.text,
                    display=answer.text,
                    sources=answer.sources,
                    web_sources=answer.web_sources,
                    suggestions=answer.suggestions,
                ),
            ],
        )
        return chat_id

    def turns(self, chat_id: str | None) -> list[ChatTurn]:
        """A chat's turns (empty for a new, unsaved chat)."""
        return self.store.get_turns(chat_id) if chat_id else []

    def get(self, chat_id: str) -> ChatSummary | None:
        """One chat's summary."""
        return self.store.get_chat(chat_id)

    def recent(self, limit: int = 100) -> list[tuple[str, list[ChatSummary]]]:
        """Recent chats grouped for the sidebar."""
        return group_by_recency(self.store.list_chats(limit))

    def rename(self, chat_id: str, title: str) -> None:
        """Rename a chat (blank titles are ignored)."""
        if title.strip():
            self.store.rename_chat(chat_id, make_title(title))

    def delete(self, chat_id: str) -> bool:
        """Delete a chat."""
        return self.store.delete_chat(chat_id)
