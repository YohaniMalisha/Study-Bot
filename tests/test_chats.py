from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from study_bot.models import Answer, ChatSummary, SourceRef, WebSource, WebSourceRef
from study_bot.services.chats import (
    ChatService,
    document_title,
    group_by_recency,
    make_title,
    module_title,
    starter_questions,
)
from study_bot.store.chats import ChatStore
from study_bot.store.registry import DocumentRecord


@pytest.fixture
def service(tmp_path: Path) -> ChatService:
    return ChatService(ChatStore(tmp_path / "db.sqlite"))


def _answer(text: str = "Answer [1].") -> Answer:
    return Answer(
        text=text,
        sources=[
            SourceRef(
                number=1,
                source_file="raw/dl/a.pdf",
                location_label="p. 2",
                module="dl",
                week=None,
                snippet="s",
                score=0.8,
                cited=True,
            )
        ],
        web_sources=[
            WebSourceRef(
                number=1,
                source=WebSource(
                    kind="wikipedia", title="T", url="https://x", text="t", provider="Wikipedia"
                ),
            )
        ],
        grounded=True,
        suggestions=["Next?"],
    )


def test_save_exchange_creates_then_appends(service: ChatService) -> None:
    chat_id = service.save_exchange(None, "full instruction", "What is EDA?", _answer())
    assert service.get(chat_id).title == "What is EDA?"
    same = service.save_exchange(chat_id, "q2", "q2", _answer("Second."))
    assert same == chat_id
    turns = service.turns(chat_id)
    assert [t.role for t in turns] == ["user", "assistant", "user", "assistant"]
    assert turns[0].content == "full instruction" and turns[0].display == "What is EDA?"
    assert turns[1].sources[0].location_label == "p. 2"  # sources survive the round trip
    assert turns[1].web_sources[0].source.url == "https://x"
    assert turns[1].suggestions == ["Next?"]


def test_unknown_chat_id_starts_new_chat(service: ChatService) -> None:
    chat_id = service.save_exchange("missing", "q", "q", _answer())
    assert chat_id != "missing" and service.get(chat_id) is not None


def test_rename_and_delete(service: ChatService) -> None:
    chat_id = service.save_exchange(None, "q", "q", _answer())
    service.rename(chat_id, "  ")
    assert service.get(chat_id).title == "q"
    service.rename(chat_id, "Backprop revision")
    assert service.get(chat_id).title == "Backprop revision"
    assert service.delete(chat_id)
    assert service.get(chat_id) is None and service.turns(chat_id) == []
    assert service.store.get_turns(chat_id) == []  # messages cascade


def test_recent_orders_by_last_update(service: ChatService) -> None:
    first = service.save_exchange(None, "first", "first", _answer())
    service.save_exchange(None, "second", "second", _answer())
    service.save_exchange(first, "again", "again", _answer())
    [(label, chats)] = service.recent()
    assert label == "Today" and [c.title for c in chats][0] == "first"


def test_group_by_recency() -> None:
    now = datetime(2026, 10, 10, 12, tzinfo=UTC)

    def chat(days: int) -> ChatSummary:
        ts = (now - timedelta(days=days)).isoformat()
        return ChatSummary(id=str(days), title=str(days), updated_at=ts)

    groups = group_by_recency([chat(0), chat(1), chat(3), chat(30)], now=now)
    assert [(label, [c.id for c in cs]) for label, cs in groups] == [
        ("Today", ["0"]),
        ("Yesterday", ["1"]),
        ("Previous 7 days", ["3"]),
        ("Older", ["30"]),
    ]


def test_make_title_truncates_on_word() -> None:
    assert make_title("  What   is EDA? ") == "What is EDA?"
    long = make_title("word " * 30)
    assert long.endswith("…") and len(long) <= 61


def test_titles_from_files_and_modules() -> None:
    assert (
        document_title(
            "raw/m/Slides/(L) Introduction to Maths and Statistics-converted -  week 2.pdf"
        )
        == "Introduction to Maths and Statistics"
    )
    assert (
        document_title("raw/m/Big Data and Data Mining - Topic 01.pdf")
        == "Big Data and Data Mining"
    )
    assert module_title("big-data-and-mining") == "Big Data and Mining"


def test_starter_questions_skip_course_codes() -> None:
    def doc(name: str, module: str) -> DocumentRecord:
        return DocumentRecord(
            doc_id=name,
            source_file=f"raw/{module}/{name}",
            module=module,
            doc_type="slides",
            file_hash="h",
            chunk_count=1,
            ingested_at="2026-10-10T00:00:00+00:00",
        )

    questions = starter_questions(
        [doc("Intro to EDA - week 2.pdf", "adp"), doc("CI7524_Lectures_1_Intro.pdf", "bdm")]
    )
    assert questions == [
        "What are the main topics in Adp?",
        "What are the main topics in Bdm?",
        "Give me an overview of Intro to EDA",
    ]
