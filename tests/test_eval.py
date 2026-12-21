import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from study_bot.config import Settings
from study_bot.container import Container
from tests.conftest import StubEmbedder

_spec = importlib.util.spec_from_file_location(
    "run_eval", Path(__file__).parent.parent / "eval" / "run_eval.py"
)
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)


@pytest.fixture
def container(settings: Settings, sample_pdf: Path) -> Container:
    c = Container(settings=settings)
    c.embedder = StubEmbedder()
    target = settings.raw_dir / "dl" / "week_03" / "lecture03.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    c.pipeline.ingest_file(target)
    return c


def test_load_questions_skips_todo_templates(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    rows = [
        {"question": "TODO fill me", "expected_sources": ["x.pdf"]},
        {"question": "Real question?", "module": "dl", "expected_sources": ["x.pdf"]},
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n")
    assert [q.question for q in run_eval.load_questions(path)] == ["Real question?"]


def test_template_file_is_valid_jsonl() -> None:
    path = Path(__file__).parent.parent / "eval" / "questions.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    for line in lines:
        run_eval.EvalQuestion.model_validate_json(line)


def test_evaluate_retrieval_hit_rate_and_mrr(container: Container) -> None:
    Q = run_eval.EvalQuestion
    questions = [
        Q(
            question="backpropagation chain rule layer by layer",
            module="dl",
            expected_sources=["lecture03.pdf#page=1"],
        ),
        Q(
            question="attention self-attention transformers recurrence",
            module="dl",
            expected_sources=["lecture03.pdf#page=3"],
        ),
        Q(question="anything", module="dl", expected_sources=["other.pdf"]),
    ]
    report = run_eval.evaluate_retrieval(container.retriever, questions, k=5)
    assert [r.hit for r in report.results] == [True, True, False]
    assert report.results[0].rank == 1 and report.results[1].rank == 1
    assert report.hit_rate == pytest.approx(2 / 3)
    assert report.mrr == pytest.approx(2 / 3)
    assert len(report.hit_top_scores) == 2 and len(report.miss_top_scores) == 1
