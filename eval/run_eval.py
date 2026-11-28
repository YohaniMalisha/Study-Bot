"""Retrieval and faithfulness evaluation, run fully locally (no API calls).

    uv run python eval/run_eval.py [--k 5] [--questions eval/questions.jsonl]
    uv run python eval/run_eval.py --retrieval-only   # skip faithfulness check

Retrieval eval: for each question checks whether any expected_source appears in the top-k
retrieved chunks. Reports hit rate@k, MRR, and top-1 similarity scores.

Faithfulness eval (local, no LLM): checks whether every key_fact listed in the question
appears (case-insensitive) anywhere in the top-k retrieved chunk texts. This catches cases
where the correct file is retrieved but the relevant passage is buried or missing.

`expected_sources` entries are file names (matched against the end of `source_file`), optionally
with a page: "lecture03.pdf" or "lecture03.pdf#page=4". Questions starting with "TODO" are skipped.
"""

import argparse
import statistics
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from study_bot.models import RetrievedChunk
from study_bot.retrieval.retriever import Retriever, SearchFilters

EVAL_DIR = Path(__file__).parent


class EvalQuestion(BaseModel):
    """One line of questions.jsonl."""

    question: str
    module: str | None = None
    expected_sources: list[str]
    key_facts: list[str] = Field(default_factory=list)


class QuestionResult(BaseModel):
    """Retrieval outcome for one question."""

    question: str
    hit: bool
    rank: int | None  # 1-based rank of the first matching chunk
    top_score: float | None
    retrieved: list[str]
    key_facts_found: list[str] = Field(default_factory=list)
    key_facts_missing: list[str] = Field(default_factory=list)


class RetrievalReport(BaseModel):
    """Aggregate retrieval metrics."""

    k: int
    n: int
    hit_rate: float
    mrr: float
    hit_top_scores: list[float]
    miss_top_scores: list[float]
    key_facts_coverage: float | None  # fraction of key_facts found across all questions
    results: list[QuestionResult]


def load_questions(path: Path) -> list[EvalQuestion]:
    """Read questions.jsonl, skipping blank lines and TODO templates."""
    questions = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = EvalQuestion.model_validate_json(line)
            if not q.question.startswith("TODO"):
                questions.append(q)
    return questions


def matches(expected: str, r: RetrievedChunk) -> bool:
    """True if the chunk comes from the expected file (and page, if one is given)."""
    name, _, page = expected.partition("#page=")
    if not r.chunk.doc.source_file.lower().endswith(name.strip().lower()):
        return False
    return not page or r.chunk.location.page == int(page)


def _label(r: RetrievedChunk) -> str:
    location = r.chunk.location.label()
    return f"{r.chunk.doc.source_file}{' ' + location if location else ''} ({r.score:.2f})"


def _check_key_facts(facts: list[str], retrieved: list[RetrievedChunk]) -> tuple[list[str], list[str]]:
    """Return (found, missing) lists by searching all top-k chunk texts case-insensitively."""
    combined = " ".join(r.chunk.text for r in retrieved).lower()
    found = [f for f in facts if f.lower() in combined]
    missing = [f for f in facts if f.lower() not in combined]
    return found, missing


def evaluate_retrieval(
    retriever: Retriever, questions: list[EvalQuestion], k: int = 5, check_facts: bool = True
) -> RetrievalReport:
    """Hit rate@k, MRR, and optional key_facts coverage over `questions`."""
    results = []
    for q in questions:
        retrieved = retriever.search(q.question, SearchFilters(module=q.module), k=k)
        rank = next(
            (
                i
                for i, r in enumerate(retrieved, 1)
                if any(matches(e, r) for e in q.expected_sources)
            ),
            None,
        )
        found, missing = _check_key_facts(q.key_facts, retrieved) if check_facts else ([], [])
        results.append(
            QuestionResult(
                question=q.question,
                hit=rank is not None,
                rank=rank,
                top_score=retrieved[0].score if retrieved else None,
                retrieved=[_label(r) for r in retrieved],
                key_facts_found=found,
                key_facts_missing=missing,
            )
        )
    n = len(results)
    total_facts = sum(len(r.key_facts_found) + len(r.key_facts_missing) for r in results)
    found_facts = sum(len(r.key_facts_found) for r in results)
    return RetrievalReport(
        k=k,
        n=n,
        hit_rate=sum(r.hit for r in results) / n if n else 0.0,
        mrr=sum(1 / r.rank for r in results if r.rank) / n if n else 0.0,
        hit_top_scores=[r.top_score for r in results if r.hit and r.top_score is not None],
        miss_top_scores=[r.top_score for r in results if not r.hit and r.top_score is not None],
        key_facts_coverage=found_facts / total_facts if total_facts else None,
        results=results,
    )


def _print_report(report: RetrievalReport, threshold: float) -> None:
    for r in report.results:
        status = f"HIT @{r.rank}" if r.hit else "MISS  "
        print(f"{status}  {r.question}")
        if not r.hit:
            for label in r.retrieved:
                print(f"          got: {label}")
        if r.key_facts_missing:
            print(f"          missing facts: {r.key_facts_missing}")
    print(f"\nRetrieval hit rate@{report.k}: {report.hit_rate:.0%} ({report.n} questions)")
    print(f"MRR: {report.mrr:.3f}")
    for name, scores in (("hits", report.hit_top_scores), ("misses", report.miss_top_scores)):
        if scores:
            below = sum(s < threshold for s in scores)
            print(
                f"Top-1 score for {name}: median {statistics.median(scores):.2f}, "
                f"min {min(scores):.2f}; {below} below MIN_RELEVANCE_SCORE={threshold}"
            )
    if report.key_facts_coverage is not None:
        print(f"Key-facts coverage: {report.key_facts_coverage:.0%}")


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--questions", type=Path, default=EVAL_DIR / "questions.jsonl")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--retrieval-only", action="store_true", help="Only local retrieval eval")
    args = parser.parse_args()

    from study_bot.container import Container

    questions = load_questions(args.questions)
    if not questions:
        raise SystemExit(f"No questions to run. Fill in {args.questions} (replace the TODO lines).")

    container = Container()
    report = evaluate_retrieval(
        container.retriever, questions, k=args.k, check_facts=not args.retrieval_only
    )
    _print_report(report, container.settings.min_relevance_score)

    out_dir = EVAL_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"retrieval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
