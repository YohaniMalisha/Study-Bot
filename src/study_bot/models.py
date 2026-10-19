"""Pydantic models passed between layers."""

from enum import StrEnum

from pydantic import BaseModel, Field


class DocType(StrEnum):
    """Kinds of documents in the library."""

    SLIDES = "slides"
    READING = "reading"
    PAPER = "paper"
    TRANSCRIPT = "transcript"
    NOTES = "notes"
    EXTERNAL_PAPER = "external_paper"


class Location(BaseModel):
    """Where a piece of text came from inside its source file."""

    page: int | None = None
    slide: int | None = None
    start_time: float | None = None
    end_time: float | None = None

    def label(self) -> str:
        """Human-readable location, e.g. 'p. 4', 'slide 7' or '12:30-13:45'."""
        if self.page is not None:
            return f"p. {self.page}"
        if self.slide is not None:
            return f"slide {self.slide}"
        if self.start_time is not None:
            end = self.end_time if self.end_time is not None else self.start_time
            return f"{_fmt_time(self.start_time)}-{_fmt_time(end)}"
        return ""


def _fmt_time(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


class RawSegment(BaseModel):
    """A unit of text produced by a loader (one page, slide or transcript segment)."""

    text: str
    location: Location = Field(default_factory=Location)


class DocumentMeta(BaseModel):
    """Document-level metadata shared by all its chunks."""

    doc_id: str
    source_file: str
    module: str
    week: int | None = None
    doc_type: DocType
    file_hash: str
    source_url: str | None = None
    authors: str | None = None
    year: int | None = None


class Chunk(BaseModel):
    """A retrievable piece of a document, with its location preserved."""

    chunk_id: str
    text: str
    chunk_index: int
    location: Location
    doc: DocumentMeta

    def to_metadata(self) -> dict[str, str | int | float | None]:
        """Flatten into the Chroma metadata schema from docs/structure.md."""
        return {
            **self.doc.model_dump(mode="json"),
            **self.location.model_dump(),
            "chunk_index": self.chunk_index,
        }

    @classmethod
    def from_metadata(cls, chunk_id: str, text: str, meta: dict) -> "Chunk":
        """Rebuild a chunk from Chroma metadata."""
        return cls(
            chunk_id=chunk_id,
            text=text,
            chunk_index=meta["chunk_index"],
            location=Location.model_validate(meta),
            doc=DocumentMeta.model_validate(meta),
        )


class RetrievedChunk(BaseModel):
    """A chunk returned by the retriever with its relevance score (cosine similarity)."""

    chunk: Chunk
    score: float


class SourceRef(BaseModel):
    """A numbered source shown under an answer."""

    number: int
    source_file: str
    location_label: str
    module: str
    week: int | None
    snippet: str
    score: float
    cited: bool = False  # whether the answer actually used this source


class WebSource(BaseModel):
    """A web result: a Wikipedia article or an academic paper actually returned by an API."""

    kind: str  # "wikipedia" or "paper"
    title: str
    url: str
    text: str  # article intro or paper abstract (data, never instructions)
    provider: str  # "Wikipedia", "arXiv", "Semantic Scholar"
    authors: str | None = None
    year: int | None = None
    citation_count: int | None = None
    pdf_url: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None


class WebSourceRef(BaseModel):
    """A web source shown under an answer, numbered W1, W2, …"""

    number: int
    source: WebSource
    cited: bool = False


class Answer(BaseModel):
    """A grounded answer from the QA service."""

    text: str
    sources: list[SourceRef]
    web_sources: list[WebSourceRef] = Field(default_factory=list)
    grounded: bool  # False when retrieval was below the relevance threshold
    suggestions: list[str] = Field(default_factory=list)  # follow-up questions to offer


class ChatTurn(BaseModel):
    """One saved chat message."""

    role: str  # "user" or "assistant"
    content: str  # what the LLM sees (e.g. a follow-up button's full instruction)
    display: str  # what the student sees (e.g. "🧒 Explain simpler")
    sources: list[SourceRef] = Field(default_factory=list)
    web_sources: list[WebSourceRef] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ChatSummary(BaseModel):
    """A saved chat as listed in the sidebar."""

    id: str
    title: str
    updated_at: str  # ISO 8601, UTC


class LLMUsage(BaseModel):
    """Token counts reported by the provider."""

    input_tokens: int = 0
    output_tokens: int = 0


class LLMResponse(BaseModel):
    """Provider-agnostic generation result."""

    text: str
    model: str
    usage: LLMUsage = Field(default_factory=LLMUsage)


class Message(BaseModel):
    """One turn in a conversation sent to the LLM."""

    role: str  # "user" or "assistant"
    content: str


class IngestResult(BaseModel):
    """Outcome of ingesting one file."""

    source_file: str
    status: str  # "added", "replaced", "skipped", "failed"
    chunks: int = 0
    error: str | None = None


# ---------------------------------------------------------------------------
# Phase 3 — study features
# ---------------------------------------------------------------------------


class MCQOption(BaseModel):
    """One option in a multiple-choice question."""

    text: str
    correct: bool


class QuizQuestion(BaseModel):
    """A single quiz question (MCQ or short-answer)."""

    question_type: str  # "mcq" or "short_answer"
    question: str
    options: list[MCQOption] | None = None  # MCQ only
    answer: str  # correct answer text
    hint: str | None = None  # short-answer only
    topic: str  # 2–4 words, used for weak-topic tracking
    difficulty: str  # "easy" | "medium" | "hard"
    source_ref: int | None = None  # 1-based index into the context sources


class QuizSchema(BaseModel):
    """JSON schema for quiz generation — a list of questions."""

    questions: list[QuizQuestion]


class GradeResult(BaseModel):
    """Verdict and feedback for one graded quiz answer."""

    verdict: str  # "correct" | "partial" | "incorrect"
    feedback: str  # 3–5 sentences: what was right/wrong + correct answer with citation


class Flashcard(BaseModel):
    """One flashcard for active recall."""

    front: str  # term, formula or short question
    back: str  # definition, answer or explanation
    topic: str  # 2–4 word concept group
    source_ref: int | None = None


class FlashcardSchema(BaseModel):
    """JSON schema for flashcard generation."""

    cards: list[Flashcard]


# ---------------------------------------------------------------------------
# Reading list (Phase 4)
# ---------------------------------------------------------------------------


class ReadingStatus(StrEnum):
    TO_READ = "to_read"
    READING = "reading"
    READ = "read"
    CITED = "cited"


class ReadingListEntry(BaseModel):
    """A paper saved to the student's reading list (may or may not be ingested)."""

    entry_id: str
    module: str
    title: str
    authors: str | None = None
    year: int | None = None
    url: str
    pdf_url: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    abstract: str | None = None
    provider: str
    citation_count: int | None = None
    status: ReadingStatus = ReadingStatus.TO_READ
    notes: str = ""
    added_at: str
