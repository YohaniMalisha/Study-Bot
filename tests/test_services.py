from pathlib import Path

import pytest

from study_bot.llm.prompts import load_prompt, system_prompt
from study_bot.models import Chunk, DocType, DocumentMeta, Location, Message
from study_bot.retrieval.retriever import Retriever
from study_bot.services.qa import (
    GENERAL_LABEL,
    NOT_COVERED_NOTICE,
    SUGGESTIONS_MARKER,
    FollowUp,
    QAService,
    cited_numbers,
    follow_up_request,
    retrieval_queries,
    split_suggestions,
    topic_queries,
)
from study_bot.store.vector_store import VectorStore
from tests.conftest import FakeLLM, StubEmbedder


@pytest.fixture
def retriever(tmp_path: Path, embedder: StubEmbedder) -> Retriever:
    store = VectorStore(tmp_path / "chroma")
    doc = DocumentMeta(
        doc_id="d",
        source_file="raw/dl/week_03/lec.pdf",
        module="dl",
        week=3,
        doc_type=DocType.SLIDES,
        file_hash="h",
    )
    texts = ["backpropagation applies the chain rule", "gradient descent uses the gradient"]
    chunks = [
        Chunk(chunk_id=f"d-{i}", text=t, chunk_index=i, location=Location(page=i + 1), doc=doc)
        for i, t in enumerate(texts)
    ]
    store.add(chunks, embedder.embed_documents(texts))
    return Retriever(embedder, store, top_k=5, min_score=0.3)


def test_prompts_load_and_include_integrity_rules() -> None:
    assert "Never invent citations" in load_prompt("system_base")
    sys = system_prompt("qa")
    assert sys.startswith(load_prompt("system_base")) and "Task: answer a question" in sys


def test_cited_numbers_parses_formats_and_drops_invalid() -> None:
    assert cited_numbers("A [1]. B [2][3]. C [1, 4]. D [9].", max_number=4) == {1, 2, 3, 4}


def test_grounded_answer_sends_context_and_marks_cited(retriever: Retriever) -> None:
    llm = FakeLLM(["It applies the chain rule [1]."])
    answer = QAService(retriever, llm).ask("How does backpropagation use the chain rule?")
    assert answer.grounded
    call = llm.calls[0]
    assert call["task"] == "qa"
    prompt = call["messages"][-1].content
    assert "<sources>" in prompt and "[1] raw/dl/week_03/lec.pdf, p. 1" in prompt
    assert prompt.endswith("Question: How does backpropagation use the chain rule?")
    assert answer.sources[0].cited and answer.sources[0].location_label == "p. 1"


def test_ungrounded_answer_is_labelled_and_has_no_sources(retriever: Retriever) -> None:
    llm = FakeLLM(["Diffusion models learn to denoise."])
    answer = QAService(retriever, llm).ask("What is a diffusion model?")
    assert not answer.grounded and answer.sources == []
    assert answer.text.startswith(NOT_COVERED_NOTICE)
    assert GENERAL_LABEL in answer.text
    assert llm.calls[0]["task"] == "qa_general"
    assert "<sources>" not in llm.calls[0]["messages"][-1].content


def test_history_is_passed_before_question(retriever: Retriever) -> None:
    llm = FakeLLM()
    history = [Message(role="user", content="hi"), Message(role="assistant", content="hello")]
    QAService(retriever, llm).ask("chain rule", history=history)
    assert [m.content for m in llm.calls[0]["messages"][:2]] == ["hi", "hello"]


def test_split_suggestions() -> None:
    text = "Answer [1].\n\n[[FOLLOW-UPS]]\n1. What is X?\n- Why Y?\n\n* How Z?\nExtra one?"
    assert split_suggestions(text) == ("Answer [1].", ["What is X?", "Why Y?", "How Z?"])
    assert split_suggestions("No marker here.") == ("No marker here.", [])


def test_answer_strips_suggestions_and_returns_them(retriever: Retriever) -> None:
    llm = FakeLLM(["It applies the chain rule [1].\n[[FOLLOW-UPS]]\nWhat is a gradient?"])
    answer = QAService(retriever, llm).ask("backpropagation chain rule")
    assert answer.text == "It applies the chain rule [1]."
    assert answer.suggestions == ["What is a gradient?"]
    assert SUGGESTIONS_MARKER in llm.calls[0]["system"]


def test_retrieval_queries_add_previous_answer_for_follow_ups() -> None:
    assert retrieval_queries("q", []) == ["q"]
    history = [Message(role="user", content="u"), Message(role="assistant", content="prev")]
    assert retrieval_queries("simpler", history) == ["simpler", "simpler\n\nprev"]


HISTORY = [
    Message(role="user", content="How does backpropagation work?"),
    Message(role="assistant", content="Backpropagation applies the chain rule [1]."),
]


def test_vague_typed_follow_up_still_finds_sources(retriever: Retriever) -> None:
    """'Sorry, could you repeat?' has no topic words; the previous answer must carry the search."""
    service = QAService(retriever, FakeLLM())
    assert not service.ask("Sorry, could you repeat?").grounded  # alone: nothing
    assert service.ask("Sorry, could you repeat?", history=HISTORY).grounded


def test_follow_up_action_searches_topic_and_sends_instruction(retriever: Retriever) -> None:
    llm = FakeLLM()
    answer = QAService(retriever, llm).follow_up(FollowUp.SIMPLER, None, HISTORY)
    assert answer.grounded and answer.sources[0].location_label == "p. 1"
    sent = llm.calls[-1]["messages"]
    assert sent[0].content == "How does backpropagation work?"
    assert "<sources>" in sent[-1].content and "more simply" in sent[-1].content


def test_topic_queries() -> None:
    assert topic_queries([]) == []
    assert topic_queries(HISTORY) == [
        "How does backpropagation work?\n\nBackpropagation applies the chain rule [1]."
    ]


def test_follow_up_without_history_raises(retriever: Retriever) -> None:
    with pytest.raises(ValueError):
        QAService(retriever, FakeLLM()).follow_up(FollowUp.QUIZ, None, [])


def test_all_follow_up_prompts_exist() -> None:
    for action in FollowUp:
        assert len(follow_up_request(action)) > 50
