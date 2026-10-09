from pathlib import Path

import pytest

from study_bot.llm.prompts import load_prompt, system_prompt
from study_bot.models import Chunk, DocType, DocumentMeta, Location, Message
from study_bot.retrieval.retriever import Retriever
from study_bot.services.qa import GENERAL_LABEL, NOT_COVERED_NOTICE, QAService, cited_numbers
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
